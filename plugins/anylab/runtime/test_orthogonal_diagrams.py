from pathlib import Path
import unittest

from models import child, children, load
from bridge.anylogic import field
from orthogonal_diagrams import align_diagrams, xy


class OrthogonalDiagrams(unittest.TestCase):
    templates = Path(__file__).with_name("templates") / "models"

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
