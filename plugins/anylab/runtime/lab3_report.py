"""Acceptance rules for the bundled Lab 3 report."""
import csv
import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from capture_figures import digest, validate_capture_figure


# Figure slots replaced by native console transcripts in the DOCX.
CONSOLE = {
    "11": ("Рисунок 8", "Статистика серии из 1 000 периодов в консоли AnyLogic"),
    "22": ("Рисунок 19", "Вывод варьирования входной интенсивности в консоли AnyLogic"),
    "31": ("Рисунок 27", "Вывод серии без репликаций в консоли AnyLogic"),
    "35": ("Рисунок 30", "Вывод серии со 100 репликациями в консоли AnyLogic"),
}
RESULTS = {"9", "12", "13", "18", "21", "23", "24", "28", "32", "36", "38", "40"}
RECEIPT = "Отчёт ЛР3 — проверка.json"
LEGACY_TEMPLATES = {
    "ee93389bd6024e6959219f8455d6e968991ad879c7d4d79e0d1155a0f2bd8f2e",
    "9932d8b118cff9a5c333f97c99d0eb29e01bc60611c0fc85217fab6c4818f35c",
}
REPORTS = Path(__file__).resolve().parent / "templates" / "reports"


def report_template(directory, plan):
    from reference_docx import inspect_reference

    saved = digest(directory / "reference.docx")
    template = REPORTS / "lab-3.docx"
    layout = inspect_reference(template)
    if saved != plan["report_sha256"] or saved not in {layout["sha256"], *LEGACY_TEMPLATES}:
        raise ValueError("ЛР3 · копия шаблона изменена. Восстановите reference.docx из комплекта AnyLab.")
    layout["fill_fields"] = json.loads((REPORTS / "lab-3.fields.json").read_text(encoding="utf-8"))
    return template, layout


def remove_source_notes(document):
    from docx.text.paragraph import Paragraph

    nodes = document.element.body.xpath(".//w:p")
    for node in nodes:
        paragraph = Paragraph(node, document)
        if re.match(r"^\s*Источник(?:\s+данных)?\s*:", paragraph.text, re.I):
            paragraph.clear()


def normalize_saved_figures(images, paragraphs, evidence):
    """Reuse the full run and all-histograms crop in their respective slots."""
    caption = paragraphs.get("267", "")
    caption = "".join(caption) if isinstance(caption,list) else caption
    if "гистограмма выполненных заказов" not in caption:
        return images
    try:
        panel = Path(images["12"])
        recipe = panel.with_name(panel.name + ".figure.json")
        items = json.loads(recipe.read_text(encoding="utf-8"))["sources"]
        if len(items)!=1:
            return images
        source = Path(items[0]["path"]).resolve(strict=True)
        if source.is_relative_to(evidence.resolve()):
            return {**images, "12":str(source), "13":str(panel)}
    except (OSError,KeyError,TypeError,ValueError):
        pass
    return images


def preserve_legacy_paragraphs(document, paragraphs, managed):
    from docx.shared import Cm, Pt
    from docx.text.paragraph import Paragraph

    nodes = document.element.body.xpath(".//w:p")
    for key in ("447", "488", "649", "704", "753", "782", "808"):
        original = paragraphs.get(key, "")
        original = "".join(original) if isinstance(original, list) else original
        title = managed[key]["text"]
        if not original or original.strip().rstrip(":")==title or re.match(r"^\s*Вывод\s*:",original):
            continue
        heading = Paragraph(nodes[int(key)-1], document)
        node = heading._p.getnext()
        if node is None or node.tag.rsplit("}",1)[-1] != "p":
            continue
        follower = Paragraph(node, document)
        if not follower.text.strip() and not node.xpath(".//w:drawing | .//w:br"):
            body = follower
            body.text = original
        else:
            body = follower.insert_paragraph_before(original)
        body.style = "Normal"
        body.paragraph_format.line_spacing = 1.15
        body.paragraph_format.first_line_indent = Cm(1.25)
        body.paragraph_format.space_after = Pt(4)


