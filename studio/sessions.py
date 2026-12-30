"""Process-local Studio documents. Only the local CLI may write files."""

from collections import deque
from dataclasses import dataclass, field
import json
import secrets

from model import count, fields, name, number, require, vector


def native(scene):
    require(isinstance(scene, dict) and isinstance(scene.get("parts"), dict)
            and "import" not in scene
            and all(isinstance(p, dict) and p.get("shape") != "boolean"
                    for p in scene["parts"].values()), "MCP uses native shapes only")


@dataclass
class Document:
    scene: dict
    revision: int = 0
    undo: deque = field(default_factory=lambda: deque(maxlen=32))
    redo: deque = field(default_factory=lambda: deque(maxlen=32))


def lookup(scene, path):
    require(isinstance(path, str), "expected a dotted path")
    for key in path.split("."):
        if isinstance(scene, dict) and key in scene:
            scene = scene[key]
        elif (isinstance(scene, list) and key.isascii() and key.isdecimal()
              and int(key) < len(scene)):
            scene = scene[int(key)]
        else:
            raise ValueError("unknown path: " + path)
    return scene


def part_index(scene, args):
    """Find editable names without returning arrays of vertices, profiles or poses."""
    query = args.get("query", "")
    require(isinstance(query, str) and len(query) <= 64, "expected a short name fragment")
    term = query.casefold()
    start = count(args.get("offset", 0), 0, len(scene["parts"]))
    size = count(args.get("limit", 6), 1, 6)
    page = {}
    total = 0
    for key, part in scene["parts"].items():
        if term not in key.casefold():
            continue
        if start <= total < start + size:
            page[key] = {k: part[k] for k in ("shape", "material", "parent") if k in part}
        total += 1
    require(start <= total, "offset beyond matching parts")
    return dict(parts=page, total=total, next=start + size if start + size < total else None)


def editing_brief(scene, args):
    """A page of editable properties, never a replacement for the recipe."""
    page = part_index(scene, args)
    palette = {}
    omitted = {}
    for key, info in page["parts"].items():
        part = scene["parts"][key]
        for k in ("pos", "rot", "size", "radius", "height", "bevel"):
            if k in part:
                info[k] = part[k]
        if "profile" in part and len(part["profile"]) <= 16:
            info["profile"] = part["profile"]
        other = sorted(part.keys() - info.keys())
        if other:
            omitted[key] = other
        material = info.get("material")
        if material in scene["materials"]:
            source = scene["materials"][material]
            palette[material] = {k: source[k] for k in ("preset", "color", "rough", "metal", "ior") if k in source}
    return dict(page, materials=palette, omitted=omitted)


def duplicate(scene, spec):
    """Copy one static root and its entire subtree without aliasing parent names."""
    fields(spec, "source target offset")
    source, target, offset = name(spec["source"]), name(spec["target"]), vector(spec["offset"])
    parts = scene["parts"]
    require(source in parts and not ({"parent", "repeat", "motion"} & parts[source].keys()),
            "choose a static, unrepeated root")
    children = {}
    for key, part in parts.items():
        children.setdefault(part.get("parent"), []).append(key)
    queue = [source]
    mapped = {source: target}
    out = parts.copy()
    for key in queue:
        new_key = mapped[key]
        require(new_key not in out, "duplicate name: " + new_key)
        node = parts[key].copy()
        if key == source:
            node["pos"] = [a+b for a, b in zip(node.get("pos", [0, 0, 0]), offset)]
        else:
            node["parent"] = mapped[node["parent"]]
        out[new_key] = node
        for child in children.get(key, ()):
            mapped[child] = name(target + "_" + child.removeprefix(source + "_"))
            queue.append(child)
    return dict(scene, parts=out)


def finish(scene, spec):
    """Give only this part a new material, retaining all unaffected properties."""
    fields(spec, "part name change")
    key, material, delta = name(spec["part"]), name(spec["name"]), spec["change"]
    part = scene["parts"].get(key, {})
    palette = scene["materials"]
    require("material" in part and material not in palette, "choose a shape and a fresh material name")
    require(isinstance(delta, dict) and delta, "expected material changes")
    new = dict(palette[part["material"]], **delta)
    return dict(scene, materials={**palette, material: new},
                parts={**scene["parts"], key: dict(part, material=material)})


