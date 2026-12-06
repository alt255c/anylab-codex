"""Accept the thirty Lab 1 figures from the native AnyLogic windows."""
import hashlib
import json
from pathlib import Path

from capture_figures import digest, validate_capture_figure


CASES = (
    ("1.1", None), ("1.1", "ExpC1Q0"), ("1.1", "TriC1Q0"),
    ("1.2", None), ("1.2", "ExpC1Q5"),
    *(("1.2", f"ExpC1Q{q}") for q in range(5, 0, -1)),
    ("1.2", None), ("1.2", "ExpC1Q5"), ("1.2", "TriC1Q5"),
    ("1.3", "ExpC2Q4"), ("1.3", "ExpC3Q3"),
    ("1.3", "ExpC2Q4"), ("1.3", "ExpC3Q3"),
    *(("1.3", f"ExpC2Q{q}") for q in range(3, -1, -1)),
    *(("1.3", f"ExpC3Q{q}") for q in range(2, -1, -1)),
    ("1.3", None), ("1.3", "ExpC2Q4"), ("1.3", None), ("1.3", "ExpC3Q3"),
    ("1.3", "TriC2Q4"), ("1.3", "TriC3Q3"),
)


def verify_figure(number, path, evidence):
    task, experiment = CASES[number-1]
    path = Path(path).resolve()
    validate_capture_figure(path)
    figure = path.with_name(path.name+".figure.json")
    crop = None
    if figure.is_file():
        sources = json.loads(figure.read_text(encoding="utf-8"))["sources"]
        if len(sources) != 1:
            raise ValueError(f"Рисунок {number} · нужен один кадр AnyLogic без склейки")
        path = Path(sources[0]["path"]).resolve()
        crop = sources[0]["box"]
    if not path.is_relative_to(evidence.resolve()):
        raise ValueError(f"Рисунок {number} · исходный кадр должен быть рядом с материалами проверки")

    proof = json.loads(path.with_name(path.name+".capture.json").read_text(encoding="utf-8"))
    models = list((evidence.parent/task).glob("*.alp"))
    if experiment:
        result = proof.get("experiment_result", {})
        if (len(models) != 1 or result.get("sha256") != digest(models[0])
                or result.get("experiment") != experiment or result.get("state") != "finished"):
            raise ValueError(f"Рисунок {number} · нужен завершённый прогон {task} / {experiment} из итогового ALP")
        if crop:
            width, height = proof["dimensions"]
            minimum = .34 if number in {14, 15} else .50 if number in {12,26,28} else .40
            if crop[2]-crop[0] < width*.60 or crop[3]-crop[1] < height*minimum:
                raise ValueError(f"Рисунок {number} · покажите схему и результаты в одном кадре")
    elif Path(proof.get("window",{}).get("executable","")).name.casefold() != "anylogic.exe":
        raise ValueError(f"Рисунок {number} · нужен кадр редактора AnyLogic для {task}")
    elif (editor := proof.get("editor_model")) and (
            len(models) != 1 or editor.get("sha256") != digest(models[0])):
        raise ValueError(f"Рисунок {number} · нужен кадр редактора итоговой модели {task}")


def verify_document_figures(document, evidence):
    drawings=document.element.body.xpath(".//a:blip[@r:embed]")[3:]
    if len(drawings)!=len(CASES):
        raise ValueError("ЛР1 · нужны 30 иллюстраций по образцу")
    proof_paths={json.loads(sidecar.read_text(encoding="utf-8")).get("sha256"):
                 sidecar.with_name(sidecar.name.rsplit(".",2)[0])
                 for sidecar in evidence.glob("*.png.*.json")
                 if sidecar.name.endswith((".figure.json",".capture.json"))}
    for number,drawing in enumerate(drawings,1):
        from docx.oxml.ns import qn
        image=document.part.related_parts[drawing.get(qn("r:embed"))]
        signature=hashlib.sha256(image.blob).hexdigest()
        if signature not in proof_paths:
            raise ValueError(f"Рисунок {number} · отсутствует исходный PNG с протоколом захвата AnyLogic")
        verify_figure(number,proof_paths[signature],evidence)


def format_report(document):
    from docx.oxml import OxmlElement
    from docx.shared import Pt
    from docx.text.paragraph import Paragraph
    from lab3_report import format_body

    format_body(document)
    for shape in list(document.inline_shapes)[3:]:
        ratio=shape.height/shape.width
        width=min(Pt(448),round(Pt(370)/ratio))
        shape.width=width
        shape.height=round(width*ratio)
    for node in document.element.body.xpath("./w:p[w:r/w:drawing]"):
        Paragraph(node,document).paragraph_format.keep_with_next=True
    for table in document.tables[2:]:
        comparison=table.cell(0,0).text.strip()=="Эксперимент" and len(table.columns)>5
        if comparison:
            table.autofit=False
            for index,column in enumerate(table.columns):
                column.width=Pt(99 if index==0 else 47)
                for cell in column.cells:
                    cell.width=column.width
        for index,row in enumerate(table.rows):
            props=row._tr.get_or_add_trPr()
            if not props.xpath("./w:cantSplit"):
                props.append(OxmlElement("w:cantSplit"))
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    paragraph.paragraph_format.keep_with_next=index+1<len(table.rows)
                    if comparison:
                        for run in paragraph.runs:
                            run.font.size=Pt(10)
