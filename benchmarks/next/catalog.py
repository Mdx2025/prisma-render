"""Derive grammar choices from the scene page, never the edit request.

Keep numbers and new names open. A valid path need not be the right
one; the separate observer still checks the document and every frame.
"""

import json


def choices(names):
    """Quote first for JSON output, then for the GBNF string literal."""
    return " | ".join(json.dumps(json.dumps(name)) for name in sorted(names))


def restrict(grammar, page):
    paths = {}
    for section, fields in (("parts", ("pos", "size", "height", "rot", "radius", "profile", "material")),
                            ("materials", ("rough", "color"))):
        for key, values in page[section].items():
            for field in fields:
                if field not in values:
                    continue
                path = f"{section}.{key}.{field}"
                value = values[field]
                if field == "material":
                    paths[path] = "material"
                elif isinstance(value, list):
                    paths[path] = "array"
                    for i, item in enumerate(value):
                        if isinstance(item, list):
                            for j in range(len(item)):
                                paths[f"{path}.{i}.{j}"] = "scalar"
                        else:
                            paths[f"{path}.{i}"] = "scalar"
                else:
                    paths[path] = "scalar"
            if section == "parts" and "smooth" in page["omitted"].get(key, ()):
                paths[f"parts.{key}.smooth"] = "boolean"
    if not paths or not page["materials"]:
        raise ValueError("expected a nonempty editable page")
    assignments = []
    for kind in sorted(set(paths.values())):
        names = choices(name for name, rule in paths.items() if rule == kind)
        assignments.append(f'({names}) ":" sp {kind}')
    extra = ["scalar ::= number | arithmetic",
             "material ::= " + choices(page["materials"]),
             "part ::= " + choices(page["parts"])]
    groups = [key for key in page["parts"] if key+"_cap" in page["parts"]]
    if groups:
        extra.append("bottle ::= " + choices(groups))

    out = []
    for line in grammar.splitlines():
        if line.startswith("assignment ::="):
            line = "assignment ::= " + " | ".join(assignments)
        elif line.startswith(("finish ::=", "copy ::=")):
            line = line.replace("sp name", "sp part", 1)
        elif line.startswith("adjust ::=") and groups:
            line = line.replace("sp name", "sp bottle", 1)
        out.append(line)
    return "\n".join(out + extra) + "\n"
