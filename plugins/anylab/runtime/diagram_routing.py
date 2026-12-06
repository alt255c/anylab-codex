"""Route native AnyLogic diagrams around blocks, captions and occupied lanes."""

from collections import Counter, defaultdict
from heapq import heappop, heappush
from math import ceil, floor

from bridge.anylogic import field, put
from models import child, children, set_points
from orthogonal_diagrams import PIN_OFFSETS, axis, port_endpoint, xy


STATION_CLEARANCE=18


def block_type(block):
    cls = child(block, "ActiveObjectClass")
    package = field(cls,"PackageName")
    family = package.removeprefix("com.anylogic.libraries.") if package.startswith("com.anylogic.libraries.") else "local"
    return family+"."+field(cls,"ClassName")


def block_box(block):
    x,y = xy(block)
    kind = block_type(block)
    pins = PIN_OFFSETS.get(kind,{}).values()
    width = max((p[0] for p in pins), default=35)
    height = max((p[1] for p in pins), default=25)
    top = -14 if height == 0 else -5
    return x-5,y+top,x+max(29,width)+5,y+max(15,height)+8


def port_exit(p, box, outgoing):
    x,y = p
    l,t,r,b = box
    # Ports near a corner prefer the horizontal connection in the flow direction.
    sides = [(abs(x-r),(r+8,y)),(abs(x-l),(l-8,y))] if outgoing else [(abs(x-l),(l-8,y)),(abs(x-r),(r+8,y))]
    sides.extend([(abs(y-t),(x,t-8)),(abs(y-b),(x,b+8))])
    return min(sides,key=lambda item:item[0])[1]


def overlaps(a,b,rect):
    l,t,r,d = rect
    return (t < a[1] < d and max(a[0],b[0]) > l and min(a[0],b[0]) < r
            if a[1]==b[1] else
            l < a[0] < r and max(a[1],b[1]) > t and min(a[1],b[1]) < d)


def straight_points(points):
    result = []
    for p in points:
        if result and p == result[-1]:
            continue
        if len(result)>1 and (d:=axis(result[-2],result[-1])) is not None and axis(result[-1],p)==d:
            if min(result[-2][d],p[d])<=result[-1][d]<=max(result[-2][d],p[d]):
                result.pop()
        result.append(p)
    return result