class Documents:
    """The worker is shared, but the only source of truth is each document."""

    def __init__(self):
        self.records = {}

    @staticmethod
    def load(session, scene):
        native(scene)
        status = session.update(scene)
        require(not status.get("notes"), "incomplete scene; no changes recorded")

    def request(self, session, args, *, local=False):
        from author import study
        from bottle import adjust
        from cli import edit
        from vision import frame

        fields(args, "op", "scene subject reference id revision set adjust copy finish paths occupancy width height spp device"
               + " query offset limit" + (" out" if local else ""))
        op = args["op"]
        if op == "open":
            fields(args, "op", "scene subject reference")
            require(len({"scene", "subject", "reference"} & args.keys()) == 1,
                    "provide one scene, study or reference")
            require(len(self.records) < 16, "close an unused session first")
            details = {}
            if "reference" in args:
                from agent_stdio import call

                fitted, diagnostics = call(session, dict(name="prisma_fit", arguments=args["reference"]))
                scene = json.loads(fitted["text"])
                details["fit"] = json.loads(diagnostics["text"])
            elif "subject" in args:
                require(isinstance(args["subject"], str), "invalid subject")
                scene = study(args["subject"])
            else:
                scene = args["scene"]
            self.load(session, scene)
            key = secrets.token_urlsafe(12)
            self.records[key] = Document(scene)
            return dict(id=key, revision=0, **details)

        options = {"edit": "set adjust copy finish", "get": "paths", "reframe": "occupancy width height",
                   "preview": "width height device", "render": "width height spp device",
                   "parts": "query offset limit", "brief": "query offset limit", "snapshot": "", "close": "", "undo": "", "redo": ""}
        if local:  # CLI only. The MCP transport must never accept client paths.
            options.update(save="out", export="out", preview="width height device out")
        require(isinstance(op, str) and op in options, "unknown session operation")
        fields(args, "op id revision", options[op])
        key = args["id"]
        require(isinstance(key, str) and key in self.records, "unknown session")
        doc = self.records[key]
        require(count(args["revision"], 0, 2**53-1) == doc.revision,
                "stale revision; current revision is " + str(doc.revision))
        info = dict(id=key, revision=doc.revision)
        if op == "close":
            del self.records[key]
            return dict(info, closed=True)
        if op == "snapshot":
            return dict(info, scene=doc.scene)
        if op == "parts":
            return dict(info, **part_index(doc.scene, args))
        if op == "brief":
            return dict(info, **editing_brief(doc.scene, args))
        if op == "get":
            paths = args.get("paths")
            require(isinstance(paths, list) and 0 < len(paths) <= 64, "request 1..64 paths")
            return dict(info, values={p: lookup(doc.scene, p) for p in paths})
        if local and (op in ("save", "export") or op == "preview" and "out" in args):
            dest = args.get("out")
            require(isinstance(dest, str) and dest, "expected an output path")
            self.load(session, doc.scene)
            if op == "preview":
                frame_info = session.action({"preview": dict(
                    device=args.get("device", "cpu"), width=args.get("width", 256),
                    height=args.get("height", args.get("width", 256)), spp=2, out=dest)})
                return dict(info, path=frame_info["path"], bytes=frame_info["bytes"])
            return dict(info, **session.action({op: dest}))
        if op in ("preview", "render"):
            # The caller explicitly requested an image. Reuse the stateless
            # tool with the correct document even if another handle ran last.
            from agent_stdio import call, text

            options = {k: args[k] for k in ("width", "height", "spp", "device") if k in args}
            return [text(info), *call(session, dict(name="prisma_" + op,
                                                   arguments=dict(scene=doc.scene, **options)))]

        if op == "edit":
            actions = {"set": edit, "adjust": lambda data, change: adjust(data, change, request=session.request),
                       "copy": duplicate, "finish": finish}
            chosen = actions.keys() & args.keys()
            require(len(chosen) == 1, "choose one of set, adjust, copy or finish")
            key_name = chosen.pop()
            scene = actions[key_name](doc.scene, args[key_name])
        elif op == "reframe":
            self.load(session, doc.scene)
            width = count(args.get("width", 256), 32, 512)
            height = count(args.get("height", width), 32, 512)
            scene = frame(session, both_views=True, occupancy=number(args.get("occupancy", .82), .1, .95),
                          gate=(width, height) if width != height else None)
        else:
            stack = doc.undo if op == "undo" else doc.redo
            require(stack, "nothing to " + op)
            scene = stack[-1]
        # Validate the complete candidate before mutating any history. Studio
        # edit is copy-on-write, so undo restores even the original key order.
        self.load(session, scene)
        if op in ("undo", "redo"):
            stack.pop()
        else:
            doc.redo.clear()
        (doc.redo if op == "undo" else doc.undo).append(doc.scene)
        doc.scene = scene
        doc.revision += 1
        return dict(id=key, revision=doc.revision)
