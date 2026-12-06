from pathlib import Path
from itertools import combinations
import unittest

from models import child, children, load
from bridge.anylogic import field
from orthogonal_diagrams import align_diagrams, axis, xy
from diagram_routing import (STATION_CLEARANCE, WireGrid, arrange_station_diagram, block_box,
                             block_labels, intersects, overlaps, separate_blocks)
from station_layout import use_direct_fuel_supply


class OrthogonalDiagrams(unittest.TestCase):
    templates = Path(__file__).with_name("templates") / "models"

    def test_native_labels_and_blocks_have_separate_positions(self):
        from xml.dom import minidom

        doc=minidom.parseString("""<Diagram>
          <EmbeddedObject><Name>ДлиннаяПодпись</Name><X>100</X><Y>100</Y>
            <ActiveObjectClass><PackageName>com.anylogic.libraries.processmodeling</PackageName><ClassName>Queue</ClassName></ActiveObjectClass>
            <Label><X>0</X><Y>-25</Y></Label></EmbeddedObject>
          <EmbeddedObject><Name>ВтораяПодпись</Name><X>113</X><Y>100</Y>
            <ActiveObjectClass><PackageName>com.anylogic.libraries.processmodeling</PackageName><ClassName>Queue</ClassName></ActiveObjectClass>
            <Label><X>0</X><Y>-25</Y></Label></EmbeddedObject>
        </Diagram>""")
        blocks={field(node,"Name"):node for node in children(doc.documentElement,"EmbeddedObject")}
        self.assertIn("ВтораяПодпись",separate_blocks(blocks))
        boxes={name:block_box(block) for name,block in blocks.items()}
        notes=block_labels(blocks,boxes,[(94,71,207,93)])
        self.assertEqual(len(notes),3)
        for a,b in combinations([*boxes.values(),*notes],2):
            self.assertFalse(intersects(a,b))

    def test_all_templates_have_square_wires_after_preparation(self):
        for path in self.templates.glob("*/*/*.alp"):
            with self.subTest(model=path.parent.parent.name, template=path.parent.name):
                _, model = load(path)
                links = list(model.getElementsByTagName("Connector"))
                refs = ("SourceEmbeddedObjectReference","SourceConnectableItemReference",
                        "TargetEmbeddedObjectReference","TargetConnectableItemReference")
                before = [[child(link,tag).toxml() if child(link,tag) else None for tag in refs] for link in links]
                align_diagrams(model)
                self.assertEqual(align_diagrams(model),0)
                self.assertEqual(before,[[child(link,tag).toxml() if child(link,tag) else None
                                          for tag in refs] for link in links])
                diagrams = links + [n for n in model.getElementsByTagName("StatechartElement")
                                    if n.getAttribute("Class") in {"Transition","EntryPoint"}]
                for link in diagrams:
                    points = [xy(p) for p in children(child(link,"Points"),"Point")]
                    self.assertTrue(all(x == a or y == b for (x,y),(a,b) in zip(points,points[1:])),
                                    field(link,"Name"))

    def test_station_connector_uses_actual_road_and_process_ports(self):
        _, model = load(self.templates / "6.2" / "1" / "Model.alp")
        align_diagrams(model)
        link = next(n for n in model.getElementsByTagName("Connector")
                    if field(n,"Name") == "связь1996200000133")
        points = [xy(p) for p in children(child(link,"Points"),"Point")]
        self.assertEqual(points,[(13,0),(173,0)])

    def test_turnstile_statechart_entry_reaches_s0_from_above(self):
        _,model=load(self.templates/"2.2"/"1"/"Model.alp")
        states=model.getElementsByTagName("StatechartElement")
        entry=next(node for node in states if node.getAttribute("Class")=="EntryPoint")
        target=child(entry,"Properties").getAttribute("Target")
        first=next(node for node in states if field(node,"Id")==target)
        x,y=xy(entry)
        a,b=xy(first)
        width=float(child(first,"Properties").getAttribute("Width"))
        points=[xy(p) for p in children(child(entry,"Points"),"Point")]
        self.assertEqual(field(first,"Name"),"S0")
        self.assertTrue(all(px==0 for px,_ in points))
        self.assertEqual((x+points[-1][0],y+points[-1][1]),(a+width/2,b))

    def test_routes_avoid_obstacles_and_keep_separate_lanes(self):
        obstacle=(20,-10,60,10)
        start,end=(0,0),(80,0)
        grid=WireGrid([obstacle],[start,end])
        first=grid.route(start,end)
        self.assertIsNotNone(first)
        grid.reserve(first)
        second=grid.route(start,end)
        self.assertIsNotNone(second)
        for a,b in zip(second,second[1:]):
            self.assertFalse(overlaps(a,b,obstacle))
            self.assertNotIn(tuple(sorted((a,b))),grid.used)

    def test_station_wires_do_not_cross_unrelated_block_icons(self):
        _,model=load(self.templates / "6.2" / "1" / "Model.alp")
        main=next(n for n in model.getElementsByTagName("ActiveObjectClass") if field(n,"Name")=="Main")
        align_diagrams(model)
        arrange_station_diagram(main)
        self.assertEqual(align_diagrams(model),0)
        blocks={field(n,"Name"):block_box(n) for n in children(child(main,"EmbeddedObjects"),"EmbeddedObject")}
        clearance=STATION_CLEARANCE-1
        routes={}
        for link in children(child(main,"Connectors"),"Connector"):
            if field(link,"PresentationFlag")=="false":
                continue
            ports=[child(link,f"{side}EmbeddedObjectReference") for side in ("Source","Target")]
            if any(ref is None for ref in ports):
                continue
            attached={field(ref,"ItemName") for ref in ports}
            origin=xy(link)
            points=[tuple(a+b for a,b in zip(origin,xy(p))) for p in children(child(link,"Points"),"Point")]
            pins={tuple(field(child(link,side+kind+"Reference"),"ItemName") for kind in ("EmbeddedObject","ConnectableItem"))
                  for side in ("Source","Target")}
            routes[field(link,"Name")]=(points,pins)
            for a,b in zip(points,points[1:]):
                self.assertTrue(a[0]==b[0] or a[1]==b[1],field(link,"Name"))
                for name,box in blocks.items():
                    if name not in attached:
                        l,t,r,d=box
                        self.assertFalse(overlaps(a,b,(l-clearance,t-clearance,r+clearance,d+clearance)),
                                         (field(link,"Name"),name))
        for name in ("связь1996200000267","связь1996200000275","связь1996200000295","connector38"):
            points,_=routes[name]
            self.assertEqual(len(points),2,name)
            self.assertEqual(points[0][1],points[1][1],name)
        for (name,(points,pins)),(other,(line,other_pins)) in combinations(routes.items(),2):
            for a,b in zip(points,points[1:]):
                direction=axis(a,b)
                if direction is None:
                    continue
                for c,d in zip(line,line[1:]):
                    if axis(c,d)!=direction or abs(a[1-direction]-c[1-direction])>1e-6:
                        continue
                    shared=min(max(a[direction],b[direction]),max(c[direction],d[direction]))-max(
                        min(a[direction],b[direction]),min(c[direction],d[direction]))
                    self.assertLessEqual(shared,STATION_CLEARANCE+31 if pins & other_pins else 1e-6,(name,other))

        use_direct_fuel_supply(main)
        affected={"очередьКассы2","ожиданиеВодителя"}
        simplified={"connector4","connector5","connector21","link1778677226394",
                    "связь1996200000277","связь1996200000279"}
        for link in children(child(main,"Connectors"),"Connector"):
            if field(link,"PresentationFlag")=="false":
                continue
            attached={field(child(link,side+"EmbeddedObjectReference"),"ItemName") for side in ("Source","Target")}
            origin=xy(link)
            points=[tuple(a+b for a,b in zip(origin,xy(p))) for p in children(child(link,"Points"),"Point")]
            if field(link,"Name") in simplified:
                self.assertTrue(all(abs(a[0]-b[0])+abs(a[1]-b[1])>=12 for a,b in zip(points,points[1:])),
                                (field(link,"Name"),points))
            for name in affected-attached:
                l,t,r,b=blocks[name]
                self.assertFalse(any(overlaps(a,c,(l-clearance,t-clearance,r+clearance,b+clearance))
                                     for a,c in zip(points,points[1:])),
                                 (field(link,"Name"),name))