class WireGrid:
    def __init__(self, boxes, exits):
        self.coordinates = []
        for i in range(2):
            bounds = {point[i] for point in exits}
            for box in boxes:
                bounds.update((box[i]-2,box[i+2]+2))
            low,high = floor(min(bounds))-38,ceil(max(bounds))+38
            step = 28 if high-low>3000 else 16
            self.coordinates.append(sorted(bounds | set(range(low,high,step)) | {high}))
        self.index = [{value:i for i,value in enumerate(values)} for values in self.coordinates]
        self.corridors = [
            {y: [(l,r) for l,t,r,b in boxes if t<y<b] for y in self.coordinates[1]},
            {x: [(t,b) for l,t,r,b in boxes if l<x<r] for x in self.coordinates[0]},
        ]
        self.blocked = {}
        self.used = set()
        self.stubs = set()
        self.lanes = defaultdict(set)
        self.parallel = defaultdict(set)

    def route(self, start, end, *, stubs=None, junctions=(), bend_cost=48):
        if start == end:
            return [start]
        def distance(point):
            return abs(point[0]-end[0])+abs(point[1]-end[1])
        queue = [(distance(start),0,start,-1)]
        best = {(start,-1):0}
        previous = {}
        while queue:
            _,cost,point,incoming = heappop(queue)
            if best.get((point,incoming)) != cost:
                continue
            if point == end:
                path = [point]
                state = (point,incoming)
                while state in previous:
                    state = previous[state]
                    path.append(state[0])
                return path[::-1]
            for direction in (0,1):
                j = self.index[direction][point[direction]]
                values = self.coordinates[direction]
                for k in (j-1,j+1):
                    if not 0<=k<len(values):
                        continue
                    next_point = (values[k],point[1]) if direction==0 else (point[0],values[k])
                    if stubs and ((point==start and axis(start,stubs[0])==direction
                                   and (next_point[direction]-point[direction])*(point[direction]-stubs[0][direction])<0)
                                  or (next_point==end and axis(end,stubs[1])==direction
                                      and (point[direction]-end[direction])*(end[direction]-stubs[1][direction])<0)):
                        continue
                    edge = tuple(sorted((point,next_point)))
                    blocked = self.blocked.get(edge)
                    if blocked is None:
                        a,b = edge
                        blocked = self.blocked[edge] = any(
                            b[direction]>lo and a[direction]<hi
                            for lo,hi in self.corridors[direction][point[1-direction]])
                    shared=edge in self.used
                    near_junction=shared and any(
                        max(sum(abs(a-b) for a,b in zip(vertex,junction)) for vertex in edge)<=18
                        for junction in junctions
                    )
                    if blocked or edge in self.stubs or (shared and not near_junction):
                        continue
                    crossing = 1-direction in self.lanes.get(next_point,()) or 1-direction in self.lanes.get(point,())
                    spacing = min((abs(lane-point[1-direction]) for lane in self.parallel.get((direction,min(j,k)),())
                                   if abs(lane-point[1-direction])<7),default=7)
                    penalty = 45*crossing + bend_cost*(incoming not in (-1,direction)) + (7-spacing) + 240*shared
                    score = cost+abs(values[k]-values[j])+penalty
                    new_state = (next_point,direction)
                    if score < best.get(new_state,float("inf")):
                        best[new_state] = score
                        previous[new_state] = (point,incoming)
                        heappush(queue,(score+distance(next_point),score,*new_state))
        return None

    def reserve(self,path):
        for a,b in zip(path,path[1:]):
            edge=tuple(sorted((a,b)))
            self.used.add(edge)
            direction=axis(a,b)
            self.lanes[a].add(direction)
            self.lanes[b].add(direction)
            index=min(self.index[direction][a[direction]],self.index[direction][b[direction]])
            self.parallel[direction,index].add(a[1-direction])

    def segments(self,start,end):
        direction=axis(start,end)
        if direction is None:
            return [start]
        indices=self.index[direction]
        a,b=indices[start[direction]],indices[end[direction]]
        step=1 if a<b else -1
        path=[]
        for i in range(a,b+step,step):
            point=list(start)
            point[direction]=self.coordinates[direction][i]
            path.append(tuple(point))
        return path

    def straight(self,start,end):
        direction=axis(start,end)
        if direction is None:
            return None
        path=self.segments(start,end)
        corridor=self.corridors[direction][start[1-direction]]
        for p,q in zip(path,path[1:]):
            first,last=sorted((p[direction],q[direction]))
            edge=tuple(sorted((p,q)))
            if edge in self.used or edge in self.stubs or any(last>l and first<r for l,r in corridor):
                return None
        return path


def annotation_box(x,y,text,size=13):
    lines=text.splitlines()
    return x-3,y-3,x+max(map(len,lines))*size*.57+4,y+len(lines)*size*1.22+3


def intersects(first, second):
    a,b,c,d=first
    e,f,g,h=second
    return a<g and e<c and b<h and f<d


def block_labels(blocks, boxes, notes):
    """Keep editable native names out of neighbouring blocks and labels."""
    used=[*boxes.values(),*notes]
    for name,block in blocks.items():
        label=child(block,"Label")
        if label is None or field(block,"ShowLabel")=="false":
            continue
        x,y=xy(block)
        dx,dy=xy(label)
        width=len(name)*7
        options=[(dx,dy)]
        options.extend((-(width-20)/2,-step) for step in range(25,126,20))
        options.extend((-(width-20)/2,step) for step in range(42,123,20))
        for nx,ny in options:
            box=annotation_box(x+nx,y+ny,name,12)
            if not any(intersects(box,other) for other in used):
                if (nx,ny)!=(dx,dy):
                    put(label,"X",str(round(nx,2)))
                    put(label,"Y",str(round(ny,2)))
                used.append(box)
                notes.append(box)
                break
    return notes


