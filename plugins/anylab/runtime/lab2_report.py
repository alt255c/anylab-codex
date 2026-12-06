"""Verify that the diagrams and plots in Lab 2 come from the delivered models."""
import hashlib
import json
import re
from pathlib import Path

from capture_figures import digest, validate_capture_figure


CASES = {
    "4": ("2.1", None),
    "5": ("2.1", None),
    "6": ("2.1", "editor"),
    "7": ("2.1", "FixedProbabilities"),
    "8": ("2.1", "TriangularProbabilities"),
    "9": ("2.2", "editor"),
    "10": ("2.2", "Simulation"),
    "11": ("2.2", "VariationNoRep"),
    "12": ("2.2", "VariationRep"),
}


def verify_figure(key, image, evidence):
    task, experiment = CASES[key]
    evidence = Path(evidence).resolve()
    image = Path(image).resolve(strict=True)
    if not image.is_relative_to(evidence):
        raise ValueError(f"{task} · приложите снимок в папке «Проверка»")
    validate_capture_figure(image)
    recipe = image.with_name(image.name + ".figure.json")
    raw = image
    if recipe.is_file():
        sources = json.loads(recipe.read_text(encoding="utf-8"))["sources"]
        if len(sources) != 1:
            raise ValueError(f"{task} · требуется один кадр AnyLogic")
        raw = Path(sources[0]["path"]).resolve()
        if not raw.is_relative_to(evidence):
            raise ValueError(f"{task} · приложите исходный снимок")
    proof = json.loads(raw.with_name(raw.name + ".capture.json").read_text(encoding="utf-8"))
    models = list((evidence.parent / task).glob("*.alp"))
    if len(models) != 1:
        raise ValueError(f"{task} · рядом со снимком нужен итоговый ALP")
    checksum = digest(models[0])
    result = proof.get("experiment_result", {})
    from_editor=(proof.get("window", {}).get("executable", "").casefold()=="anylogic.exe"
                 and proof.get("editor_model", {}).get("sha256")==checksum)
    from_run=(result.get("sha256")==checksum and result.get("state")=="finished")
    if not (from_editor or from_run):
        raise ValueError(f"{task} · нужен кадр AnyLogic из итогового ALP")
    if experiment and experiment!="editor" and (not from_run or result.get("experiment")!=experiment):
        raise ValueError(f"{task} · нужен завершённый прогон {experiment} из итогового ALP")


def verify_document(document, evidence, variant):
    from docx.oxml.ns import qn

    variants = [match[1] for paragraph in document.paragraphs
                if (match := re.fullmatch(r"Вариант\s*(?:№\s*)?(\d+)", paragraph.text.strip(), re.I))]
    if variants != [str(variant)] * 2:
        raise ValueError(f"ЛР2 · в разделах исходных данных 2.1 и 2.2 укажите вариант {variant}")
    drawings = document.element.body.xpath(".//a:blip[@r:embed]")[3:]
    if len(drawings) != len(CASES):
        raise ValueError("ЛР2 · проверьте число иллюстраций по карте шаблона")
    paths = {json.loads(sidecar.read_text(encoding="utf-8")).get("sha256"):
             sidecar.with_name(sidecar.name.rsplit(".", 2)[0])
             for sidecar in evidence.glob("*.png.*.json")
             if sidecar.name.endswith((".figure.json", ".capture.json"))}
    for key, drawing in zip(CASES, drawings):
        blob = document.part.related_parts[drawing.get(qn("r:embed"))].blob
        image = paths.get(hashlib.sha256(blob).hexdigest())
        if image is None:
            raise ValueError(f"ЛР2 · для поля {key} отсутствует PNG с протоколом захвата AnyLogic")
        verify_figure(key, image, evidence)
