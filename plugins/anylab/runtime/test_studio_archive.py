from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from xml.etree import ElementTree as ET
import zipfile

from early_delivery import EXPERIMENTS, PARTS, validate_models
from studio_build import publish_archive, validate_archive


class StudioDelivery(TestCase):
    def archive(self, *paths):
        data=BytesIO()
        with zipfile.ZipFile(data,"w") as package:
            for path in ("Отчёт.docx","Отчёт.pdf",*paths):
                package.writestr(path,"test payload")
        return zipfile.ZipFile(data)

    def test_one_video_per_task_and_required_resources(self):
        valid=("4.1/Модель.alp","4.1/3d/train.dae","4.1/Демонстрация.mp4")
        with self.archive(*valid) as package:
            validate_archive(package,["4.1"],4)
        with self.archive(*valid,"4.1/Дополнение.mp4") as package:
            with self.assertRaisesRegex(ValueError,"mp4"):
                validate_archive(package,["4.1"],4)
        with self.archive(valid[0],valid[2]) as package:
            with self.assertRaisesRegex(ValueError,"3D"):
                validate_archive(package,["4.1"],4)

    def test_lower_labs_reject_video(self):
        with self.archive("3.1/Модель.alp") as package:
            validate_archive(package,["3.1"],3)
        with self.archive("3.1/Модель.alp","3.1/Демонстрация.mp4") as package:
            with self.assertRaisesRegex(ValueError,"mp4"):
                validate_archive(package,["3.1"],3)

    def test_lab1_packs_one_model_per_task_with_all_experiments(self):
        def write_model(path, names):
            root = ET.Element("AnyLogicWorkspace")
            model = ET.SubElement(root, "Model")
            experiments = ET.SubElement(model, "Experiments")
            for name in names:
                experiment = ET.SubElement(experiments, "SimulationExperiment")
                ET.SubElement(experiment, "Name").text = name
            if path.parent.name=="1.3":
                main=ET.SubElement(ET.SubElement(model,"ActiveObjectClasses"),"ActiveObjectClass")
                ET.SubElement(main,"Name").text="Main"
                blocks=ET.SubElement(main,"EmbeddedObjects")
                connectors=ET.SubElement(main,"Connectors")
                for number in range(3):
                    name=f"channel{number}"
                    block=ET.SubElement(blocks,"EmbeddedObject")
                    ET.SubElement(block,"Name").text=name
                    ET.SubElement(ET.SubElement(block,"ActiveObjectClass"),"ClassName").text="Delay"
                    wire=ET.SubElement(connectors,"Connector")
                    for side in ("Source","Target"):
                        ET.SubElement(ET.SubElement(wire,side+"EmbeddedObjectReference"),"ItemName").text=name
            path.parent.mkdir(parents=True, exist_ok=True)
            ET.ElementTree(root).write(path)

        with TemporaryDirectory() as work:
            target = Path(work) / "Комплект"
            archive = Path(work) / "Комплект.zip"
            for part in PARTS["1"]:
                write_model(target / part / "Модель.alp", EXPERIMENTS[part])
            for report in ("Отчёт.docx", "Отчёт.pdf"):
                (target / report).write_bytes(b"report fixture")

            lab13 = target / "1.3" / "Модель.alp"
            write_model(lab13, ("ExpC2Q4", "TriC2Q4"))
            with self.assertRaisesRegex(ValueError, "ExpC3Q3, TriC3Q3"):
                publish_archive(target, archive, "1")
            self.assertFalse(archive.exists())
            write_model(lab13, EXPERIMENTS["1.3"])

            stray = target / "Часть 4" / "lab1_3_c3_q3_tri.alp"
            write_model(stray, ("TriC3Q3",))
            with self.assertRaisesRegex(ValueError, "Часть 4/lab1_3_c3_q3_tri.alp"):
                publish_archive(target, archive, "1")
            stray.unlink()

            publish_archive(target, archive, "1")
            with zipfile.ZipFile(archive) as package:
                self.assertEqual(
                    set(package.namelist()),
                    {"Отчёт.docx", "Отчёт.pdf", "1.1/Модель.alp", "1.2/Модель.alp", "1.3/Модель.alp"},
                )

    def test_lab2_and_lab3_require_both_variations_and_enough_replications(self):
        with TemporaryDirectory() as work:
            target = Path(work)
            for lab, part, required in (("2", "2.2", 10), ("3", "3.3", 100)):
                root = ET.Element("AnyLogicWorkspace")
                experiments = ET.SubElement(ET.SubElement(root, "Model"), "Experiments")
                ET.SubElement(ET.SubElement(experiments, "SimulationExperiment"), "Name").text = "Simulation"
                for replicate in (False, True):
                    variation = ET.SubElement(experiments, "ParamVariationExperiment")
                    ET.SubElement(variation, "Name").text = f"Variation{replicate}"
                    properties = ET.SubElement(variation, "ReplicationsProperties")
                    ET.SubElement(properties, "UseReplication").text = str(replicate).lower()
                    count = ET.SubElement(properties, "ReplicationPerIteration")
                    count.text = str(required-1)
                location = target / part / "Модель.alp"
                location.parent.mkdir()
                ET.ElementTree(root).write(location)
                with self.assertRaisesRegex(ValueError, f"от {required} репликаций"):
                    validate_models(target, lab, part)
                count.text = str(required)
                if lab == "3":
                    ET.ElementTree(root).write(location)
                    with self.assertRaisesRegex(ValueError, "два эксперимента оптимизации"):
                        validate_models(target, lab, part)
                    for name in ("Optimization", "Optimization260"):
                        experiment = ET.SubElement(experiments, "OptimizationExperiment")
                        ET.SubElement(experiment, "Name").text = name
                ET.ElementTree(root).write(location)
                self.assertEqual(validate_models(target, lab, part), {part: str(location)})
