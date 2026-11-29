import json
import unittest
from pathlib import Path

from docx import Document

from lab3_equations import inventory_inputs, render_equations


RUNTIME=Path(__file__).parent
ASSIGNMENTS={
    row["id"]:row for row in json.loads((RUNTIME/"data/assignments.json").read_text(encoding="utf-8"))
}
TEMPLATE=RUNTIME/"templates/reports/lab-3.docx"


def plan(number):
    return {
        "variant":str(number),
        "tasks":[{"variant_data":ASSIGNMENTS[task]["variants"].get(str(number))}
                 for task in ("3.1","3.2","3.3")],
    }


class Lab3EquationsTest(unittest.TestCase):
    def test_inventory_rows_parse_for_all_variants(self):
        for number in ASSIGNMENTS["3.3"]["variants"]:
            with self.subTest(variant=number):
                self.assertEqual(set(inventory_inputs(plan(number))),{"N","σ","σ1","C1","C2","C3"})

    def test_word_equations_use_current_variant(self):
        report=Document(TEMPLATE)
        render_equations(report,plan(2))
        formulas=" ".join(report.element.body.xpath(".//m:oMath//m:t/text()"))
        self.assertIn("20·0,90 = 18",formulas)
        self.assertIn("3369,6",formulas)
        self.assertIn("3334,1",formulas)
        self.assertTrue(report.element.body.xpath(".//m:f"))

    def test_lottery_variant_uses_its_own_values(self):
        report=Document(TEMPLATE)
        render_equations(report,plan(3))
        formulas=" ".join(report.element.body.xpath(".//m:oMath//m:t/text()"))
        self.assertIn("50·3150 = 157500",formulas)
        self.assertIn("3300,0",formulas)
        self.assertNotIn("20·0,90",formulas)


if __name__=="__main__":
    unittest.main()
