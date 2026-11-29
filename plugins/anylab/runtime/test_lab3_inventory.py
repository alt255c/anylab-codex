import hashlib
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from lab3_inventory import annual_quantities


class AnnualQuantitiesTest(unittest.TestCase):
    def test_matching_completed_run_recovers_verified_year_quantities(self):
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            bundle = workspace / "Комплект"
            models = bundle / "3.3"
            models.mkdir(parents=True)
            evidence = bundle / "Проверка"
            evidence.mkdir()
            model = models / "Запасы.alp"
            defaults = {"Себестоимость": 25, "Распродажа": 10, "НормальнаяЦена": 35}
            initial = {"Дней": 0, "ПотериИзбыток": 0, "ПотериДефицит": 0}
            variables = "".join(
                f"<Variable><Name>{key}</Name><Properties><{tag}><Code>{value}</Code>"
                f"</{tag}></Properties></Variable>"
                for tag, values in (("DefaultValue", defaults), ("InitialValue", initial))
                for key, value in values.items()
            )
            model.write_text(f"""<Project><ActiveObjectClass><Name>Main</Name>
<Variables>{variables}</Variables>
<EmbeddedObject><Parameters><Parameter><Value><Code><![CDATA[
Дней++;
Избыток = Math.max(0, РазмерЗакупки - Спрос);
Недостаток = Math.max(0, Спрос - РазмерЗакупки);
ПотериИзбыток += Избыток * (Себестоимость - Распродажа);
ПотериДефицит += Недостаток * (НормальнаяЦена - Себестоимость);
]]></Code></Value></Parameter></Parameters></EmbeddedObject>
</ActiveObjectClass><SimulationExperiment><Name>Simulation</Name></SimulationExperiment></Project>""",
                             encoding="utf-8")
            result = evidence / "year-result.json"
            result.write_text(json.dumps({
                "state": "finished", "experiment": "Simulation", "model": str(model),
                "sha256": hashlib.sha256(model.read_bytes()).hexdigest(),
            }), encoding="utf-8")
            metrics = evidence / "year-metrics.csv"
            metrics.write_text("days,volume,profit,cost,over,under\n365,3400,11986150,435650,254310,181340\n",
                               encoding="utf-8")
            rows = [("Смоделировано дней", "365"), ("Годовая прибыль, руб.", "11 986 150"),
                    ("Все издержки, руб.", "435 650"), ("Потери от избытка, руб.", "254 310"),
                    ("Потери от дефицита, руб.", "181 340")]
            self.assertEqual(annual_quantities(models, evidence, rows), (1242180, 16954, 18134))
            self.assertIsNone(annual_quantities(models, evidence,
                                               [*rows[:-1], ("Потери от дефицита, руб.", "181 330")]))
