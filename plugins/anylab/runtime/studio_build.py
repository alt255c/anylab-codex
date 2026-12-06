"""Run an AnyLab Studio recipe and retain the evidence for human review."""
import csv
import base64
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import time
import zipfile

from studio_presets import CAR_PALETTE, LABS, STATION_FUELS, make_models

STATION_CAMERA_PROFILE = "station_following_full_plan"
METRO_CAMERA_PROFILE = "metro_station_layouts_clear_tracks"
BOARDING = {"Посадка · путь 1":"pedSink1.countPeds()", "Посадка · путь 2":"pedSink2.countPeds()"}
DEMO_SPEEDS = (0.5, 1, 2, 3, 4)

METRO = {"Очередь к турникетам 1": "MaxОчередьТурникетВходSide1",
         "Очередь к турникетам 2": "MaxОчередьТурникетВходSide2",
         "Очередь к кассе 1": "MaxОчередьКассаSide1", "Очередь к кассе 2": "MaxОчередьКассаSide2"}
CONVEYOR = {"Интенсивность": "ИнтенсивностьПрибытия", "Основной вход": "source.count()",
            "Хрупкие на входе": "fragileEntered", "Упаковано хрупких": "packedFragile"}
STATION = {"Спрос": "интенсивностьПрибытия", "Правило": "правилоОчереди", "Повтор": "номерПовтора",
           "Въехали": "arrived", "Обслужено": "served", "Объезд": "завершилиОбъезд"}
MEASUREMENTS = {
    "4.1": [("ВарьированиеИнтенсивностиВход", {"Интенсивность": "ИнтенсивностьВход", **METRO, **BOARDING})],
    "4.2": [(name, {"Вход в метро": "ИнтенсивностьВход", "Выход из метро": "ИнтенсивностьВыход",
                    "Вход с улицы": "ИнтенсивностьУлица", "Множитель": "МножительОбслуживания",
                    "Посещения ТЦ": "mallCompleted", "Среднее время в ТЦ": "mallMeanTime", **BOARDING})
            for name in ("ВарьированиеВремявТЦ", "ВлияниеПотокаМетроНаТц")],
    "5.1": [("Capacity", {**CONVEYOR, "Обработано": "sink.count()"})],
    "5.2": [("Capacity", {**CONVEYOR, "Обычные доставлены": "ordinaryDelivered",
                         "Хрупкие доставлены": "fragileDelivered", "Ручные доставлены": "manualDelivered"})],
    "6.1": [("АнализИнтенсивности", STATION)],
    "6.2": [("АнализИнтенсивности", {**STATION, "Оплатили": "paid", "Вернулись": "returnedDrivers"})],
}
DESCRIPTIONS = {
    "4.1": "Измерены максимальные очереди двух вестибюлей при изменении входного потока.",
    "4.2": "Проверены измерения посещений торгового центра при изменении потока и времени обслуживания.",
    "5.1": "Оценена работа среднего участка с основным потоком и отдельной ручной подачей.",
    "5.2": "Оценена работа полной линии с подготовкой поддонов и разгрузкой коробок.",
    "6.1": "На модели АЗС с четырьмя колонками измерен выпуск при разных уровнях спроса.",
    "6.2": "В эксперименте дополнительно измерены оплаты и возвраты водителей к своим машинам.",
}


def variants_for(lab):
    import anylab
    choices=[set(task["available_variants"]) for task in anylab.task_data(int(lab),"")
             if task["available_variants"]]
    return sorted(set.intersection(*choices),key=int) if choices else []


def config_from(raw):
    if not isinstance(raw, dict):
        raise ValueError("Ожидается объект настроек")
    lab = str(raw.get("lab", ""))
    if lab not in LABS:
        raise ValueError("Выберите лабораторную от 1 до 7")
    preset = LABS[lab]
    composition=raw.get("composition","")
    if not isinstance(composition,str) or composition and composition not in preset.get("compositions",{}):
        raise ValueError("Выберите готовую компоновку из списка")
    combination=preset.get("compositions",{}).get(composition,{})
    raw={**combination,**raw}
    config = {"lab": lab}
    from studio_languages import LANGUAGES
    for key in ("model_language","report_language"):
        language=raw.get(key,"ru")
        if not isinstance(language,str) or language not in LANGUAGES:
            raise ValueError("Выберите русский, английский или японский язык")
        if language!="ru":
            config[key]=language
    from studio_codex_options import normalize
    config["codex"]=normalize(raw.get("codex",{}))
    for item, limit in {"student": 80, "group": 30, "teacher": 80, "variant": 8,
                        "station": 70, "sign": 50, "notes": 4000, "idea": 4000}.items():
        value = raw.get(item, "")
        if not isinstance(value, str) or len(value)>limit or any(ord(c)<32 and (item not in {"notes","idea"} or c not in "\r\n\t") for c in value):
            raise ValueError(f"Проверьте поле {item}")
        config[item] = value.strip()
    if not config["student"] or not config["group"]:
        raise ValueError("Укажите студента и группу")
    valid_variants=variants_for(lab)
    if valid_variants and config["variant"] not in valid_variants:
        raise ValueError("Выберите вариант из списка")
    if not valid_variants:
        config["variant"]=""
    template = raw.get("template", next(iter(preset["templates"]),""))
    if not isinstance(template,str) or template not in (preset["templates"] or {""}):
        raise ValueError("Шаблон отсутствует в каталоге")
    addons = raw.get("addons", [])
    if not isinstance(addons, list) or any(not isinstance(a,str) or a not in preset["addons"] for a in addons):
        raise ValueError("Выберите дополнения из каталога")
    config.update(template=template,addons=list(dict.fromkeys(addons)))
    from studio_addons import normalize as normalize_addons
    addon_options=normalize_addons(lab,raw.get("addon_options",{}),config["addons"])
    if lab in {"4","5","6"}:
        config["addon_options"]=addon_options
    config["composition"]=composition
    if lab=="6":
        tanker=raw.get("tanker",True)
        tanks=raw.get("tanks",True)
        if type(tanker) is not bool:
            raise ValueError("Бензовоз можно включить или отключить")
        if type(tanks) is not bool:
            raise ValueError("Резервуары можно включить или отключить")
        config["tanks"]=tanks
        config["tanker"]=tanker and tanks
    from studio_video_editor import normalize_plans
    config["video_plans"]=normalize_plans(raw.get("video_plans",{}),preset["tasks"],config.get("tanker",True))
    for name, choices in preset.get("choices",{}).items():
        value = raw.get(name,next(iter(choices)))
        if not isinstance(value,str) or value not in choices:
            raise ValueError("Недействительный выбор в каталоге")
        config[name]=value
    seed=raw.get("seed",73)
    if type(seed) is not int or not 0<=seed<=2147483647:
        raise ValueError("Зерно должно быть целым числом от 0 до 2147483647")
    config["seed"]=seed
    colors=raw.get("colors",{})
    palettes={"4":{"metro_walls","metro_accent","mall_floor","mall_facade"},
              "5":{"ordinary","fragile","manual","sheet","tape","rollers"},
              "6":{"station_roof","station_walls","station_trim"}}
    if not isinstance(colors,dict) or set(colors)-palettes.get(lab,set()) or any(
        not isinstance(value,str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}",value) for value in colors.values()
    ):
        raise ValueError("Цвета должны быть в формате #RRGGBB")
    config["colors"]=colors
    car_colors=raw.get("car_colors",{})
    if not isinstance(car_colors,dict) or (car_colors and lab!="6") or set(car_colors)-STATION_FUELS.keys() or any(
        not isinstance(value,str) or value not in CAR_PALETTE for value in car_colors.values()
    ):
        raise ValueError("Выберите цвета машин из палитры АЗС")
    if lab=="6":
        config["car_colors"]={fuel:car_colors.get(fuel,default) for fuel,(_,default) in STATION_FUELS.items()}
        if len(set(config["car_colors"].values()))!=len(STATION_FUELS):
            raise ValueError("Для АИ-92, АИ-95 и ДТ выберите разные цвета машин")
    hold=raw.get("hold",0)
    if type(hold) is not int or (hold and not 5<=hold<=12):
        raise ValueError("Остановки камеры — от 5 до 12 секунд")
    config["hold"]=hold
    speed=raw.get("speed",0)
    if type(speed) not in (int,float) or speed not in (0,*DEMO_SPEEDS):
        raise ValueError("Выберите скорость демонстрации из списка")
    config["speed"]=speed
    photo=raw.get("photo","")
    if not isinstance(photo,str) or len(photo)>2_800_000:
        raise ValueError("Фото должно быть PNG или JPEG размером до 2 МБ")
    config["photo"]=photo
    if photo:
        photo_image(photo)
        filename=raw.get("photo_name","")
        if isinstance(filename,str) and filename.isprintable() and len(filename)<=255 and not any(c in filename for c in "/\\"):
            config["photo_name"]=filename
    return config