def separate_blocks(blocks):
    """Keep blocks at their coordinates unless their icons intersect."""
    moves={}
    occupied=[]
    for name,block in blocks.items():
        left,top,right,bottom=block_box(block)
        move=0
        while True:
            overlaps_bottom=[b for l,t,r,b in occupied
                             if intersects((left,top+move-8,right,bottom+move+8),(l,t,r,b))]
            if not overlaps_bottom:
                break
            move=max(move+1,max(overlaps_bottom)-top+9)
        occupied.append((left,top+move,right,bottom+move))
        if move:
            put(block,"Y",str(xy(block)[1]+move))
            moves[name]=move
    return moves


def notes_in(owner, bounds):
    l,t,r,b = bounds
    result = []
    for n in owner.getElementsByTagName("Text"):
        if (field(n,"VisibleCode")=="false" or not field(n,"X") or not field(n,"Y")
                or not (text:=field(n,"Text").strip())):
            continue
        x,y = xy(n)
        if not (l-110<x<r+110 and t-100<y<b+100):
            continue
        font = child(n,"Font")
        size = font.getAttribute("Size") or field(font,"Size") if font else ""
        result.append(annotation_box(x,y,text,float(size or 13)))
    return result


def reroute(nodes, boxes, notes, *, bend_cost=48):
    if not nodes:
        return
    port_usage=Counter((pin,exit) for _,_,pins,exits in nodes for pin,exit in zip(pins,exits))
    grid=WireGrid([*boxes,*notes],[point for pair in port_usage for point in pair])
    for pin,exit in port_usage:
        stub=grid.segments(pin,exit)
        grid.stubs.update(tuple(sorted((a,b))) for a,b in zip(stub,stub[1:]))
    nodes.sort(key=lambda row:sum(abs(a-b) for a,b in zip(*row[3])))
    straight=[]
    bent=[]
    for row in nodes:
        _,_,ends,(start,end)=row
        direction=axis(*ends)
        if direction is not None and axis(start,end)==direction and start[1-direction]==ends[0][1-direction] and (
                min(ends[0][direction],ends[1][direction]) <= min(start[direction],end[direction])
                <= max(start[direction],end[direction]) <= max(ends[0][direction],ends[1][direction])):
            straight.append(row)
        else:
            bent.append(row)
    for link,origin,ends,(start,end) in straight+bent:
        if ends[0]==ends[1]:
            continue
        path=grid.straight(start,end) if axis(*ends)==axis(start,end) else None
        path=path or grid.route(start,end,stubs=ends,bend_cost=bend_cost)
        if path is None:
            junctions=[exit for pin,exit in zip(ends,(start,end)) if port_usage[pin,exit]>1]
            if junctions:
                # The fourth link to one side of a pin shares a short approach
                # when the other three directions are already occupied.
                path=grid.route(start,end,stubs=ends,junctions=junctions,bend_cost=bend_cost)
        if path:
            grid.reserve(path)
            points=straight_points([ends[0],*path,ends[1]])
            set_points(link,[(x-origin[0],y-origin[1]) for x,y in points])
    return grid.coordinates


def connector_routes(owner,blocks,moves=None,clearance=0):
    moves=moves or {}
    icons={name:block_box(b) for name,b in blocks.items()}
    boxes={name:(l-clearance,t-clearance,r+clearance,b+clearance) for name,(l,t,r,b) in icons.items()}
    links=[]
    for link in children(child(owner,"Connectors"),"Connector"):
        points=[xy(p) for p in children(child(link,"Points"),"Point")]
        if len(points)<2:
            continue
        origin=xy(link)
        names=[]
        ends=[]
        for side,p in zip(("Source","Target"),(points[0],points[-1])):
            ref=child(link,side+"EmbeddedObjectReference")
            name=field(ref,"ItemName") if ref is not None else ""
            names.append(name)
            local=port_endpoint(link,side,blocks,origin,(p[0],p[1]+moves.get(name,0)))
            ends.append(tuple(o+v for o,v in zip(origin,local)))
        if not all(n in boxes for n in names) or field(link,"PresentationFlag")=="false":
            continue
        exits=[]
        for i,(p,name) in enumerate(zip(ends,names)):
            box=icons[name]
            side="Source" if i==0 else "Target"
            port_ref=child(link,side+"ConnectableItemReference")
            port=field(port_ref,"ItemName") if port_ref else ""
            outgoing=(port.startswith("out") or port=="carExit") if port else i==0
            if block_type(blocks[name]) in {"local.FuelDispenser","processmodeling.Enter"}:
                escape=(box[2]+8 if outgoing else box[0]-8,p[1])
            else:
                escape=port_exit(p,box,outgoing)
            exits.append(tuple(e+clearance*((e>v)-(e<v)) for v,e in zip(p,escape)))
        direction=axis(*ends)
        if clearance and direction is not None and all(axis(pin,escape)==direction for pin,escape in zip(ends,exits)):
            start,end=(point[direction] for point in ends)
            sign=1 if end>start else -1
            if (exits[0][direction]-exits[1][direction])*sign>=0 and (
                    (exits[0][direction]-start)*sign>0 and (end-exits[1][direction])*sign>0):
                # Close aligned pins already have a straight connection. Their
                # clearance zones meet in the space between the two icons.
                meeting=list(ends[0])
                meeting[direction]=(start+end)/2
                exits=[tuple(meeting)]*2
        links.append((link,origin,ends,exits))
    return links, boxes