def console_evidence(directory):
    """Use saved console lines that agree with the bridge's completed run log."""
    roles = {
        "11": lambda s: re.search(r"(?m)^Количество экспериментов\s*=\s*1000(?:\.0)?\s*$",s),
        "22": lambda s: len(re.findall(r"(?m)^Интенсивность\s*=",s)) >= 10,
        "31": lambda s: len(re.findall(r"(?m)^.*Репликаций\s*=\s*1(?:\.0)?[ \t]*$",s)) >= 10,
        "35": lambda s: len(re.findall(r"(?m)^.*Репликаций\s*=\s*100(?:\.0)?[ \t]*$",s)) >= 10,
    }
    candidates={key:{} for key in roles}
    work=directory.parent.parent.resolve()
    for path in sorted(directory.glob("*-console.txt")):
        proof=path.with_name(path.name.removesuffix("-console.txt")+"-result.json")
        try:
            result=json.loads(proof.read_text(encoding="utf-8"))
            if result.get("state")!="finished":
                continue
            log=Path(result["console_log"]).resolve()
            if not log.is_relative_to(work):
                continue
            payload=path.read_text(encoding="utf-8-sig").strip()
            if payload not in log.read_text(encoding="utf-8-sig").strip():
                continue
        except (OSError,KeyError,ValueError):
            continue
        for key,matches in roles.items():
            if matches(payload):
                candidates[key][payload]=path
    return {key:(next(iter(matches.values())),next(iter(matches)))
            for key,matches in candidates.items() if len(matches)==1}


def write_console_blocks(document, consoles):
    from docx.shared import Pt
    from docx.text.paragraph import Paragraph
    from reference_docx import fields

    _,figures=fields(document)
    for key,(path,content) in consoles.items():
        node=figures[key].xpath("ancestor::w:p[1]")[0]
        drawing=figures[key].xpath("ancestor::w:drawing[1]")[0]
        drawing.getparent().remove(drawing)
        paragraph=Paragraph(node,document)
        paragraph.paragraph_format.keep_with_next=True
        paragraph.paragraph_format.line_spacing=1
        paragraph.alignment=None
        run=paragraph.add_run(content)
        run.font.name="Consolas"
        run.font.size=Pt(8)
        label,title=CONSOLE[key]
        caption=Paragraph(node.getnext(),document)
        caption.text=f"{label} – {title}"


def restore_series(table, console):
    labels={"С задержкой":"Заказы с задержкой", "Вовремя":"Заказы вовремя",
            "Отказы":"Невыполненные заказы","Выполненные":"Выполненные заказы"}
    rows=rows_of(table)
    for row in rows[1:]:
        name=labels.get(row[0])
        if not name:
            continue
        match=re.search(rf"(?m)^{name}:\s*Среднее\s*=\s*([\d.,]+)\s*"
                         r"Минимум\s*=\s*([\d.,]+)\s*Максимум\s*=\s*([\d.,]+)",console)
        if not match:
            continue
        mean,minimum,maximum=(Decimal(value.replace(",",".")) for value in match.groups())
        if abs(Decimal(row[2].replace(",","."))-mean)<=Decimal("0.0005"):
            row[1]=format(minimum.normalize(),"f").replace(".",",")
            row[3]=format(maximum.normalize(),"f").replace(".",",")
    set_rows(table,rows)


def restore_model_listings(document, models):
    from xml.etree import ElementTree as ET
    from docx.shared import Pt
    from docx.text.paragraph import Paragraph

    def project(task):
        files=list((models/task).glob("*.alp"))
        return ET.parse(files[0]) if len(files)==1 else None

    orders=project("3.1")
    inventory=project("3.3")
    listings=[]
    if orders is not None:
        for table_index,name in ((5,"ПроверитьЗавершениеПериода"),(6,"ВыводСтатистики")):
            body=next((node.findtext("Body") for node in orders.findall(".//Function")
                       if node.findtext("Name")==name),None)
            if body:
                listings.append((table_index,name,body))
    if inventory is not None:
        for block in inventory.findall(".//EmbeddedObject"):
            if block.findtext("Name")=="Дни":
                body=next((node.findtext("Value/Code") for node in block.findall("Parameters/Parameter")
                           if node.findtext("Name")=="onExit"),None)
                if body:
                    listings.append((15,"Действие на выходе из блока «Дни»",body))
                break
    for index,name,body in listings:
        table=document.tables[index]
        caption=Paragraph(table._tbl.getprevious(),document)
        number=1 if index==15 else index-4
        caption.text=f"Листинг {number} – {name}"
        caption.paragraph_format.keep_with_next=True
        caption.paragraph_format.line_spacing=1
        cell=table.cell(0,0)
        cell.text=body.strip()
        run=cell.paragraphs[0].runs[0]
        run.font.name="Consolas"
        run.font.size=Pt(8)