def photo_image(encoded):
    from PIL import Image
    try:
        raw=base64.b64decode(encoded,validate=True)
        with Image.open(BytesIO(raw)) as image:
            if image.format not in {"PNG","JPEG"} or len(raw)>2_097_152 or image.width*image.height>20_000_000:
                raise ValueError("Неподдерживаемое фото")
            result=image.convert("RGB")
            result.thumbnail((1600,1200))
            return result
    except (OSError,ValueError) as error:
        raise ValueError("Фото должно быть PNG или JPEG размером до 2 МБ") from error


def camera_plan(model_path, part, hold):
    from models import load,child
    from conveyor import by_name
    from scene_tour import route_for
    if not hold:
        return 96 if part.startswith("5") else 64
    if part.startswith("5"):
        count=7 if part=="5.2" else 6
        labels=[]
    else:
        _,model=load(model_path)
        main=by_name(child(model,"ActiveObjectClasses"),"ActiveObjectClass")["Main"]
        _,route,labels=route_for(main)
        count=len(route)
    seconds=12+count*hold+3*(count-1)
    save_json(Path(model_path).parent/"video-plan.json",
              {"hold_seconds":[hold]*count,"two_d_seconds":12,"transition_seconds":3,"stop_labels":labels})
    return seconds


def catalog():
    from lab7 import definitions
    from studio_addons import FIELDS, GROUPS
    from studio_video_editor import editor_catalog
    return {lab:{**preset,"variants":variants_for(lab),
                 **({"video_editor":editor_catalog(preset["tasks"]), "addon_groups":GROUPS[lab],
                     "addon_fields":FIELDS[lab]} if lab in {"4","5","6"} else {}),
                 **({"variant_titles":{key:value["title"] for key,value in definitions().items()}}
                    if lab=="7" else {})} for lab,preset in LABS.items()}


def save_json(path, data):
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    for attempt in range(5):
        try:
            tmp.replace(path)
            return
        except PermissionError:
            if attempt==4:
                raise
            time.sleep(.025*(attempt+1))


def preview_frame_times(tour, phase_log=None):
    first=tour.get("two_d_seconds",tour.get("2d_seconds"))
    starts=tour.get("station_start_seconds")
    holds=tour.get("station_hold_seconds",tour.get("hold_seconds"))
    if starts is None:
        starts=[first+sum(holds[:i])+tour["transition_seconds"]*i for i in range(len(holds))]
    if isinstance(holds,list) and len(holds)==len(starts):
        # AnyLogic can still be rendering the preceding view just after a stop.
        # Take the frame late in the hold, before camera movement resumes.
        times=[start+hold*.8 for start,hold in zip(starts,holds)]
    else:
        boundaries=[]
        if phase_log is not None and phase_log.is_file():
            boundaries=[float(row.split(";",3)[2]) for row in phase_log.read_text(encoding="utf-8").splitlines()]
        times=[]
        for start in starts:
            end=next((boundary for boundary in boundaries if boundary>start+.001),start+2)
            times.append(start+min(1.25,(end-start)*.65))
    overview=tour.get("overview_timestamp",max(1,first/2))
    return ([("План",overview)] if overview is not None else [])+[
        (f"Ракурс {i+1}",t) for i,t in enumerate(times)]


def capture_frames(video, manifest, folder):
    from imageio_ffmpeg import get_ffmpeg_exe
    manifest=Path(manifest)
    tour=json.loads(manifest.read_text(encoding="utf-8"))
    frames = {}
    if tour.get("video_plan") and tour.get("overview_timestamp") is None:
        from projects import copy_atomic
        overview=folder/"План.png"
        copy_atomic(manifest.with_name("ready.png"),overview)
        frames["План"]=str(overview)
    for label, timestamp in preview_frame_times(tour,manifest.with_name("tour-events.csv")):
        output=folder/(label+".png")
        pending=output.with_suffix(".tmp.png")
        pending.unlink(missing_ok=True)
        try:
            subprocess.run([get_ffmpeg_exe(),"-hide_banner","-loglevel","error","-y","-ss",str(timestamp),"-i",str(video),
                            "-frames:v","1",str(pending)],check=True,timeout=45)
            if not pending.is_file():
                raise RuntimeError(f"Не извлечён кадр {label} на {timestamp:.1f} с")
            pending.replace(output)
        finally:
            pending.unlink(missing_ok=True)
        frames[label]=str(output)
    return frames


