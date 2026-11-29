"""Keep Lab 3 report captions, drawings and short tables together in Word and PDF."""

import re

from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt
from docx.table import Table
from docx.text.paragraph import Paragraph


CAPTION = re.compile(r"^(Таблица|Рисунок)\s+(\d+)\s*[—–−-]")
HEADING = re.compile(r"^\d+(?:\.\d+)?\.?\s+[\w]")
NUMBER = re.compile(r"^[−-]?\d+(?:[\u00a0\u202f ]\d{3})*(?:[.,]\d+)?$")


def _set_caption(paragraph):
    """Remove the template's SEQ fields after the literal caption has been filled."""
    text = paragraph.text.strip()
    runs = paragraph.runs
    if paragraph._p.xpath(".//w:instrText") and runs:
        first = next((run for run in runs if run.text), runs[0])
        first.text = text
        for run in runs:
            if run._r is not first._r:
                run._r.getparent().remove(run._r)
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.keep_together = True


def _figure_with_caption(caption):
    node = caption._p.getprevious()
    blanks = []
    while node is not None and node.tag == qn("w:p"):
        if node.xpath(".//w:drawing | .//w:pict"):
            for preceding in [node, *blanks]:
                fmt = Paragraph(preceding, caption._parent).paragraph_format
                fmt.keep_together = fmt.keep_with_next = True
            return
        if node.xpath(".//w:t[normalize-space()] | .//w:sectPr"):
            return
        blanks.append(node)
        node = node.getprevious()


def _short_table(table, number):
    rows = table.rows
    is_listing = len(table.columns) == 1
    keep = len(rows) <= 12 and (not is_listing or len(table.cell(0, 0).text.splitlines()) <= 32)
    widths = {2: (165, 92), 12: (170, 100), 16: (169, 88, 88)}.get(number)
    if widths and len(widths) == len(table.columns):
        for column, width in zip(table.columns, widths):
            column.width = Pt(width)
        table.autofit = False
    for index, row in enumerate(rows):
        if not is_listing or keep:
            props = row._tr.get_or_add_trPr()
            if props.find(qn("w:cantSplit")) is None:
                props.append(OxmlElement("w:cantSplit"))
        for column, cell in enumerate(row.cells):
            if widths and column < len(widths):
                cell.width = Pt(widths[column])
            if number and column and NUMBER.fullmatch(cell.text.strip()):
                props = cell._tc.get_or_add_tcPr()
                if props.find(qn("w:noWrap")) is None:
                    props.append(OxmlElement("w:noWrap"))
            if is_listing:
                paragraphs = cell.paragraphs
                while len(paragraphs) > 1 and not paragraphs[-1].text.strip():
                    trailing = paragraphs.pop()._p
                    if trailing.xpath(".//w:drawing | .//w:pict"):
                        break
                    trailing.getparent().remove(trailing)
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.keep_with_next = keep and index < len(rows) - 1


def _insert_label(before, text, *, heading=False):
    paragraph = before.insert_paragraph_before(text)
    if heading:
        paragraph.style = before.style
        run = paragraph.runs[0]
        run.bold = True
        run.font.name = "Times New Roman"
        run.font.size = Pt(13)
        paragraph.paragraph_format.space_before = Pt(6)
        # Old fills sometimes used the empty heading field for an explanation.
        runs = [run for run in before.runs if run.text.strip()]
        if runs and all(run.bold and run.font.size and run.font.size.pt >= 13 for run in runs):
            for run in runs:
                run.bold = False
                run.font.size = Pt(12)
            before.paragraph_format.first_line_indent = Cm(1.25)
    else:
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.keep_with_next = True
    paragraph.paragraph_format.keep_together = True


def _restore_sections(document, paragraphs, figures):
    for figure, task, title in ((12, 2, "4. 3D-анимация"),
                                (26, 3, "6.1 Эксперимент без репликаций"),
                                (29, 3, "6.2 Эксперимент со 100 репликациями")):
        target = figures.get(figure)
        section = paragraphs.get(task, [])
        label = re.compile(r"^" + re.escape(title.split()[0]) + r"\.?\s")
        if target is None or any(label.match(p.text.strip()) for p in section):
            continue
        if figure == 12:
            scene = figures.get(13)
            if not scene or not all(re.search(r"\b3[дd]\b|сцен[аыуеы]", p.text, re.IGNORECASE)
                                    for p in (target, scene)):
                continue
        # Place the subsection before its first explanatory paragraph or figure.
        for previous in target._p.itersiblings(preceding=True):
            text = "".join(previous.xpath(".//w:t/text()")).strip()
            if previous.tag != qn("w:p") or CAPTION.match(text) or HEADING.match(text):
                break
            target = Paragraph(previous, document)
            if text and figure != 12:
                break
        _insert_label(target, title, heading=True)