def validate_figures(images, directory):
    directory=directory.resolve()
    seen={}
    errors=[]
    for key, location in images.items():
        if key in CONSOLE:
            continue
        image=Path(location).resolve(strict=True)
        if not image.is_relative_to(directory):
            raise ValueError(f"Иллюстрация {key}: сохраните кадр в папке «Проверка»")
        try:
            validate_capture_figure(image)
            checksum=digest(image)
            if checksum in seen:
                raise ValueError(f"кадр полностью совпадает с иллюстрацией {seen[checksum]}")
            seen[checksum]=key
            recipe=image.with_name(image.name+".figure.json")
            sources=json.loads(recipe.read_text(encoding="utf-8"))["sources"] if recipe.is_file() else [{"path":str(image)}]
            for source in sources:
                path=Path(source["path"]).resolve(strict=True)
                if not path.is_relative_to(directory):
                    raise ValueError("Приложите исходный кадр к комплекту")
                proof=json.loads(path.with_name(path.name+".capture.json").read_text(encoding="utf-8"))
                if key=="4" and proof.get("window",{}).get("executable","").casefold()!="anylogic.exe":
                    raise ValueError("Нужен снимок схемы расчёта исходов из редактора AnyLogic")
                if key in RESULTS and proof.get("experiment_result",{}).get("state")!="finished":
                    raise ValueError("Нужен кадр окна завершённого эксперимента, снятый при прогоне")
                if key=="16" and proof.get("window",{}).get("executable","").casefold()=="anylogic.exe":
                    raise ValueError("рисунок 13 требует 3D-кадр из окна модели 3.2, сейчас выбран редактор")
        except (OSError, ValueError, KeyError) as error:
            errors.append(f"поле снимка {key}: {error}")
    if errors:
        raise ValueError("; ".join(errors))


def rows_of(table):
    return [[cell.text.strip() for cell in row.cells] for row in table.rows]


def set_rows(table, rows):
    from copy import deepcopy

    while len(table.rows)<len(rows):
        table._tbl.append(deepcopy(table.rows[-1]._tr))
    for row,values in zip(table.rows,rows):
        for cell,value in zip(row.cells,values):
            runs=cell.paragraphs[0].runs
            if len(cell.paragraphs)==1 and runs:
                runs[0].text=value
                for run in runs[1:]:
                    run.text=""
            else:
                cell.text=value
    for row in table.rows[len(rows):]:
        table._tbl.remove(row._tr)


def set_caption(document, number, title):
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    for paragraph in document.paragraphs:
        if re.match(rf"^Таблица\s+{number}\s*[—–−-]",paragraph.text):
            runs=paragraph.runs
            runs[0].text=f"Таблица {number} – {title}"
            for run in runs[1:]:
                run.text=""
            paragraph.alignment=WD_ALIGN_PARAGRAPH.CENTER
            paragraph.paragraph_format.keep_with_next=True
            return


def bank_parameters(folder):
    from xml.etree import ElementTree as ET

    files=list(folder.glob("*.alp")) if folder else []
    if len(files)!=1:
        return None
    project=ET.parse(files[0])
    blocks={block.findtext("Name","").casefold():{
        parameter.findtext("Name"):parameter.findtext("Value/Code")
        for parameter in block.findall("Parameters/Parameter")}
        for block in project.findall(".//EmbeddedObject")}
    fields=(("source","rate","Source","Интенсивность прибытия, клиент/мин"),
            ("queue","capacity","Queue","Вместимость очереди"),
            ("atm","delayTime","ATM","Время обслуживания, мин"),
            ("service","delayTime","Service","Время обслуживания, мин"),
            ("service","queueCapacity","Service","Вместимость очереди"),
            ("tellers","capacity","ResourcePool","Число сотрудников"))
    rows=[(name,label,blocks.get(block,{}).get(field)) for block,field,name,label in fields]
    if all(value for _,_,value in rows):
        return [("Элемент","Параметр","Значение"),*rows]
    return None


