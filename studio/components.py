"""Conservative, explicitly selected templates for upright catalog products.

No learned labels and no database of example proportions. Distinct from the
free-form silhouette fitter: every family promises its own editable parts.
"""

import math
from statistics import median

from bottle import _profile, _radius
from create import Scene
from model import number, require
from vision import review

FAMILIES = ("container", "carton", "mug")


def tint(ref, region):
    """Estimate a paint swatch, not a BRDF or the colour behind a label."""
    values = [ref.rgb[i:i+3] for x, y in region
              if 0 <= x < ref.w and 0 <= y < ref.h and ref.mask[y*ref.w+x]
              for i in [3*(y*ref.w+x)]]
    require(values, "empty material sample")
    return [round(max(.002, (median(channel)/255)**2.2), 5) for channel in zip(*values)]


def container(scene, ref, rows, height, sin, cos):
    # Estimate the lower edge of a solid, opaque lid from transverse bands.
    # Unlike a clear bottle, this family must never invent a visible insert.
    n = len(rows)
    widths = [b-a+1 for a, b in rows]
    band = max(2, n//50)
    def paint(i):
        a, b = rows[i]
        y = ref.box[1]+i
        return tint(ref, ((x, y) for x in range(a, b+1)))
    upper = range(n//12, n//3)
    swatches = [paint(i) for i in range(n//3 + band)]
    def transition(i):
        chroma = math.dist(swatches[i-band], swatches[i+band-1])
        neck = abs(widths[i-band]-widths[i+band-1])/max(widths)
        return (chroma + 1.4*neck)/(1+2*i/n)
    cap = max(upper, key=transition)
    require(transition(cap) >= .025, "no distinct lid; use a silhouette fit")
    diameter = median(widths[cap//2:cap])
    foot = median(widths[2*n//3:9*n//10])
    top = round(.5*diameter*sin)
    bottom = round(.5*foot*sin)
    require(n-top-bottom > n*.35, "too much foreshortening")
    scale = height*cos/(n-top-bottom)
    cut = max(top+2, cap-top)
    lid = min(.4*height, height*(cut-top)/(n-top-bottom))
    seat = height-lid
    width = widths[cut:n-bottom or None]
    require(len(width) >= 8, "uncertain lid boundary")
    body = _profile(width[::-1], scale, seat)
    radius = diameter * scale/2
    # The lid is seated on the body; make the bevel smaller than the joint.
    scene.material("body", color=ref.color, metal=0, rough=.42)
    scene.material("lid", color=swatches[cap//2], metal=0, rough=.29)
    scene.group("jar", rot=[0, 0, 0])
    scene.part("jar_shell", "lathe", "body", profile=body, sides=72, parent="jar")
    scene.part("jar_cap", "cylinder", "lid", radius=radius, height=lid, sides=72,
               bevel=min(lid*.08, radius*.06), pos=[0, seat+lid/2, 0], parent="jar")
    return dict(lid_transition_row=ref.box[1]+cap), dict(symmetry="revolution",
                lid_height_mm=lid, construction="opaque solid with cylindrical lid")


def carton(scene, ref, rows, height, sin, cos, depth):
    # One view cannot establish the depth. Keep the prior explicit and
    # editable instead of fitting to a reserved side image.
    n = len(rows)
    w = median(b-a+1 for a, b in rows[n//4:3*n//4])
    # An explicitly labelled prior for flat cartons. Thin horizontal packs
    # are usually shallower than they are wide. Never call this measured.
    prior = min(.65, max(.16, 1.25*n/w)) if w > 1.3*n else .5
    ratio = depth if depth is not None else prior
    visible_height = n-w*ratio*sin
    require(visible_height > n*.15, "supply a smaller depth ratio or elevation")
    width = w*height*cos/visible_height
    scene.material("paper", color=ref.color, rough=.61, metal=0)
    scene.group("carton", rot=[0, 0, 0])
    scene.part("panel", "box", "paper", size=[width, height, width*ratio],
               parent="carton", pos=[0, height/2, 0])
    return dict(width_px=w), dict(depth_to_width=ratio, closure="not inferred")


def mug(scene, ref, rows, height, sin, cos):
    # The upper rim locates the axis. The silhouette on the side opposite
    # the handle supplies the wall radius at each y.
    n = len(rows)
    span = ref.box[2]-ref.box[0]+1
    rim = [(a+b)/2 for a, b in rows[:max(3, n//9)] if b-a+1 >= .28*span]
    require(rim, "no exposed rim")
    center = median(rim)
    direction = 1 if ref.box[2]-center > center-ref.box[0] else -1
    radii = [(center-a if direction == 1 else b-center)+.5 for a, b in rows]
    radius = median(radii[n//6:2*n//3])
    require(radius > 5, "cup too small")
    # Recover the opening instead of closing the handle with an outer hull.
    gaps = []
    for i, (a, b) in enumerate(rows):
        near = center+direction*radii[i]
        far = b if direction == 1 else a
        if (far-near)*direction < .13*radius:
            continue
        y = ref.box[1]+i
        pos = range(round(near)+direction, far, direction)
        gap = [x for x in pos if 0 <= x < ref.w and not ref.mask[y*ref.w+x]]
        if len(gap) >= max(2, radius*.06):
            gaps.append((i, abs(far-center), abs(far-gap[-1])))
    require(len(gaps) >= n*.09, "no open handle visible; use a front view with the handle to one side")
    inset = round(radius*sin)
    require(2*inset < n*.65, "too much foreshortening")
    scale = height*cos/(n-2*inset)
    radius *= scale
    wall = min(height*.04, radius*.085)
    outside = _profile([max(r, .35*radius/scale)*2 for r in radii[inset:n-inset]][::-1],
                       scale, height)
    inside = [[r-wall, y] for r, y in outside[::-1] if y > 1.5*wall]
    # At a flared foot the outer radius at y=0 can exceed the entire wall
    # at the base of the cavity. Interpolate there; never cut through it.
    base = 1.5 * wall
    inside.append([_radius(outside, base) - wall, base])
    scene.material("glaze", color=ref.color, rough=.27, metal=0, coat=.48)
    scene.material("handle", color=ref.color, rough=.27, metal=0, coat=.48)
    scene.group("mug", rot=[0, 0, 0])
    scene.part("cup", "lathe", "glaze", profile=outside+inside, sides=80, parent="mug")
    tube = min(.16*radius, max(.07*radius, median(g[2] for g in gaps)*scale/2))
    high = min(height-1.1*tube, height*(1-(gaps[0][0]-inset)/(n-2*inset))+tube)
    low = max(1.1*tube, height*(1-(gaps[-1][0]-inset)/(n-2*inset))-tube)
    reach = max(g[1] for g in gaps)*scale-tube
    require(high-low > 2.4*tube and reach > radius+tube, "handle opening too narrow")
    path = []
    for j in range(25):
        angle = math.pi*j/24
        y = (low+high+(high-low)*math.cos(angle))/2
        edge = _radius(outside, y)-.45*wall
        x = edge + (reach-edge)*math.sin(angle)
        path.append([direction*x, y, 0])
    scene.part("grip", "sweep", "handle", parent="mug", path=path, radius=tube, sides=20)
    return dict(handle_rows=len(gaps), handle_side="right" if direction == 1 else "left"), dict(
        wall_mm=wall, round_body=True, handle="elliptical arc, round section")


def box_depth(front, side, sin):
    # Let a = W/(H cos + D sin) and b = D/(H cos + W sin).
    # Inverting the two foreshortened silhouettes cancels both scales.
    def width_ratio(image):
        rows = list(image.rows())
        n = len(rows)
        require(n >= 12, "supply a larger upright side image")
        return median(b-a+1 for a, b in rows[n//4:3*n//4])/n
    a, b = width_ratio(front), width_ratio(side)
    require(a*b*sin*sin < 1, "inconsistent carton views or elevation")
    return b*(1+a*sin)/(a*(1+b*sin))


def fit_parts(session, ref, height, family, *, elevation=0, depth=None, side=None, top=None):
    number(height, 1, 2000)
    require(family in FAMILIES, "unknown component family")
    require(depth is None or family == "carton", "only cartons accept a depth ratio")
    require(not top or side, "top view requires a side view")
    require(not side or (family == "carton" and depth is None),
            "use a side image for a carton without a depth override")
    angle = math.radians(number(elevation, 0, 40))
    sin, cos = math.sin(angle), math.cos(angle)
    rows = list(ref.rows())[::-1]
    require(len(rows) >= (12 if family == "carton" else 32) and ref.aspect() >= .05, "supply a larger, upright image")
    source = "prior" if depth is None else "supplied"
    if side:
        depth = box_depth(ref, side, sin)
        source = "front_side"
        if top:
            # Straight overhead, same left-right axis as the front.
            require(.02 <= 1 / top.aspect() <= 5, "top view too narrow")
            depth = (depth + 1 / top.aspect()) / 2
            source = "front_side_top"
    if depth is not None:
        number(depth, .02, 5)
    distance = 14*height*max(1, ref.aspect(), ref.aspect()*(depth or 0))
    scene = Scene(eye=[0, height/2+distance*sin, distance*cos], target=[0, height/2, 0], fov=6)
    params = (scene, ref, rows, height, sin, cos)
    if family == "carton":
        observed, assumptions = carton(*params, depth)
        observed["depth_source"] = source
        if source != "prior":
            observed["depth_to_width"] = assumptions.pop("depth_to_width")
    elif family == "mug":
        observed, assumptions = mug(*params)
    else:
        observed, assumptions = container(*params)
    status = session.update(scene.data)
    require(not status.get("notes"), "component geometry is incomplete")
    report = review(session, ref, side=side, top=top)
    report.update(selected=dict(mode=family), observed=observed,
                  assumed=dict(height_mm=height, elevation_deg=elevation,
                               finish="approximate paint, no label", **assumptions))
    return scene.data, report