def diagram_bounds(boxes):
    return (
        min(b[0] for b in boxes),min(b[1] for b in boxes),
        max(b[2] for b in boxes),max(b[3] for b in boxes),
    )


def arrange_other_diagrams(model):
    changed=False
    for owner in children(child(model,"ActiveObjectClasses"),"ActiveObjectClass"):
        blocks={field(b,"Name"):b for b in children(child(owner,"EmbeddedObjects"),"EmbeddedObject")
                if field(b,"PresentationFlag")!="false"}
        if blocks and not any(block_type(block)=="local.FuelDispenser" for block in blocks.values()):
            moves=separate_blocks(blocks) if children(child(owner,"Connectors"),"Connector") else {}
            links, boxes=connector_routes(owner,blocks,moves)
            if links:
                notes=block_labels(blocks,boxes,notes_in(owner,diagram_bounds(boxes.values())))
                reroute(links,boxes.values(),notes)
                changed=True

        states = children(child(owner,"StatechartElements"),"StatechartElement")
        boxes={}
        for n in states:
            if n.getAttribute("Class")=="State":
                x,y=xy(n)
                props=child(n,"Properties")
                boxes[field(n,"Id")] = (
                    x,y,x+float(props.getAttribute("Width") or 40),y+float(props.getAttribute("Height") or 30))
        links=[]
        for n in states:
            if n.getAttribute("Class") not in {"Transition","EntryPoint"}:
                continue
            points=[xy(p) for p in children(child(n,"Points"),"Point")]
            if len(points)<2:
                continue
            props=child(n,"Properties")
            origin=xy(n)
            ends=[tuple(o+v for o,v in zip(origin,p)) for p in (points[0],points[-1])]
            exits=[]
            for i, side in enumerate(("Source","Target")):
                box=boxes.get(props.getAttribute(side))
                exits.append(port_exit(ends[i],box,i==0) if box else ends[i])
            links.append((n,origin,ends,exits))
        if links and boxes:
            reroute(links,boxes.values(),notes_in(owner,diagram_bounds(boxes.values())))
            changed=True
    return changed


def layout_diagrams(model):
    """Apply the shared router to the final ALP before opening or recording it."""
    from pathlib import Path
    from tempfile import NamedTemporaryFile
    from models import load
    from orthogonal_diagrams import align_diagrams

    path=Path(model).resolve(strict=True)
    if path.suffix.casefold()!=".alp":
        raise ValueError("Для выравнивания выберите модель ALP")
    doc,root=load(path)
    align_diagrams(root)
    arrange_other_diagrams(root)
    for owner in children(child(root,"ActiveObjectClasses"),"ActiveObjectClass"):
        blocks={field(node,"Name"):node for node in children(child(owner,"EmbeddedObjects"),"EmbeddedObject")
                if field(node,"PresentationFlag")!="false"}
        if any(block_type(block)=="local.FuelDispenser" for block in blocks.values()):
            route_station_wires(owner,blocks)
    updated=doc.toxml(encoding="utf-8")
    changed=updated!=path.read_bytes()
    if changed:
        with NamedTemporaryFile(dir=path.parent,delete=False) as pending:
            pending.write(updated)
        tmp=Path(pending.name)
        try:
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
    return {"model":str(path),"changed":changed}