def bank_sweep(evidence, rows):
    """Recover time in system from the same runs as the saved queue and wait figures."""
    if evidence is None or rows[0][-1] != "Ожидание, мин":
        return None

    def number(value):
        return Decimal(value.replace(",", "."))

    expected=[tuple(map(number,row)) for row in rows[1:] if any(row)]
    matching=set()
    for path in evidence.glob("*.csv"):
        try:
            with path.open(encoding="utf-8-sig",newline="") as file:
                reader=csv.DictReader(file)
                if not {"rate","queue","wait","system"} <= set(reader.fieldnames or []):
                    continue
                measurements=list(reader)
            if len(measurements)!=len(expected):
                continue
            values=[]
            for (rate,queue,wait),run in zip(expected,measurements):
                if (number(run["rate"])!=rate or abs(number(run["queue"])-queue)>Decimal("0.0005")
                        or abs(number(run["wait"])-wait)>Decimal("0.0005")):
                    break
                values.append(number(run["system"]))
            else:
                matching.add(tuple(values))
        except (OSError,TypeError,ValueError,InvalidOperation):
            continue
    if len(matching)==1:
        return [("Интенсивность, клиент/мин","Средняя длина очереди, чел.","Среднее время в системе, мин"),
                *((str(rate).replace(".",","),str(queue).replace(".",","),f"{system:.3f}".replace(".",","))
                  for (rate,queue,_),system in zip(expected,matching.pop()))]
    return None


def align_table_content(document, model_directory, evidence, consoles):
    tables=document.tables
    unavailable="Не измерено"
    if len(tables)<21:
        raise ValueError("ЛР3 · отсутствуют таблицы образца")
    settings=bank_parameters(model_directory/"3.2" if model_directory else None)
    if rows_of(tables[9])[0][:2]!=["Элемент","Параметр"]:
        if not settings:
            raise ValueError("Таблица 6 ЛР3 · укажите настройки блоков банка из модели 3.2")
        set_rows(tables[9],settings)
    series=rows_of(tables[7])
    if "Один период" in series[0] and "Среднее серии" in series[0]:
        mean=series[0].index("Среднее серии")
        set_rows(tables[7],[("Показатель","Минимум","Среднее","Максимум"),
                            *((row[0],unavailable,row[mean],unavailable) for row in series[1:] if row[0])])
        set_caption(document,4,"Минимум, среднее и максимум по серии прогонов")
    if "11" in consoles:
        restore_series(tables[7],consoles["11"][1])
    theory=rows_of(tables[8])
    if theory[0]==["Показатель","Теория","Серия"]:
        theory[0]=["Показатель","Теоретическое значение","Моделирование"]
        set_rows(tables[8],theory)
    baseline=rows_of(tables[10])
    if not any("использован" in row[0].lower() for row in baseline[1:]):
        baseline.insert(1,["Использование банкомата",unavailable])
        set_rows(tables[10],baseline)
    sweep=rows_of(tables[11])
    if sweep[0]==["λ, клиент/мин","Очередь, чел.","Ожидание, мин"]:
        sweep=bank_sweep(evidence,sweep) or [
            ("Интенсивность, клиент/мин","Средняя длина очереди, чел.","Среднее время в системе, мин"),
            *((row[0],row[1],unavailable) for row in sweep[1:] if row[0])]
        set_rows(tables[11],sweep)
        set_caption(document,8,"Зависимость длины очереди и времени в системе от интенсивности")
    scenario=rows_of(tables[13])
    if scenario[0] and scenario[-1][0]=="Равновероятный":
        scenario[-1][0]="50/50"
        set_rows(tables[13],scenario)
    if rows_of(tables[12])[1][0].startswith("Интенсивность"):
        actual=next((row for row in scenario[1:] if row[0]=="Адаптивный"),None)
        if actual:
            metrics=list(zip(scenario[0][1:],actual[1:]))
            if not any("использован" in label.lower() for label,_ in metrics):
                metrics.append(("Использование банкомата",unavailable))
            set_rows(tables[12],[("Показатель","Значение"),*metrics])
            set_caption(document,9,"Результаты адаптивного распределения")
    if scenario[0]==["Сценарий","Очередь, чел.","Ожидание, мин","Время в офисе, мин"]:
        set_rows(tables[13],[("Условие","Длина очереди, чел.","Время в системе, мин","Использование банкомата"),
                             *((row[0],row[1],row[3],unavailable) for row in scenario[1:] if row[0])])
    annual=rows_of(tables[16])
    if any(row[0]=="Потери от избытка, руб." for row in annual[1:]) and not any(
            row[0].startswith("Спрос") for row in annual[1:]):
        from lab3_inventory import annual_quantities
        recovered=annual_quantities(model_directory/"3.3" if model_directory else None,evidence,annual[1:])
        values=[f"{value:,}".replace(",","\u202f") for value in recovered] if recovered else [unavailable]*3
        annual[1:1]=list(zip(("Спрос за год, уп.","Избыток за год, уп.","Недостаток за год, уп."),values))
        set_rows(tables[16],annual)
        if recovered:
            from docx.text.paragraph import Paragraph
            source=Paragraph(tables[16]._tbl.getnext(),document)
            source.insert_paragraph_before("Объёмы восстановлены по фактическим потерям и ценам модели. "
                                           "Спрос равен выпуску за год за вычетом избытка и с добавлением дефицита.")
    first, second=rows_of(tables[19]),rows_of(tables[20])
    if len(first)==len(second)==3 and first[0][0].startswith("Выпуск") and second[0][0].startswith("Выпуск"):
        deviations=rows_of(tables[14])[1:]
        std=next((v for name,symbol,v in deviations if symbol=="σ" or name.lower().startswith("отклонение")),None)
        higher=next((v for name,symbol,v in deviations if symbol=="σ1" or name.lower().startswith("повышенное отклонение")),None)
        set_rows(tables[19],[("Показатель","Теория","OptQuest"),*zip(first[0],first[2],first[1])])
        set_caption(document,15,"Сравнение аналитического расчёта и OptQuest")
        if std and higher:
            set_rows(tables[20],[("Показатель",f"σ = {std}",f"σ = {higher}"),*zip(first[0],first[1],second[1])])
            set_caption(document,16,"Сравнение результатов OptQuest при двух значениях σ")


