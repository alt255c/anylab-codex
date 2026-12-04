from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from bridge.anylogic import field
from diagram_routing import block_box, block_type, overlaps
from lab7 import make_model
from lab7_study import PILOT, REPEATS, plan, precision
from models import child, children, load
from orthogonal_diagrams import align_diagrams, axis, xy


class Lab7NativeFlowTests(unittest.TestCase):
    def test_experiments_have_repeated_cells_and_an_independent_pilot(self):
        for variant in range(1,13):
            with self.subTest(variant=variant):
                runs=plan(variant,73)
                phases={}
                for run in runs:
                    phases.setdefault(run.phase,set()).add(run.seed)
                for a,b in combinations(phases.values(),2):
                    self.assertFalse(a & b)
                factorial=[run for run in runs if run.phase=="двухфакторный"]
                self.assertEqual(len(factorial),4*REPEATS)
                self.assertEqual(len({run.levels for run in factorial}),4)
                self.assertEqual(len(phases["пилот"]),PILOT)
                self.assertTrue(all(run.params==runs[0].params for run in runs if run.phase=="пилот"))

    def test_required_repeats_use_the_critical_value_for_the_candidate_count(self):
        runs=plan(2,73)
        rows=[{"r5":2+(run.repeat%2)*.24} for run in runs]
        average,deviation,target,half,needed=precision(runs,rows)
        self.assertAlmostEqual(average,2.12)
        self.assertGreater(deviation,0)
        self.assertLess(half,target)
        self.assertEqual(needed,8)

    def test_all_variants_use_routed_native_blocks(self):
        counts = (4, 11, 6, 5, 6, 5, 13, 13, 10, 11, 17, 21)
        with TemporaryDirectory() as work:
            path = Path(work) / "model.alp"
            for variant, count in enumerate(counts, 1):
                with self.subTest(variant=variant):
                    make_model(variant, path)
                    _, model = load(path)
                    main = child(model, "ActiveObjectClasses/ActiveObjectClass")
                    blocks = {field(node, "Name"): node for node in children(child(main, "EmbeddedObjects"))}
                    self.assertEqual(len(blocks), count)
                    self.assertTrue(all(block_type(node).startswith("processmodeling.") for node in blocks.values()))
                    self.assertIn("processmodeling.Wait", {block_type(node) for node in blocks.values()})
                    self.assertEqual(field(main,"StartupCode"),"lab7StartModel();")
                    self.assertIsNotNone(child(model,"Experiments/ParamVariationExperiment"))
                    self.assertEqual(align_diagrams(model), 0)
                    segments = []
                    for link in children(child(main, "Connectors")):
                        names = {field(child(link, side+"EmbeddedObjectReference"), "ItemName")
                                 for side in ("Source", "Target")}
                        self.assertTrue(names <= blocks.keys())
                        x, y = xy(link)
                        points = [(x+dx, y+dy) for dx, dy in map(xy, children(child(link, "Points")))]
                        for a, b in zip(points, points[1:]):
                            direction = axis(a, b)
                            self.assertIsNotNone(direction)
                            for name, block in blocks.items():
                                if name not in names:
                                    self.assertFalse(overlaps(a, b, block_box(block)), (name, a, b))
                            segments.append((direction, a[1-direction], *sorted((a[direction], b[direction]))))
                    for (axis_a, lane_a, start_a, end_a), (axis_b, lane_b, start_b, end_b) in combinations(segments, 2):
                        if (axis_a, lane_a) == (axis_b, lane_b):
                            self.assertGreaterEqual(max(start_a, start_b), min(end_a, end_b))
                        if axis_a != axis_b:
                            self.assertFalse(start_a < lane_b < end_a and start_b < lane_a < end_b)
