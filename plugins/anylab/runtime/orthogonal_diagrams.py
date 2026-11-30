"""Keep AnyLogic's native flowchart wires square, including at library pins."""

import json
from pathlib import Path

from bridge.anylogic import field
from models import child, children, set_points


# The generator snaps the first and last vertex to the actual icon pins.
# Using the stored ALP endpoints alone can therefore leave diagonals at runtime.
PIN_OFFSETS = json.loads(Path(__file__).with_name("diagram-pins.json").read_text(encoding="utf-8"))


def xy(node):
    return tuple(float(field(node, axis)) for axis in "XY")


def axis(a, b):
    if a == b:
        return None
    return 0 if a[1] == b[1] else 1 if a[0] == b[0] else None


def square(points, original):
    if len(points) == 4 and points[0][1] == points[-1][1]:
        x0, y0 = points[0]
        x1 = points[-1][0]
        if all(min(x0, x1) <= x <= max(x0, x1) and abs(y-y0) <= 15 for x,y in points[1:-1]):
            return [points[0], points[-1]]

    # Slide the adjacent bend with a corrected pin so the wire still approaches
    # the block from the same side. Keep bends inside the original corridor.
    if len(points) >= 3:
        points = points.copy()
        for end, neighbor in ((0,1),(-1,-2)):
            direction = axis(original[end],original[neighbor])
            if direction is not None and points[end] != original[end]:
                bend = list(points[neighbor])
                bend[1-direction] = points[end][1-direction]
                points[neighbor] = tuple(bend)

    result = [points[0]]
    for i, (a, b) in enumerate(zip(points, points[1:])):
        if a[0] != b[0] and a[1] != b[1]:
            direction = axis(original[i], original[i+1])
            first = direction if direction is not None else axis(result[-2], a) if len(result) > 1 else 0
            last = direction if direction is not None else None
            if first == last:
                middle = round((a[first]+b[first])/2, 6)
                result.extend(((middle,a[1]),(middle,b[1])) if first == 0 else ((a[0],middle),(b[0],middle)))
            else:
                result.append((b[0],a[1]) if first != 1 else (a[0],b[1]))
        if result[-1] != b:
            result.append(b)
    clean = []
    for point in result:
        if clean and point == clean[-1]:
            continue
        if len(clean) >= 2 and (direction := axis(clean[-2],clean[-1])) is not None and direction == axis(clean[-1],point):
            before, middle = clean[-2][direction], clean[-1][direction]
            if min(before,point[direction]) <= middle <= max(before,point[direction]):
                clean.pop()
        clean.append(point)
    return clean if len(clean) >= 2 else points


def port_endpoint(connector, side, blocks, origin, fallback):
    ref = child(connector, side+"EmbeddedObjectReference")
    port = child(connector, side+"ConnectableItemReference")
    if ref is None or port is None:
        return fallback
    block = blocks.get(field(ref,"ItemName"))
    cls = child(block,"ActiveObjectClass")
    if cls is None:
        return fallback
    package = field(cls,"PackageName")
    key = ((package.removeprefix("com.anylogic.libraries.") if package.startswith("com.anylogic.libraries.")
            else "local") + "." + field(cls,"ClassName"))
    offset = PIN_OFFSETS.get(key,{}).get(field(port,"ItemName"))
    if offset is None:
        return fallback
    return tuple(round(b+d-o, 6) for b,d,o in zip(xy(block),offset,origin))


def align_diagrams(model):
    """Change only connector and statechart point lists, preserving logical references."""
    changed = 0
    for owner in children(child(model,"ActiveObjectClasses"),"ActiveObjectClass"):
        blocks = {field(block,"Name"):block for block in children(child(owner,"EmbeddedObjects"),"EmbeddedObject")}
        connectors = children(child(owner,"Connectors"),"Connector")
        transitions = [item for item in children(child(owner,"StatechartElements"),"StatechartElement")
                       if item.getAttribute("Class") in {"Transition","EntryPoint"}]
        for link in connectors+transitions:
            original = [xy(point) for point in children(child(link,"Points"),"Point")]
            if len(original) < 2:
                continue
            points = original.copy()
            if link.tagName == "Connector":
                origin = xy(link)
                for side,index in (("Source",0),("Target",-1)):
                    points[index] = port_endpoint(link,side,blocks,origin,points[index])
            if points == original and not any(a[0] != b[0] and a[1] != b[1] for a,b in zip(points,points[1:])):
                continue
            set_points(link,square(points,original))
            changed += 1
    return changed