def format_tables(document, plan, *, model_directory=None, evidence=None, consoles=None):
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.shared import Pt
    from lab3_equations import inventory_inputs, lottery_inputs, order_inputs

    def number(value):
        return f"{value:,}".replace(",", "\u202f").replace(".", ",")

    def probability(value):
        return f"{value:.2f}".replace(".",",")

    orders=order_inputs(plan)
    lottery=lottery_inputs(plan)
    if orders:
        count,late,on_time,failed=orders
        table=document.tables[2]
        rows=(("Показатель","Значение"),("Заказов за период N",number(count)),
              ("Вероятность задержки P₁",probability(late)),("Вероятность доставки вовремя P₂",probability(on_time)),
              ("Вероятность отказа P₃",probability(failed)))
        set_rows(table,rows)
        set_caption(document,1,"Исходные данные задачи (вариант 2)")
        set_rows(document.tables[3],[("Индикатор I","Вероятность"),
                                     ("0 – заказ не выполнен",probability(failed)),("1 – заказ выполнен",probability(late+on_time)),
                                     ("Сумма","1,00")])
        set_caption(document,2,"Распределение индикатора выполнения одного заказа")
        intervals=rows_of(document.tables[4])
        if intervals[0]==["Исход","Интервал U"]:
            set_rows(document.tables[4],[("Интервал U","Исход"),*((row[1],row[0]) for row in intervals[1:])])
    elif lottery:
        count,prizes,chances=lottery
        set_rows(document.tables[2],[("Показатель","Значение"),
                                     *zip(("Вероятность выигрыша автомобиля P₁", "Вероятность выигрыша техники P₂",
                                           "Вероятность выигрыша аксессуаров P₃"), map(probability,chances)),
                                     *zip(("Стоимость автомобиля, руб.","Стоимость техники, руб.",
                                           "Стоимость аксессуаров, руб."),map(number,prizes)),
                                     ("Количество билетов N",number(count))])
        set_caption(document,1,"Исходные данные задачи (вариант 3)")
        set_rows(document.tables[3],[("Выигрыш X, руб.","Вероятность P"),
                                     *zip(map(number,prizes),map(probability,chances)),
                                     ("0",probability(1-sum(chances))),("Сумма","1,00")])
    inventory=inventory_inputs(plan)
    if inventory:
        labels={"N":"Средний спрос, уп./сут.","σ":"Стандартное отклонение спроса, уп.",
                "C1":"Продажная цена, руб.","C2":"Себестоимость, руб.","C3":"Цена при распродаже, руб.",
                "σ1":"Повышенное отклонение спроса, уп."}
        set_rows(document.tables[14],[("Параметр","Обозначение","Значение"),
                                      *((label,key,number(inventory[key])) for key,label in labels.items())])
    align_table_content(document,model_directory,evidence,consoles or {})
    # One-column boxes in the reference carry source code or console output.
    numbered=[table for table in document.tables[2:] if len(table.columns)>=2]
    if len(numbered)!=16:
        raise ValueError("ЛР3 · в отчёте должны быть все 16 таблиц образца")
    for number,table in enumerate(numbered,1):
        for row,values in zip(table.rows[1:],rows_of(table)[1:]):
            if not any(values):
                table._tbl.remove(row._tr)
        if len(table.rows)<2:
            raise ValueError(f"Таблица {number} ЛР3 пуста. Заполните её по данным модели или эксперимента.")
        for index,values in enumerate(rows_of(table),1):
            if not all(values):
                raise ValueError(f"Таблица {number} ЛР3 · строка {index} содержит пустую ячейку.")
        table.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
        for index,row in enumerate(table.rows):
            row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
            for column,cell in enumerate(row.cells):
                value=cell.text.strip()
                if re.fullmatch(r"(?i)(?:источник(?: данных)?|страница|номер страницы)",value):
                    raise ValueError("Ссылку на источник укажите под таблицей, числовые данные — в её ячейках")
                route_label=number==10 and column==0 and value=="50/50"
                if not route_label and re.search(r"\s+/\s+|\s+\|\s+|^[-+]?\d+[.,]?\d*(?:\s*/\s*[-+]?\d+[.,]?\d*)+$",value):
                    raise ValueError(f"Разнесите показатели по отдельным ячейкам таблицы: {value[:100]}")
                for paragraph in cell.paragraphs:
                    paragraph.paragraph_format.space_after=Pt(2)
                    if index==0:
                        paragraph.alignment=WD_ALIGN_PARAGRAPH.CENTER
                    for run in paragraph.runs:
                        run.font.name="Times New Roman"
                        run.font.size=Pt(11)
                        run.bold=index==0