def _listing_title(task, listing, text):
    if re.match(r"^Количество экспериментов\s*=", text):
        return "Вывод консоли AnyLogic по серии прогонов"
    if task == 1 and text.startswith("Вызов в конце серии"):
        return "Вызов статистики по окончании серии"
    if re.search(r"[;{}]|\btraceln\(", text):
        return f"Листинг {listing} – Код обработки результатов в AnyLogic"
    return None


def _keep_final_conclusion(paragraphs):
    heading = next((i for i,p in enumerate(paragraphs) if p.text.strip()=="9. Вывод"), None)
    if heading is None:
        return
    block = paragraphs[heading:]
    if sum(len(p.text) for p in block) <= 1800:
        for paragraph in block[:-1]:
            paragraph.paragraph_format.keep_with_next = True


def polish_body(document):
    """Lay out the report text after the template fields and data tables are filled."""
    task = listing = 0
    paragraphs = {}
    figures = {}
    table_caption = None
    for node in list(document.element.body):
        if node.tag == qn("w:p"):
            paragraph = Paragraph(node, document)
            text = paragraph.text.strip()
            match = re.fullmatch(r"Задача\s*№\s*([123])", text)
            if match:
                task, listing = int(match[1]), 0
                paragraphs[task] = []
            if not task:
                continue
            paragraphs[task].append(paragraph)
            match = CAPTION.match(text)
            if match:
                _set_caption(paragraph)
                if match[1] == "Рисунок":
                    figures[int(match[2])] = paragraph
                    _figure_with_caption(paragraph)
                    paragraph.paragraph_format.keep_with_next = False
                else:
                    table_caption = int(match[2])
                    paragraph.paragraph_format.keep_with_next = True
            elif HEADING.match(text):
                paragraph.paragraph_format.keep_with_next = True
            elif text == "Вывод":
                for run in paragraph.runs:
                    run.bold = True
                paragraph.paragraph_format.keep_with_next = True
        elif task and node.tag == qn("w:tbl"):
            table = Table(node, document)
            _short_table(table, table_caption)
            table_caption = None
            if len(table.columns) == 1:
                listing += 1
                previous = node.getprevious()
                if previous is not None and previous.tag == qn("w:p"):
                    caption = Paragraph(previous, document)
                    if caption.text.strip().startswith("Листинг"):
                        caption.paragraph_format.keep_with_next = True
                    elif not caption.text.strip():
                        title = _listing_title(task, listing, table.cell(0, 0).text.strip())
                        if title:
                            caption.add_run(title)
                            fmt = caption.paragraph_format
                            fmt.line_spacing = None
                            fmt.keep_with_next = fmt.keep_together = True
                            caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _restore_sections(document, paragraphs, figures)
    _keep_final_conclusion(paragraphs.get(3,[]))


def validate_layout(document):
    texts=[paragraph.text.strip() for paragraph in document.paragraphs]
    numbered={"Таблица": [], "Рисунок": []}
    required=("Задача №1","Задача №2","4. 3D-анимация","Задача №3",
              "6.1 Эксперимент без репликаций","6.2 Эксперимент со 100 репликациями")
    positions=[]
    for heading in required:
        if texts.count(heading)!=1:
            raise ValueError(f"ЛР3 · в шаблоне должен быть один заголовок «{heading}».")
        positions.append(texts.index(heading))
    if positions!=sorted(positions):
        raise ValueError("ЛР3 · проверьте порядок задач и подразделов.")
    for text in texts:
        match=CAPTION.match(text)
        if match:
            numbered[match[1]].append(int(match[2]))
        if re.match(r"^Источник(?:\s+данных)?\s*:",text,re.I):
            raise ValueError("ЛР3 · служебная ссылка должна быть в протоколе проверки.")
    for label,count in (("Таблица",16),("Рисунок",35)):
        if numbered[label]!=list(range(1,count+1)):
            raise ValueError(f"ЛР3 · проверьте порядок и нумерацию подписей «{label}» (1–{count}).")