def create_report(config, measurements, captures, directory, text, shot_labels=None, cargo_palette=None):
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Pt
    from PIL import Image
    from metro_report import title_page, plot
    from pdf_export import export_pdf
    from report_typography import normalize_dashes
    from studio_languages import export_document
    if config["lab"]=="4":
        from tempfile import TemporaryDirectory
        from metro_report import metro_document
        from projects import copy_atomic
        with TemporaryDirectory(dir=directory) as staging:
            photo=Path(staging)/"Фото пользователя.jpg" if config["photo"] else None
            if photo:
                photo_image(config["photo"]).save(photo,quality=88)
            document=metro_document(config,measurements,captures,text,shot_labels or {},photo)
            docx=Path(staging)/"Отчёт.docx"
            pdf=docx.with_suffix(".pdf")
            normalize_dashes(document)
            export_document(document,config,docx,directory/"Рабочие файлы"/"Перевод отчёта",export_pdf,validate_title)
            copy_atomic(docx,directory/docx.name)
            copy_atomic(pdf,directory/pdf.name)
        return
    document=title_page(config)
    figure_number=0
    table_number=0
    def picture(path, label):
        nonlocal figure_number
        figure_number+=1
        with Image.open(path) as im:
            w,h=im.size
        if isinstance(path,BytesIO):
            path.seek(0)
        p=document.add_paragraph()
        p.alignment=WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.keep_with_next=True
        p.add_run().add_picture(path if isinstance(path,BytesIO) else str(path),width=Cm(min(15,8*w/h)))
        document.add_paragraph(f"Рисунок {figure_number} – {label}",style="Caption")
    headings={"5.1":"Задание 5.1. Средняя часть и сборка",
              "5.2":"Задание 5.2. Полная конвейерная система",
              "6.1":"Задание 1. АЗС и дорожная сеть",
              "6.2":"Задание 2. Оплата и анализ потока на АЗС"}
    goals={"5.1":"Смоделировать средний участок конвейера, сборку и упаковку коробок.",
           "5.2":"Смоделировать полную конвейерную линию и оценить её производительность при разной интенсивности подачи.",
           "6.1":"Построить дорожную сеть АЗС и исследовать обслуживание автомобилей при разной интенсивности потока.",
           "6.2":"Смоделировать оплату и возвращение водителей к автомобилям и оценить влияние потока на обслуживание."}
    for part, sheets in measurements.items():
        is_conveyor=part.startswith("5")
        heading=document.add_heading(headings[part],1)
        heading.paragraph_format.page_break_before=True
        document.add_heading("1. Цель работы",2)
        document.add_paragraph(goals[part])
        document.add_heading("2. Построение модели" if is_conveyor else "2. Дорожная разметка",2)
        picture(captures[part]["План"],f"Двумерный план задания {part}")
        document.add_heading("3. Состав и внешний вид изделия" if part=="5.1" else
                             "3. Загрузка, упаковка и разгрузка" if part=="5.2" else "3. Потоки и обслуживание",2)
        document.add_paragraph(text["parts"][part]["method"])
        views=(shot_labels or {}).get(part) or [
            f"Трёхмерный вид задания {part}, ракурс {i}" for i in range(1,3)]
        for i,label in enumerate(views,1):
            path=captures[part].get(f"Ракурс {i}")
            if path and (part!="5.1" or i==1):
                picture(path,label)
        if part=="5.1":
            if figure_number==1:
                picture(captures[part]["Ракурс 1"],"Трёхмерный вид средней части конвейера")
            picture(directory/"Проверка"/"Состояния коробок.png","Схематическое сравнение состояний агента в 2D")
        if not is_conveyor:
            document.add_heading("4. Представления 2D и 3D",2)
            document.add_paragraph("На плане видны границы дорожных участков и маршруты. На трёхмерных кадрах показаны этапы обслуживания.")
        document.add_heading("4. Результаты запуска" if is_conveyor else "5. Эксперименты и показатели",2)
        if part=="5.2":
            document.add_paragraph(text["parts"][part]["findings"])
            document.add_heading("5. Эксперимент с входной интенсивностью",2)
        for name,path in sheets.items():
            document.add_heading(name,2)
            with Path(path).open(encoding="utf-8-sig",newline="") as stream:
                header,*rows=csv.reader(stream)
            table_number+=1
            caption=document.add_paragraph(f"Таблица {table_number} – Результаты эксперимента",style="Caption")
            caption.paragraph_format.keep_with_next=True
            table=document.add_table(rows=1,cols=len(header),style="Table Grid")
            for cell,value in zip(table.rows[0].cells,header):
                cell.text=value
            for row in rows:
                for cell,value in zip(table.add_row().cells,row):
                    cell.text=f"{float(value):.4g}" if value else "–"
            document.add_paragraph(f"Завершённые прогоны – {len(rows)}.")
            x,y=("Интенсивность","Обработано") if is_conveyor else ("Спрос","Обслужено")
            if rows and x in header and y in header:
                keys=[x,y]
                group="Правило" if "Правило" in header and len({row[header.index("Правило")] for row in rows})>1 else None
                if group:
                    keys.append(group)
                points=[{key:float(row[header.index(key)]) for key in keys} for row in rows]
                caption="Объём обработки при разной интенсивности подачи" if is_conveyor else "Число обслуженных машин при разной интенсивности потока"
                picture(plot(points,x,(y,),group,x_unit="кор./мин" if is_conveyor else "авт./ч",
                             y_label="Коробок за прогон" if is_conveyor else "Автомобилей за прогон",
                             language=config.get("report_language","ru")),caption)
        if part=="5.2":
            from docx.oxml import OxmlElement
            from docx.oxml.ns import qn
            document.add_heading("Состав и внешний вид изделия",2)
            document.add_paragraph("Обычные заказы идут по основной ветви. Хрупкие помечены знаком бокала. Ручные поступают с отдельного входа и отмечены буквой «Р».")
            table_number+=1
            caption=document.add_paragraph(f"Таблица {table_number} – Виды коробок и их маршруты",style="Caption")
            caption.paragraph_format.keep_with_next=True
            cargo=document.add_table(rows=0,cols=5,style="Table Grid")
            for i,row in enumerate((("Категория","Цвет корпуса","Подача","Упаковка","Склад в 5.2"),
                        ("Обычная","","Основной поток","Основная ветвь","Обычные коробки"),
                        ("Хрупкая","","Основной поток","Боковая ветвь для хрупких","Хрупкие коробки"),
                        ("Ручная","","Отдельный ввод по кнопке","Ручной ввод и присоединение к линии","Ручные коробки"))):
                cells=cargo.add_row().cells
                for cell,value in zip(cells,row):
                    cell.text=value
                if i and cargo_palette:
                    shade=OxmlElement("w:shd")
                    shade.set(qn("w:fill"),cargo_palette[i-1].lstrip("#"))
                    cells[1]._tc.get_or_add_tcPr().append(shade)
        document.add_heading("5. Вывод" if part=="5.1" else "6. Вывод",2)
        if part=="5.2":
            document.add_paragraph("Производительность полной линии оценена по завершённым прогонам при выбранных значениях интенсивности.")
        else:
            document.add_paragraph(text["parts"][part]["findings"])
    if config["photo"]:
        photo=directory/"Проверка"/"Фото пользователя.jpg"
        photo_image(config["photo"]).save(photo,quality=88)
        picture(photo,"Дополнительное фото пользователя")
    document.add_heading("Вывод",1)
    document.add_paragraph(text["conclusion"])
    if config["notes"]:
        document.add_heading("Примечания",2)
        document.add_paragraph(config["notes"])
    from tempfile import TemporaryDirectory
    from projects import copy_atomic
    with TemporaryDirectory(dir=directory) as staging:
        docx=Path(staging)/"Отчёт.docx"
        pdf=docx.with_suffix(".pdf")
        normalize_dashes(document)
        export_document(document,config,docx,directory/"Рабочие файлы"/"Перевод отчёта",export_pdf,validate_title)
        copy_atomic(docx,directory/docx.name)
        copy_atomic(pdf,directory/pdf.name)