def check_report_content(document, captions, images, consoles, evidence):
    problems=[]
    try:
        validate_figures(images,evidence)
    except ValueError as error:
        problems.append(str(error))
    for key,(label,title) in CONSOLE.items():
        if key not in consoles:
            problems.append(f"{label}: {title}. Приложите проверенный -console.txt и -result.json завершённого прогона")
    for key,label,role,pattern in (
            ("143","Рисунок 4","настройки блоков завершения заказов",r"\bSink\b|блок\w*\s+(?:завершения|выхода)"),
            ("360","Рисунок 12","разметка банковского офиса",r"разметк|waitingArea|customerPlaces"),
            ("362","Рисунок 13","3D-анимация банковского офиса",r"3\s*D|трёхмер|трехмер"),
            ("442","Рисунок 18","нативные графики длины очереди и времени в системе",
             r"врем(?:я|ени)\s+в\s+(?:системе|офисе|банке)|врем(?:я|ени)\s+пребывания"),
            ("584","Рисунок 23","панель свойств Source в модели управления запасами",r"настройк|свойств"),
            ("606","Рисунок 24","панель свойств SelectOutput с условием ветвления",r"настройк|свойств|услови")):
        if not re.search(pattern,captions.get(key,""),re.I):
            problems.append(f"{label}: нужен кадр и подпись по образцу ({role})")
    tables=[table for table in document.tables[2:] if len(table.columns)>=2]
    for index,table in enumerate(tables,1):
        missing=[row[0] for row in rows_of(table)[1:]
                 if any(re.search(r"\b(?:не измерен\w*|нет данных|не получен\w*|н/?д)\b",value,re.I)
                        or value in {"—","–","-","?"} for value in row[1:])]
        if missing:
            problems.append(f"Таблица {index}: добавьте проверенные значения для строк {', '.join(missing)}"
                            +(". Для ATM снимите статистику загрузки для базового и обоих сравниваемых прогонов."
                              if index in {7,9,10} else ""))
    if problems:
        raise ValueError("ЛР3 · отчёт требует исправлений:\n"+"\n".join(problems))