def arrange_station_diagram(main):
    blocks = {field(b,"Name"):b for b in children(child(main,"EmbeddedObjects"),"EmbeddedObject")}
    tank = blocks.get("резервуарАИ92")
    if tank is None or xy(tank)[1] > -1200:
        return
    # This template also paints a second copy of the fuel lines over the native
    # connectors. Once the native wires move, that copy would float in midair.
    for shape in list(main.getElementsByTagName("Polyline")):
        name=field(shape,"Name")
        if field(shape,"Y") and (-1290<xy(shape)[1]<-1240 or name=="polyline1" and xy(shape)[1]==-1690):
            shape.parentNode.removeChild(shape)
    for shape in list(main.getElementsByTagName("Line")):
        if field(shape,"Name") in {"line25","line26"} and field(shape,"Y") and -1900<xy(shape)[1]<-1600:
            shape.parentNode.removeChild(shape)
    payment = "выходВодителя" in blocks
    shift = 410 if payment else 235
    fuel = ("резервуар","распределение","колонка","залив")
    moves = {}
    for name,b in blocks.items():
        if name.startswith(fuel):
            moves[name] = shift
            put(b,"Y",str(xy(b)[1]+shift))
    for name,offset in (("приёмБензовоза",-10),("выходВодителя",10),
                        ("возвратВодителя",10),("выборКассы",10)):
        if name in blocks:
            moves[name]=offset
            put(blocks[name],"Y",str(xy(blocks[name])[1]+offset))
    for name in ("очередьКассы1","очередьКассы2"):
        if name in blocks:
            put(blocks[name],"X",str(xy(blocks[name])[0]+66))
    if "кКонцуОбъезда" in blocks:
        put(blocks["кКонцуОбъезда"],"X","1075")
        put(blocks["кКонцуОбъезда"],"Y","-1790")
    texts = [n for n in main.getElementsByTagName("Text") if field(n,"X") and field(n,"Y")
             and -2000<xy(n)[1]<-1060 and field(n,"Text").strip()]
    for n in texts:
        name=field(n,"Name")
        label=name.removeprefix("подпись_")
        if name.startswith("подпись_") and label in blocks:
            x,y=xy(blocks[label])
            lines=field(n,"Text").splitlines()
            put(n,"X",str(x+15-max(map(len,lines))*3.4))
            if label.startswith(fuel) and label in moves:
                put(n,"Y",str(xy(n)[1]+shift))
            elif payment and (y>=-1530 or label=="ожиданиеВодителя"):
                put(n,"Y",str(y-36-14*(len(lines)-1)))
        elif name in {"text2","text48","text49","text50","text55","text56"}:
            put(n,"Y",str(xy(n)[1]+shift))
        elif name=="пояснениеОплаты":
            put(n,"Y","-1548")
        elif name=="text52":
            # Leave room to approach the pipeline inlet on the left.
            put(n,"Y","-1610")
        elif name=="подписьОбъезда":
            put(n,"X","1000")
            put(n,"Y","-1763")

    route_station_wires(main,blocks,moves)


def route_station_wires(main, blocks, moves=None):
    visible={name:block for name,block in blocks.items() if field(block,"PresentationFlag")!="false"}
    links,boxes=connector_routes(main,visible,moves,clearance=STATION_CLEARANCE)
    bend_cost=130 if "резервуарАИ92" in visible else 190
    notes=block_labels(visible,boxes,notes_in(main,diagram_bounds(boxes.values())))
    xs,ys=reroute(links,boxes.values(),notes,bend_cost=bend_cost)

    view=next(n for n in children(child(main,"Areas"),"Area") if field(n,"Name")=="viewLogic")
    for tag,value in zip(("X","Y","Width","Height"),(xs[0],ys[0]-45,xs[-1]-xs[0],ys[-1]-ys[0]+45)):
        put(view,tag,str(value))