def validate_archive(package, tasks, lab):
    """Check the delivery contract before publishing a completed ZIP."""
    entries = [item for item in package.infolist() if not item.is_dir()]
    paths = {PurePosixPath(item.filename): item for item in entries}
    if len(paths) != len(entries):
        raise ValueError("В ZIP есть повторяющиеся пути")
    for report in ("Отчёт.docx", "Отчёт.pdf"):
        item = paths.get(PurePosixPath(report))
        if not item or item.file_size == 0:
            raise ValueError(f"В ZIP отсутствует {report}")
    expected_models = set()
    expected_videos = set()
    for task in tasks:
        prefix = PurePosixPath(task)
        models = {path for path in paths if path.parent == prefix and path.suffix.lower() == ".alp"}
        if len(models) != 1:
            raise ValueError(f"{task} · в архиве нужен один ALP")
        expected_models.update(models)
        if 4 <= lab <= 6:
            expected_videos.add(prefix / "Демонстрация.mp4")
            if not any(path.is_relative_to(prefix / "3d") and paths[path].file_size for path in paths):
                raise ValueError(f"{task} · в архиве отсутствуют 3D-ресурсы")
    for suffix, wanted in ((".alp", expected_models), (".mp4", expected_videos)):
        actual = {path for path in paths if path.suffix.lower() == suffix}
        if actual != wanted or any(paths[path].file_size == 0 for path in actual):
            raise ValueError(f"Проверьте количество и расположение файлов {suffix} в ZIP")
    if lab==7:
        from lab7_histogram import DATA, FIGURE, ORIGINAL
        evidence=PurePosixPath("Проверка")
        for name in (DATA,FIGURE,ORIGINAL,"Эксперименты AnyLogic.csv","Протокол потока AnyLogic.csv",
                     "Условие варианта.txt","Листинг модели AnyLogic.txt","Блок-схема AnyLogic.png"):
            item=paths.get(evidence/name)
            if not item or item.file_size==0:
                raise ValueError(f"В ZIP ЛР7 отсутствует «{name}»")
    if package.testzip() is not None:
        raise RuntimeError("ZIP не прошёл проверку целостности")


class Lab3ReportError(ValueError):
    def __init__(self, message, *, refresh_payload=False):
        super().__init__(message)
        self.refresh_payload=refresh_payload


def validate_title(config, docx, pdf=None):
    from docx import Document
    from pypdf import PdfReader
    def compact(value):
        return re.sub(r"\s+", "", value).replace("−","-").replace("–","-").replace("‑","-")

    document=Document(docx)
    nodes=[]
    for node in document.element.body:
        text="".join(node.xpath(".//w:t/text()")).strip()
        nodes.append(text)
        if text.startswith("Москва"):
            break
    values=["МИФИ","Кафедра №12",f"О выполнении лабораторной работы №{config['lab']}",
            "Студент:","Группа:","Преподаватель:",config["student"],config["group"],"Москва"]
    if config.get("teacher"):
        values.append(config["teacher"])
    checks=[("DOCX"," ".join(nodes))]
    if pdf:
        pages=PdfReader(pdf).pages
        checks.append(("PDF",pages[0].extract_text() if pages else ""))
    for format_name,text in checks:
        if not all(compact(value) in compact(text) for value in values) or re.search(r"(?m)^\s*(?:Задача|Задание)\s*(?:№\s*)?\d",text):
            raise ValueError(f"ЛР{config['lab']} · проверьте номер работы, реквизиты и отдельную первую страницу ({format_name}).")


def early_report_structure(document):
    """Keep ordered template landmarks independent of paragraph spacing."""
    from docx.oxml.ns import qn

    landmarks=[]
    for node in document.element.body:
        if node.tag==qn("w:tbl"):
            rows=tuple(tuple((cell.grid_span,cell.vMerge) for cell in row.tc_lst) for row in node.tr_lst)
            landmarks.append(("table",rows))
        elif node.tag==qn("w:sectPr") or node.xpath("./w:pPr/w:sectPr"):
            landmarks.append(("section",))
        drawings=node.xpath(".//w:drawing | .//w:pict")
        if drawings:
            landmarks.append(("images",len(drawings)))
        if node.tag==qn("w:p"):
            text="".join(node.xpath(".//w:t/text()")).strip()
            task=re.fullmatch(r"Задача\s*№?\s*(\d+)",text)
            caption=re.match(r"(Таблица|Рисунок|Рис\.)\s*(\d+)\s*[-–—]",text)
            if task:
                landmarks.append(("task",task[1]))
            elif caption:
                kind="table caption" if caption[1]=="Таблица" else "figure caption"
                landmarks.append((kind,caption[2]))
    return landmarks


def validate_early_report(config, target, *, check_pdf=True, evidence_directory=None):
    from docx import Document
    from pypdf import PdfReader
    from metro_report import REPORT_TEMPLATES
    document=Document(target/"Отчёт.docx")
    reference=Document(REPORT_TEMPLATES/f"lab-{config['lab']}.docx")
    body=document.element.body
    from docx.oxml.ns import qn
    # Lab 3 formatting inserts explanatory paragraphs and restores subsection titles.
    # Its complete formatted body is bound to the receipt written by finish_lab_report.
    if config["lab"]=="3":
        structure=lambda doc: [node.tag for node in doc.element.body if node.tag!=qn("w:p")]
    else:
        structure=early_report_structure
        from lab3_report import cover_layout
        if cover_layout(document)!=cover_layout(reference):
            raise ValueError(f"ЛР{config['lab']} · DOCX должен сохранять титульный лист встроенного образца")
    if structure(document)!=structure(reference):
        raise ValueError(f"ЛР{config['lab']} · DOCX должен сохранять структуру встроенного образца")
    text=" ".join(body.xpath(".//w:t/text()"))
    if "{{" in text or "}}" in text:
        raise ValueError("В отчёте остались незаполненные поля образца")
    if config["lab"]=="1":
        from lab1_report import verify_document_figures
        verify_document_figures(document,evidence_directory or target/"Проверка")
    if config["lab"]=="2":
        from lab2_report import verify_document
        verify_document(document,evidence_directory or target/"Проверка",config["variant"])
    if config["lab"]=="3":
        from capture_figures import digest
        from lab3_layout import validate_layout
        from lab3_report import RECEIPT, cover_layout, verify_receipt
        validate_layout(document)
        if cover_layout(document)!=cover_layout(reference):
            raise ValueError("ЛР3 · восстановите титульный лист из шаблона без изменений отступов, логотипов и размеров")
        fields=json.loads((REPORT_TEMPLATES/"lab-3.fields.json").read_text(encoding="utf-8"))
        try:
            verify_receipt(target/"Отчёт.docx",fields["images"],evidence_directory=evidence_directory)
        except ValueError as error:
            raise Lab3ReportError(str(error),refresh_payload=True) from error
        if check_pdf:
            receipt=json.loads((target/"Проверка"/RECEIPT).read_text(encoding="utf-8"))
            pdf_file=target/"Отчёт.pdf"
            if not pdf_file.is_file() or receipt.get("pdf_sha256")!=digest(pdf_file):
                raise Lab3ReportError("ЛР3 · PDF не соответствует проверенному экспорту DOCX. Повторите этап отчёта.")
    validate_title(config,target/"Отчёт.docx",target/"Отчёт.pdf" if check_pdf else None)
    if check_pdf and config["lab"]=="3":
        pages=PdfReader(target/"Отчёт.pdf").pages
        if len(pages)<2 or not re.search(r"Задача\s*№\s*1",pages[1].extract_text()):
            raise ValueError("ЛР3 · задача №1 должна начинаться на второй странице.")