def cover_nodes(document):
    for node in document.element.body:
        if node.xpath("./w:r/w:t/text()") and "".join(node.xpath("./w:r/w:t/text()")).startswith("Задача"):
            break
        yield node


def cover_layout(document):
    """Compare cover formatting while allowing title fields to be filled."""
    from copy import deepcopy
    from lxml import etree
    result=[]
    for original in cover_nodes(document):
        node=deepcopy(original)
        for text in node.xpath(".//w:t"):
            text.text=""
            text.attrib.clear()
        result.append(etree.tostring(node,method="c14n",exclusive=True))
    return result


def preserve_cover(document):
    from docx.text.paragraph import Paragraph
    first_task=list(cover_nodes(document))[-1].getnext()
    Paragraph(first_task,document).paragraph_format.page_break_before=True


def format_body(document):
    from docx.oxml.ns import qn
    from docx.shared import Pt
    from docx.text.paragraph import Paragraph

    first=list(cover_nodes(document))[-1].getnext()
    for node in [first,*first.itersiblings()]:
        if node.tag==qn("w:p"):
            paragraphs=[Paragraph(node,document)]
        elif node.tag==qn("w:tbl"):
            paragraphs=[Paragraph(p,document) for p in node.xpath(".//w:p")]
        else:
            continue
        for paragraph in paragraphs:
            text=paragraph.text.strip()
            fmt=paragraph.paragraph_format
            if re.match(r"^Задача\s*№\s*[123]\b",text):
                fmt.page_break_before=True
                fmt.keep_with_next=True
            elif re.match(r"^(?:\d+\.\s+[А-ЯЁ]|Таблица\s+\d)",text) and node.tag==qn("w:p"):
                fmt.keep_with_next=True
            elif not text and not paragraph._p.xpath(".//w:drawing | .//w:pict | .//w:br | .//w:sectPr | .//w:fldChar | .//m:oMath"):
                props=paragraph._p.get_or_add_pPr()
                props.get_or_add_numPr().get_or_add_numId().val=0
                fmt.space_before=fmt.space_after=Pt(0)
                fmt.line_spacing=Pt(1)


def write_receipt(report, images, *, evidence_directory=None):
    directory=report.parent/"Проверка"
    directory.mkdir(exist_ok=True)
    proof=(evidence_directory or directory).resolve()
    evidence={key:Path(path).resolve().relative_to(proof).as_posix()
              for key,path in images.items() if key not in CONSOLE}
    consoles={key:digest(path) for key,(path,_) in console_evidence(proof).items()}
    (directory/RECEIPT).write_text(json.dumps({"docx_sha256":digest(report),"figures":evidence,"console":consoles},
                                              ensure_ascii=False,indent=2),encoding="utf-8")


def verify_receipt(report, expected, *, evidence_directory=None):
    directory=report.parent/"Проверка"
    try:
        receipt=json.loads((directory/RECEIPT).read_text(encoding="utf-8"))
        if receipt["docx_sha256"]!=digest(report) or set(receipt["figures"])!=set(expected)-CONSOLE.keys():
            raise ValueError("Отчёт или перечень обязательных снимков изменился")
        sources=evidence_directory or directory
        current={key:digest(path) for key,(path,_) in console_evidence(sources).items()}
        if set(current)!=CONSOLE.keys() or receipt.get("console")!=current:
            raise ValueError("Вывод консоли отсутствует или изменился")
        validate_figures({key:sources/path for key,path in receipt["figures"].items()},sources)
    except (OSError,KeyError,ValueError) as error:
        raise ValueError(f"ЛР3 · сформируйте отчёт через finish_lab_report с кадрами AnyLogic. {error}") from error