def normalize_early_report(target, workspace):
    """Keep both artifacts in sync if Codex delivered a DOCX with long dashes."""
    from tempfile import TemporaryDirectory
    from docx import Document
    from pdf_export import export_pdf
    from projects import copy_atomic
    from report_typography import normalize_dashes

    docx=target/"Отчёт.docx"
    document=Document(docx)
    if not normalize_dashes(document):
        return
    with TemporaryDirectory(dir=workspace) as staging:
        staged=Path(staging)/docx.name
        pdf=staged.with_suffix(".pdf")
        document.save(staged)
        export_pdf(staged,pdf)
        copy_atomic(staged,docx)
        copy_atomic(pdf,docx.with_suffix(".pdf"))


class StageDone(Exception):
    pass


def assemble_lab3_report(config,work,target,data):
    from tempfile import TemporaryDirectory
    from anylab import finish_lab_report
    from capture_figures import digest
    from pdf_export import export_pdf
    from projects import copy_atomic
    content_path=work/"Содержимое отчёта.json"
    try:
        content=json.loads(content_path.read_text(encoding="utf-8-sig"))
    except (OSError,ValueError) as error:
        raise Lab3ReportError("ЛР3 · проверьте «Содержимое отчёта.json» с полями paragraphs и images",
                              refresh_payload=True) from error
    if not isinstance(content,dict) or set(content)!={"paragraphs","images"} or not all(
            isinstance(value,dict) for value in content.values()):
        raise Lab3ReportError("ЛР3 · проверьте поля paragraphs и images в JSON отчёта",refresh_payload=True)
    for key,value in content["images"].items():
        if not isinstance(value,str) or not (work/value).resolve().is_relative_to((target/"Проверка").resolve()):
            raise Lab3ReportError(f"ЛР3 · сохраните иллюстрацию {key} в «Комплект/Проверка»",
                                  refresh_payload=True)
    content["images"]={key:str((work/value).resolve()) for key,value in content["images"].items()}
    reference=work/"Материалы задания"
    with TemporaryDirectory(dir=data) as staging:
        staged=Path(staging)
        docx=staged/"Отчёт.docx"
        try:
            finish_lab_report(reference,docx,content["paragraphs"],content["images"],
                              evidence_directory=target/"Проверка")
        except ValueError as error:
            raise Lab3ReportError(str(error),refresh_payload=True) from error
        pdf=staged/"Отчёт.pdf"
        try:
            export_pdf(docx,pdf,engine="native")
        except RuntimeError as error:
            raise Lab3ReportError(str(error)) from error
        from lab3_report import RECEIPT
        receipt_path=staged/"Проверка"/RECEIPT
        receipt=json.loads(receipt_path.read_text(encoding="utf-8"))
        receipt["pdf_sha256"]=digest(pdf)
        save_json(receipt_path,receipt)
        validate_early_report(config,staged,check_pdf=True,evidence_directory=target/"Проверка")
        copy_atomic(docx,target/docx.name)
        copy_atomic(pdf,target/pdf.name)
        copy_atomic(receipt_path,target/"Проверка"/RECEIPT)


def publish_archive(content, archive, lab, report_directory=None):
    content=content.resolve()
    if lab in {"1","2","3"}:
        from early_delivery import validate_models
        validate_models(content,lab)
    tmp=archive.with_suffix(".tmp")
    paths=[content/"Отчёт.docx",content/"Отчёт.pdf"]
    tasks=LABS[lab]["tasks"]
    for section in ["Проверка",*tasks]:
        paths.extend(path for path in (content/section).rglob("*") if path.is_file())
    try:
        with zipfile.ZipFile(tmp,"w",zipfile.ZIP_DEFLATED) as package:
            for path in paths:
                if not path.resolve().is_relative_to(content):
                    raise ValueError(f"Файл вне каталога комплекта: {path.name}")
                source=report_directory/path.name if report_directory and path in paths[:2] else path
                package.write(source,path.relative_to(content).as_posix(),
                              compress_type=zipfile.ZIP_STORED if path.suffix==".mp4" else None)
        with zipfile.ZipFile(tmp) as package:
            validate_archive(package,tasks,int(lab))
        tmp.replace(archive)
    finally:
        tmp.unlink(missing_ok=True)


def build_steps(config, mode):
    lab=config["lab"]
    if lab=="7":
        return [("models","Подготовка модели варианта")]+([] if mode=="prepare" else [
            ("7.1 · прогоны","7.1 · Эксперименты и гистограмма AnyLogic"),("report","Отчёт DOCX и PDF"),
            ("archive","Проверка и упаковка ZIP")])
    if int(lab)<=3:
        return [("assignment", "Условия и параметры варианта"),
                *((part, f"{part} · Модель и эксперименты") for part in LABS[lab]["tasks"]),
                ("report", "Отчёт DOCX и PDF"), ("archive", "Проверка и упаковка ZIP")]
    steps=[("models","Подготовка моделей")]
    if config.get("idea"):
        steps.append(("Модели после Codex","Доработка моделей"))
    if mode=="prepare":
        return steps
    for part in LABS[lab]["tasks"]:
        if mode=="cashier_preview" and part!="6.2":
            continue
        if mode=="full":
            steps.extend((f"{part} — {name}",f"{part} · {label}") for (name,_),label in zip(
                MEASUREMENTS[part],
                {"4.1":["Интенсивность входа"],"4.2":["Время в ТЦ","Влияние потока метро"],
                 "5.1":["Пропускная способность"],"5.2":["Пропускная способность"],
                 "6.1":["Интенсивность потока"],"6.2":["Интенсивность потока"]}[part]))
        steps.extend([(part+" · видео",part+" · Запись видео"),(part+" · кадры",part+" · Кадры и ресурсы")])
    if mode=="full":
        steps.extend([("report","Отчёт DOCX и PDF"),("archive","Проверка и упаковка ZIP")])
    return steps


def build(raw, destination, note=lambda message: None, *, prepare_only=False, preview_only=False,
          preview_part=None, progress=lambda *args: None, retry=None, stage=None):
    import anylab
    import shutil
    from projects import copy_atomic, copy_resources
    config=config_from(raw)
    root=Path(destination).resolve()
    root.mkdir(parents=True,exist_ok=True)
    plan=root/"Настройки.json"
    if plan.is_file():
        previous=json.loads(plan.read_text(encoding="utf-8"))
        previous.setdefault("speed",0)
        previous.setdefault("idea","")
        previous.setdefault("codex",{})
        if config["lab"]=="6":
            previous.setdefault("tanks",True)
        if "addon_options" in config:
            previous.setdefault("addon_options",{})
        if config["lab"]=="4":
            previous.setdefault("metro_station","generic")
            previous.setdefault("mall","atrium")
        if previous!=config:
            raise ValueError("Выберите новый каталог для другой конфигурации")
    elif any(path!=plan.with_suffix(".tmp") for path in root.iterdir()):
        raise ValueError("Укажите новый или пустой каталог")
    else:
        save_json(plan,config)
    data=root/"Рабочие файлы"
    data.mkdir(exist_ok=True)
    completed_path=data/"Готовые этапы.json"
    checkpoints=json.loads(completed_path.read_text(encoding="utf-8")) if completed_path.is_file() else {}

    def once(name, fn, step=None):
        if stage and step and stage!=step and name not in checkpoints:
            raise ValueError(f"Для повтора сначала завершите этап «{step}»")
        if stage and stage==step:
            progress(step,"active")
            result=fn()
            checkpoints[name]=result
            save_json(completed_path,checkpoints)
            progress(step,"done")
            if step not in {f"{part} · видео" for part in LABS[config["lab"]]["tasks"]}:
                raise StageDone
            return result
        if step:
            progress(step,"active" if name not in checkpoints else "done")
        if name not in checkpoints:
            checkpoints[name]=fn()
            save_json(completed_path,checkpoints)
            if step:
                progress(step,"done")
        return checkpoints[name]

    if config["lab"]=="7":
        from lab7 import make_model, report, run_cases
        from lab7_editor import editor_figure
        from lab7_study import REVISION, plan as study_plan
        from studio_languages import localize_models
        if preview_only:
            raise ValueError("Для ЛР7 выберите подготовку модели или полный комплект")
        variant=int(config["variant"])
        model=root/"7.1"/f"ЛР7 вариант {variant:02}.alp"
        evidence=root/"Проверка"
        evidence.mkdir(exist_ok=True)
        if stage in {"models","7.1 · прогоны","report"}:
            order=("models","7.1 · прогоны","report","archive")
            for key in order[order.index(stage)+1:]:
                checkpoints.pop(key,None)

        def prepare_lab7():
            note(f"Подготовка модели · вариант {variant}")
            make_model(variant,model,config["seed"],config)
            localize_models({"7.1":model},config,data/"Перевод модели",note)
            checkpoints["Версия исследования ЛР7"]=REVISION
            return {"7.1":str(model)}

        if "Модели" in checkpoints and checkpoints.get("Версия исследования ЛР7")!=REVISION:
            if stage in {"report","archive"}:
                raise ValueError("Для отчёта по слайдам 22–23 повторите этап «7.1 · Эксперименты и гистограмма AnyLogic»")
            for key in ("Модели","7.1 · прогоны","report","archive"):
                checkpoints.pop(key,None)
            if stage=="7.1 · прогоны":
                checkpoints["Модели"]=prepare_lab7()
                save_json(completed_path,checkpoints)
        models=once("Модели",prepare_lab7,"models")
        if prepare_only:
            return {"state":"prepared","models":models}

        def measure_lab7():
            count=len(study_plan(variant,config["seed"]))
            note(f"ЛР7 · {count} прогонов и гистограмма в настольном AnyLogic")
            return run_cases(model,variant,config["seed"],evidence,data,note)

        def report_lab7():
            note("Снимок схемы Main в редакторе AnyLogic")
            figure=editor_figure(model,evidence,data)
            note("Оформление отчёта ЛР7")
            report(config,measurements,figure,root,data)
            return True

        def archive_lab7():
            note("Проверка комплекта ЛР7")
            publish_archive(root,root/"Комплект.zip","7")
            return str(root/"Комплект.zip")

        measurements=once("7.1 · прогоны",measure_lab7,"7.1 · прогоны") if stage not in {"archive"} else None
        if stage!="archive":
            once("report",report_lab7,"report")
        if stage=="archive":
            progress(stage,"active")
            archive=archive_lab7()
            progress(stage,"done")
        else:
            archive=once("archive",archive_lab7,"archive")
        return {"state":"complete","archive":archive,"models":models,"photos":{}}

    if int(config["lab"])<=3:
        if prepare_only or preview_only:
            raise ValueError("ЛР1–3 собираются целиком через Codex")
        from studio_codex import do_early_lab
        from studio_languages import early_report_translation
        work=data/"Задание Codex"
        target=work/"Комплект"
        steps=build_steps(config,"full")

        if stage=="assignment":
            from tempfile import TemporaryDirectory
            progress(stage,"active")
            with TemporaryDirectory(dir=data) as temp:
                anylab.prepare_lab(int(config["lab"]),Path(temp)/"Материалы",variant=config["variant"] or None,
                                   student=config["student"],group=config["group"],teacher=config["teacher"])
            progress(stage,"done")
            raise StageDone
        if stage=="archive":
            progress(stage,"active")
            validate_early_report(config,target)
            translated=early_report_translation(target,config,work/"Перевод отчёта")
            publish_archive(target,root/"Комплект.zip",config["lab"],translated)
            progress(stage,"done")
            return {"state":"complete","archive":str(root/"Комплект.zip")}
        if stage:
            progress(stage,"active")
            reuse_report=(stage=="report" and config["lab"]=="3" and retry
                          and retry.get("reuse_report_payload") and (work/"Содержимое отчёта.json").is_file())
            reuse_documents=False
            if stage=="report" and config["lab"] in {"1","2"} and retry and retry.get("reuse_report_documents"):
                try:
                    validate_early_report(config,target)
                except (ValueError,OSError) as error:
                    retry={**retry,"report_issue":str(error)}
                else:
                    note("Используем проверенные DOCX и PDF")
                    reuse_documents=True
            if not reuse_report and not reuse_documents:
                do_early_lab(config,work,steps[:-1],note,retry,stage=stage)
            if stage=="report":
                if config["lab"]=="3":
                    note("Экспорт DOCX в PDF с сохранением вёрстки")
                    try:
                        assemble_lab3_report(config,work,target,data)
                    except Lab3ReportError as error:
                        if not reuse_report or not error.refresh_payload:
                            raise
                        retry.pop("reuse_report_payload")
                        retry.update(report_issue=str(error),refresh=True)
                        do_early_lab(config,work,steps[:-1],note,retry,stage=stage)
                        note("Проверка исправлений и экспорт отчёта")
                        assemble_lab3_report(config,work,target,data)
                elif not reuse_documents:
                    normalize_early_report(target,data)
                    validate_early_report(config,target)
                early_report_translation(target,config,work/"Перевод отчёта")
            progress(stage,"done")
            raise StageDone

        def early():
            target,models=do_early_lab(config,work,steps[:-1],note,retry)
            for key,_ in steps[:-2]:
                progress(key,"done")
            progress("report","active")
            if config["lab"]=="3":
                note("Экспорт DOCX в PDF с сохранением вёрстки")
                assemble_lab3_report(config,work,target,data)
            else:
                normalize_early_report(target,data)
            validate_early_report(config,target)
            translated=early_report_translation(target,config,work/"Перевод отчёта")
            progress("report","done")
            progress("archive","active")
            note("Проверка и упаковка ZIP")
            publish_archive(target,root/"Комплект.zip",config["lab"],translated)
            progress("archive","done")
            return models

        models=once("Комплект Codex",early)
        return {"state":"complete","archive":str(root/"Комплект.zip"),"models":models,"photos":{}}

    if stage=="archive":
        progress(stage,"active")
        archive=root/"Комплект.zip"
        publish_archive(root,archive,config["lab"])
        progress(stage,"done")
        return {"state":"complete","archive":str(archive)}

    def prepare():
        import tempfile
        from studio_languages import localize_models
        attempt=Path(tempfile.mkdtemp(prefix="модели-",dir=data))
        models=make_models(config,attempt,note)
        return models if config["idea"] else localize_models(models,config,data/"Перевод моделей",note)

    model_key="Модели ЛР4 · отделка платформ" if config["lab"]=="4" else "Модели"
    old_metro_keys={"Модели","Модели ЛР4 с посадкой","Модели ЛР4 · планировки станций","Модели ЛР4 · стены вестибюлей"}
    if model_key not in checkpoints and config["lab"]=="4" and old_metro_keys.intersection(checkpoints):
        checkpoints={key:value for key,value in checkpoints.items()
                     if key!="Модели после Codex" and key!="Текст отчёта Codex" and not key.startswith(("4.1 ·","4.2 ·","4.1 —","4.2 —"))}
    models=once(model_key,prepare,"models")
    if config["idea"]:
        from studio_codex import customize_models
        def customize():
            folder=data/"Доработка Codex"
            if stage=="Модели после Codex":
                import tempfile
                folder=Path(tempfile.mkdtemp(prefix="доработка-",dir=data))
            from studio_languages import localize_models
            return localize_models(customize_models(config,models,folder,note),config,data/"Перевод моделей",note)
        models=once("Модели после Codex",customize,"Модели после Codex")
    if prepare_only:
        return {"state":"prepared","models":models}
    evidence=root/"Проверка"
    evidence.mkdir(exist_ok=True)
    measurements, captures, shot_labels = {}, {}, {}
    for part,path in models.items():
        if stage and stage[:3] in LABS[config["lab"]]["tasks"] and not stage.startswith(part):
            continue
        if preview_only and preview_part and part!=preview_part:
            continue
        if part.startswith("6") and not stage:
            from models import load,child
            from conveyor import by_name
            from station_layout import fix_station_layout
            project=Path(path)
            doc,model=load(project)
            before=doc.toxml(encoding="utf-8")
            main=by_name(child(model,"ActiveObjectClasses"),"ActiveObjectClass")["Main"]
            fix_station_layout(doc,model,main)
            updated=doc.toxml(encoding="utf-8")
            if updated!=before:
                project.write_bytes(updated)
                for name,_ in MEASUREMENTS[part]:
                    checkpoints.pop(f"{part} — {name}",None)
                save_json(completed_path,checkpoints)

        if not stage and part.startswith("4") and not any(f"{part} — {name}" in checkpoints for name,_ in MEASUREMENTS[part]):
            from models import load
            from studio_presets import configure_metro_grid
            doc,model=load(path)
            configure_metro_grid(model,part)
            project=Path(path)
            updated=doc.toxml(encoding="utf-8")
            if updated!=project.read_bytes():
                pending=project.with_suffix(".tmp")
                pending.write_bytes(updated)
                pending.replace(project)

        def measure():
            import tempfile
            result={}
            for experiment,metrics in MEASUREMENTS[part]:
                entry=f"{part} — {experiment}"
                if stage and stage.startswith(part+" — ") and stage!=entry:
                    continue
                def run():
                    note(f"{part} · эксперимент {experiment}")
                    if part=="4.2":
                        from studio_grid import resume_grid
                        run_data=Path(tempfile.mkdtemp(prefix="сетка-",dir=data)) if stage==entry else data
                        return resume_grid(path,experiment,metrics,run_data,evidence/(entry+".csv"),anylab.run_model,
                                           lambda count,total,csv_path:progress(entry,"active",count,total,csv_path))
                    directory=Path(tempfile.mkdtemp(prefix="эксперимент-",dir=data))
                    run_folder=directory/"run"
                    timeout={"4.1":540,"4.2":900}.get(part,240)
                    try:
                        result=anylab.run_model(path,run_folder,experiment,timeout=timeout,close=True,metrics=metrics)
                    except RuntimeError as error:
                        details=run_folder/"result.json"
                        if not details.is_file():
                            raise
                        state=json.loads(details.read_text(encoding="utf-8"))
                        metrics_path=run_folder/"metrics.csv"
                        count=0
                        if metrics_path.is_file():
                            with metrics_path.open(encoding="utf-8-sig",newline="") as stream:
                                count=sum(1 for _ in csv.DictReader(stream))
                        reason="Истекло время ожидания" if state["state"]=="timeout" else state.get("error",state["state"])
                        raise RuntimeError(f"{part} · {experiment}. {reason}. Завершено прогонов: {count}.") from error
                    if not result["finished"]:
                        raise RuntimeError(f"{part} · эксперимент не завершён: {directory}")
                    table=Path(result["metrics_csv"])
                    with table.open(encoding="utf-8-sig",newline="") as stream:
                        rows=list(csv.DictReader(stream))
                    if not rows:
                        raise RuntimeError(f"{part} · эксперимент без измерений: {directory}")
                    if part.startswith("5") and not any(float(row["Упаковано хрупких"])>0 for row in rows):
                        raise RuntimeError(f"{part} · упаковка хрупких не подтверждена: {directory}")
                    copy=evidence/(entry+".csv")
                    shutil.copyfile(table,copy)
                    return str(copy)
                result[experiment]=once(entry,run,entry)
            return result

        def record():
            import tempfile
            note(f"{part} · запись и кадры")
            def video():
                directory=Path(tempfile.mkdtemp(prefix="запись-",dir=data))
                conveyor=part.startswith("5")
                seconds=camera_plan(path,part,config["hold"])
                plan=config.get("video_plans",{}).get(part)
                options={"plan":plan,"tanker":config.get("tanker",True)} if plan or part.startswith("6") else {}
                return anylab.video(path,directory/"run",seconds=seconds,**options,
                                    warmup=15 if conveyor else 8,speed=config["speed"] or None,tour=True,profile="hd")
            schema=" · "+profile if profile else ""
            return video() if stage==part+" · видео" else once(part+" · MP4"+schema,video)

        if not preview_only and stage not in {part+" · видео",part+" · кадры"}:
            measurements[part]=measure()
        profile={"4":METRO_CAMERA_PROFILE,"5":"conveyor_full_plan","6":STATION_CAMERA_PROFILE}[part[0]]
        capture=once(part+" · запись"+(" · "+profile if profile else ""),record,part+" · видео")
        if stage==part+" · видео":
            folder=root/part
            folder.mkdir(exist_ok=True)
            copy_atomic(capture["video"],folder/"Демонстрация.mp4")
            raise StageDone
        progress(part+" · кадры","active")
        frames=evidence/part
        frames.mkdir(exist_ok=True)
        frame_key=part+" · кадры на остановках · "+profile
        if stage==part+" · кадры":
            checkpoints[frame_key]=capture_frames(capture["video"],capture["tour"],frames)
            save_json(completed_path,checkpoints)
        elif stage and frame_key not in checkpoints:
            raise ValueError(f"Для отчёта сначала завершите этап «{part} · Кадры и ресурсы»")
        captures[part]=once(frame_key,lambda:capture_frames(capture["video"],capture["tour"],frames))
        tour=json.loads(Path(capture["tour"]).read_text(encoding="utf-8"))
        shot_labels[part]=tour.get("labels",[])
        folder=root/part
        folder.mkdir(exist_ok=True)
        shipped=folder/Path(path).name
        if stage!="report" and (not shipped.exists() or part.startswith(("4","6"))):
            copy_resources(Path(path),folder,False)
            if part in ("4.1", "4.2"):
                from bridge.metro_charts import compact_metro_charts
                from models import load
                doc, model = load(path)
                compact_metro_charts(model)
                temp_model = shipped.with_suffix(".tmp")
                temp_model.write_bytes(doc.toxml(encoding="utf-8"))
                temp_model.replace(shipped)
            else:
                copy_atomic(path,shipped)
        if stage!="report" and (not (folder/"Демонстрация.mp4").exists() or profile):
            copy_atomic(capture["video"],folder/"Демонстрация.mp4")
        if stage!="report":
            shutil.copyfile(capture["tour"],evidence/(part+" — камера.json"))
        progress(part+" · кадры","done")
        if stage==part+" · кадры":
            raise StageDone
    if preview_only:
        return {"state":"preview","models":models,"photos":captures,"shot_labels":shot_labels,
                "camera_profile":profile or "tour"}
    cargo_palette=cargo_chart(models["5.2"],evidence/"Состояния коробок.png",
                             config.get("report_language","ru")) if config["lab"]=="5" else None
    note("Отчёт и проверка ZIP")
    progress("report","active")
    report_files=(root/"Отчёт.docx",root/"Отчёт.pdf")
    report_version="Отчёт по образцу"
    if stage=="report" or not all(path.is_file() for path in report_files) or report_version not in checkpoints:
        from studio_codex import compose_report
        generate=lambda:compose_report(config,measurements,DESCRIPTIONS,data/"Отчёт Codex",note)
        text=generate() if stage=="report" else once("Текст отчёта Codex",generate)
        checkpoints["Текст отчёта Codex"]=text
        create_report(config,measurements,captures,root,text,shot_labels,cargo_palette)
        checkpoints[report_version]=True
        save_json(completed_path,checkpoints)
    progress("report","done")
    if stage=="report":
        raise StageDone
    progress("archive","active")
    archive=root/"Комплект.zip"
    save_json(evidence/"Параметры сборки.json",{k:v for k,v in config.items() if k!="photo"})
    publish_archive(root,archive,config["lab"])
    progress("archive","done")
    return {"state":"complete","archive":str(archive),"shot_labels":shot_labels,
            "camera_profile":profile or "tour",
            "models":{key:str(root/key/Path(path).name) for key,path in models.items()},"photos":captures}


def cargo_chart(model_path, out, language="ru"):
    """Draw a schematic from the actual cargo palette of the built model."""
    from PIL import Image, ImageDraw, ImageFont
    from models import child, load
    from conveyor import by_name
    from bridge.anylogic import field
    _,model=load(model_path)
    cargo=by_name(child(model,"ActiveObjectClasses"),"ActiveObjectClass")["Carton"]
    presentation=child(cargo,"Presentation/Level/Presentation")
    shapes=by_name(presentation,"Rectangle")

    def tint(name):
        return "#%06x" % (int(field(shapes[name],"FillColor")) & 0xffffff)

    image=Image.new("RGB",(1200,650),"#f2f6f5")
    draw=ImageDraw.Draw(image)
    from studio_languages import image_font
    font=image_font(language,22) if language=="ja" else ImageFont.truetype("arial.ttf",22)
    from models import children
    part_shapes=[n for n in children(presentation)
                 if field(n,"DrawMode")=="SHAPE_DRAW_2D"
                 and field(n,"Name").startswith(("component","coffee_","cat_","bore2D",
                                                  "partRidge","partInset","partDot","partCap","batteryTerminal"))]

    def draw_part(cx,cy,scale):
        for node in part_shapes:
            n=lambda key:float(field(node,key) or 0)
            x,y=n("X"),n("Y")
            color="#%06x" % (int(field(node,"FillColor")) & 0xffffff)
            if node.tagName=="Oval":
                rx,ry=n("RadiusX"),n("RadiusY")
                draw.ellipse((cx+(x-rx)*scale,cy+(y-ry)*scale,cx+(x+rx)*scale,cy+(y+ry)*scale),fill=color)
            else:
                from math import cos, sin, radians
                theta=radians(n("Rotation"))
                w,h=n("Width"),n("Height")
                draw.polygon([(cx+(x+a*cos(theta)-b*sin(theta))*scale,cy+(y+a*sin(theta)+b*cos(theta))*scale)
                              for a,b in ((0,0),(w,0),(w,h),(0,h))],fill=color)

    cards=[("Пустой поддон","pallet"),("Поддон с листом","sheet"),("Деталь","part"),
           ("Обычная открытая","o"),("Обычная упакованная","oc"),("Хрупкая открытая","f"),
           ("Хрупкая упакованная","fc"),("Ручная открытая","m"),("Ручная упакованная","mc")]
    labels={
        "en":("Empty pallet","Pallet with sheet","Part","Standard, open","Standard, packed","Fragile, open",
              "Fragile, packed","Manual, open","Manual, packed"),
        "ja":("空のパレット","シート付きパレット","部品","通常箱（開）","通常箱（梱包済み）","割れ物箱（開）",
              "割れ物箱（梱包済み）","手作業箱（開）","手作業箱（梱包済み）"),
    }
    prefixes={"o":"","f":"fragile_","m":"manual_"}
    for i,(label,state) in enumerate(cards):
        x,y=10+i%3*400,10+i//3*215
        draw.rounded_rectangle((x,y,x+380,y+197),radius=13,fill="white",outline="#b8cdc8",width=2)
        draw.text((x+20,y+15),labels[language][i] if language in labels else label,fill="#193a39",font=font)
        if state in {"pallet","sheet"}:
            for row in (0,20,40):
                draw.rectangle((x+119,y+80+row,x+250,y+94+row),fill=tint("palletSlat0"))
            if state=="sheet":
                draw.rectangle((x+145,y+74,x+230,y+142),fill=tint("sheet"))
        elif state=="part":
            draw_part(x+190,y+112,5)
        else:
            draw.rectangle((x+140,y+71,x+241,y+152),fill=tint(prefixes[state[0]]+"carton2D"))
            if len(state)==2:
                draw.rectangle((x+185,y+71,x+196,y+152),fill=tint("tape2D"))
            else:
                draw.rectangle((x+152,y+83,x+229,y+141),fill=tint("openInterior2D"))
                draw_part(x+189,y+115,2.6)
            mark={"f":"▾","m":"Р"}.get(state[0])
            if mark:
                draw.text((x+156,y+96),mark,fill="#142d38",font=font)
    image.save(out)
    return tuple(tint(prefixes[key]+"carton2D") for key in ("o","f","m"))
