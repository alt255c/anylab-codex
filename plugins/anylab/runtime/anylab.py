"""Local CLI and MCP stdio entry point for the AnyLogic lab assistant."""
from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import shutil
import time

BASE = Path(__file__).resolve().parent
CATALOG = Path(os.environ.get("ANYLAB_DB", Path(os.environ.get("LOCALAPPDATA", Path.home())) / "AnyLabCodex" / "course.sqlite3"))
BRIDGE = BASE / "bridge" / "anylogic.py"


def dumps(value):
    return json.dumps(value, ensure_ascii=False, default=str, allow_nan=False)


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def index_sources(paths=None):
    import materials
    paths = [{"path": str(BASE / "assignments"), "role": "assignment"}] + (paths or [])
    result = materials.build_catalog(paths, CATALOG)
    import course_tasks
    course_tasks.refresh(CATALOG)
    return result


def inspect_model(source, member=None):
    import models
    from projects import materialize
    with materialize(source, member) as (model, _):
        return models.inspect_model(model)


def native(args, *, result_path=None):
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
    proc = subprocess.run([sys.executable, "-X", "utf8", str(BRIDGE), *map(str, args)],
                          encoding="utf-8", errors="replace", capture_output=True, env=env)
    if result_path and Path(result_path).is_file():
        data = load_json(result_path)
    else:
        try:
            data = json.loads(proc.stdout)
        except ValueError:
            data = {"stdout": proc.stdout, "stderr": proc.stderr}
    if proc.returncode:
        stderr=proc.stderr.strip()
        included=isinstance(data,dict) and data.get("stderr")==proc.stderr
        raise RuntimeError(dumps(data) + ("\n" + stderr if stderr and not included else ""))
    return data


def task_data(lab=None, variant=None):
    records = [t for t in load_json(BASE / "data/assignments.json") if lab is None or t["lab"] == lab]
    if lab in (None,7):
        from lab7 import definitions
        records.append(dict(id="7.1",lab=7,number=1,title="Моделирование вычислительных систем",
                            source="Лабораторная работа 7 Задание 1.pdf",locator="условие PDF",
                            body="Построить и исследовать вычислительную систему по выбранному варианту.",
                            variants=definitions(),models=[],lectures=[]))
    if variant is not None:
        for task in records:
            options = task.pop("variants")
            task["available_variants"] = list(sorted(options, key=int))
            task["variant_data"] = options.get(variant)
    elif lab is None:
        return [{"lab": number, "variants": sorted({v for t in records if t["lab"] == number
                 for v in t["variants"]},key=int), "assignments": [t["title"] for t in records
                 if t["lab"] == number]} for number in sorted({t["lab"] for t in records})]
    for task in records:
        task["official_pdf"] = str(BASE / "assignments" / task["source"])
    return records


def template_root(root=None):
    configured = root or os.environ.get("ANYLAB_TEMPLATES")
    if configured:
        folder = Path(configured).resolve(strict=True)
    else:
        candidates = [BASE / "templates", Path.cwd() / "AnyLab-private-templates",
                      Path.cwd() / "outputs/AnyLab-private-templates"]
        folder = next((p for p in candidates if (p / "templates.json").is_file()), None)
    if folder is None or not (folder / "templates.json").is_file():
        raise FileNotFoundError("Укажите папку локального комплекта с templates.json через root или ANYLAB_TEMPLATES")
    return folder


def templates(lab, root=None):
    folder = template_root(root)
    entry = load_json(folder / "templates.json").get(str(lab))
    if not entry:
        raise ValueError(f"Нет лабораторной {lab} в каталоге шаблонов")
    if entry["report"]:
        entry["report"] = str(folder / entry["report"])
    if entry.get("report_fields"):
        entry["report_fields"] = str(folder / entry["report_fields"])
    if entry.get("report_reference"):
        entry["report_reference"] = str(folder / entry["report_reference"])
    if entry.get("reference_fields"):
        entry["reference_fields"] = str(folder / entry["reference_fields"])
    for items in entry["models"].values():
        for item in items:
            if item["kind"] == "alp":
                item["file"] = str(folder / item["file"])
                if item.get("fields"):
                    item["fields"] = str(folder / item["fields"])
    return entry


def prepare_lab(lab, destination, variant=None, root=None, variant_inputs=None,
                student=None, group=None, teacher=None, station=None, station_plan=None, addition=None):
    """Create a workspace from the exact project and report references."""
    if lab==7:
        from lab7 import prepare_reference
        return prepare_reference(destination,variant,student,group,teacher)
    import hashlib
    from projects import copy_resources, new_directory
    from reference_docx import inspect_reference
    from scenarios import course_options
    from models import child, children, load
    from bridge.anylogic import field
    from orthogonal_diagrams import align_diagrams
    from diagram_routing import arrange_other_diagrams, arrange_station_diagram

    folder = template_root(root)
    bundle = templates(lab, folder)
    reference = bundle.get("report_reference") or bundle.get("report")
    if not reference:
        raise ValueError("В комплекте указан каркас отчёта. Для точного оформления нужен оригинальный DOCX.")
    variant = str(variant).strip() if variant is not None else ""
    tasks = task_data(lab=lab, variant=variant)
    if not variant and any(task["available_variants"] for task in tasks):
        choices=sorted({v for task in tasks for v in task["available_variants"]},key=int)
        raise ValueError("Для этой работы есть варианты. Выберите один из: "+", ".join(choices))
    if not variant:
        variant=None
    variant_inputs = variant_inputs or {}
    if any(key not in {task["id"] for task in tasks} for key in variant_inputs):
        raise ValueError("Исходные данные должны быть привязаны к заданию")
    for task in tasks:
        if task["available_variants"] and not task["variant_data"] and not variant_inputs.get(task["id"]):
            raise ValueError(f"В задании {task['id']} нет строки для варианта {variant}. Нужны данные варианта.")

    def owned(path):
        result = Path(path).resolve(strict=True)
        if not result.is_relative_to(folder):
            raise ValueError("Образец должен находиться внутри указанного комплекта")
        return result

    source = owned(reference)
    layout = inspect_reference(source)
    dest = Path(destination).resolve()
    options = course_options(lab,station,station_plan,addition)
    if options.get("open_examples"):
        options["installed_examples"] = {name:examples(name,limit=5) for name in options["open_examples"]}
    plan = dict(lab=lab, variant=variant, report_author=bundle.get("report_reference_author"),
                report_source_name=source.name, report_sha256=layout["sha256"],
                report_reference=str(dest / "reference.docx"),
                report_layout=str(dest / "reference-fields.json"),
                report_mode="reference" if bundle.get("report_reference") else "fillable",
                student=student, group=group, teacher=teacher if teacher is not None else bundle.get('default_teacher'), scenario=options, tasks=[])
    with new_directory(dest) as stage:
        shutil.copy2(source, stage / "reference.docx")
        if options.get("station_plan"):
            location=Path(options["station_plan"])
            supplied=stage/("station-plan"+location.suffix)
            shutil.copy2(location,supplied)
            options["station_plan"]=str(dest/supplied.name)
        layout["template"] = plan["report_reference"]
        fields_file = bundle.get("reference_fields") or bundle.get("report_fields")
        if fields_file:
            layout["fill_fields"] = load_json(owned(fields_file))
            if plan['report_mode']=='fillable':
                shutil.copy2(owned(fields_file),stage/'reference.fill.json')
        (stage / "reference-fields.json").write_text(dumps(layout), encoding="utf-8")
        for task in tasks:
            entries = bundle["models"].get(task["id"], [])
            if not entries:
                raise ValueError(f"Нужен исходный проект для задания {task['id']}")
            entry = dict(task=task["id"], title=task["title"], assignment=task["official_pdf"],
                         variant_data=variant_inputs.get(task["id"]) or task["variant_data"],
                         shared_condition=not task["available_variants"], models=[])
            for number, model in enumerate(entries, 1):
                if model["kind"] == "previous-task":
                    entry["models"].append(model)
                    continue
                if model["kind"] == "installed-example":
                    alp = next((Path(p) for p in examples(model["query"]) if Path(p).stem.casefold()
                                == model["query"].casefold()), None)
                    if alp is None:
                        raise FileNotFoundError("Установленный пример AnyLogic не найден: " + model["query"])
                else:
                    alp = owned(model["file"])
                subdir = Path(f"task-{task['id']}") / f"model-{number}"
                copy_resources(alp, stage / subdir, True)
                model_path = stage / subdir / alp.name
                doc, model_xml = load(alp)
                changed = align_diagrams(model_xml)
                if task["id"]=="2.1":
                    from early_delivery import set_ship_probabilities
                    changed = set_ship_probabilities(model_xml,entry["variant_data"]) or changed
                if lab == 6:
                    main = next(n for n in children(child(model_xml,"ActiveObjectClasses"),"ActiveObjectClass")
                                if field(n,"Name") == "Main")
                    arrange_station_diagram(main)
                if arrange_other_diagrams(model_xml) or changed or lab == 6:
                    model_path.write_bytes(doc.toxml(encoding="utf-8"))
                else:
                    shutil.copy2(alp,model_path)
                row = dict(kind="alp", source=str(alp), sha256=hashlib.sha256(alp.read_bytes()).hexdigest(),
                           model=str(dest / subdir / alp.name))
                if model.get("fields"):
                    row["fields"] = str(dest / subdir / owned(model["fields"]).name)
                entry["models"].append(row)
            plan["tasks"].append(entry)
        (stage / "lab-plan.json").write_text(dumps(plan), encoding="utf-8")
    return plan


def finish_lab_report(workspace, destination, paragraphs, images, *, evidence_directory=None):
    """Apply a prepared dossier's field guide and student metadata."""
    from datetime import date
    import re
    from materials import check_reuse
    from reference_docx import refill_reference
    directory = Path(workspace).resolve(strict=True)
    plan = load_json(directory / "lab-plan.json")
    lab3=str(plan.get("lab"))=="3"
    source=directory / "reference.docx"
    if lab3:
        from lab3_report import report_template
        source,layout=report_template(directory,plan)
    else:
        layout=load_json(directory / "reference-fields.json")
    if plan["report_mode"] != "reference":
        raise ValueError("Для этого шаблона используйте fill_report с полями из reference-fields.json")
    if not plan["student"] or not plan["group"]:
        raise ValueError("Для титула укажите студента и группу при подготовке")
    guide = layout["fill_fields"]
    required_text = guide["paragraphs"]
    required_images = guide["images"]
    managed = {}
    if lab3:
        from lab3_report import CONSOLE
        required_images={key:value for key,value in required_images.items() if key not in CONSOLE}
        images={key:value for key,value in images.items() if key not in CONSOLE}
        managed={key:item for key,item in required_text.items() if item.get("generated_by")=="anylab"}
    metadata = {"STUDENT":plan["student"], "GROUP":plan["group"],
                "YEAR":str(date.today().year), "TEACHER":plan.get("teacher") or ""}
    if plan.get("variant"):
        metadata["VARIANT"]=plan["variant"]
    updates = dict(paragraphs)
    accepted_text=set(required_text)
    if lab3:
        accepted_text -= managed.keys()
        for key,item in managed.items():
            updates.pop(key,None)
            if "caption" in item:
                updates[key]=item["caption"]
            elif item["kind"]=="omit":
                updates[key]=""
        accepted_text.update(updates.keys() & managed.keys())
    for item in layout["paragraphs"]:
        if item["id"] not in required_text:
            continue
        original = item["text"]
        markers = re.findall(r"\{\{(\w+)\}\}", original)
        if markers and all(marker in metadata or marker=="VARIANT" and not plan.get("variant") for marker in markers):
            text=original
            if not plan.get("variant"):
                text=re.sub(r"\s*[·|—-]?\s*Вариант\s*\{\{VARIANT\}\}","",text,flags=re.I)
            updates[item["id"]] = re.sub(r"\{\{(\w+)\}\}", lambda match: metadata.get(match[1],""), text)
    if set(updates) != accepted_text or set(images) != set(required_images):
        missing = sorted(accepted_text - set(updates), key=int)
        missing_images = sorted(set(required_images) - set(images), key=int)
        raise ValueError(f"Проверьте карту полей. Абзацы: {missing}. Изображения: {missing_images}.")
    if lab3:
        from lab3_report import (check_report_content, console_evidence, format_body, format_tables, restore_model_listings,
                                 normalize_saved_figures, preserve_cover, preserve_legacy_paragraphs, remove_source_notes, write_console_blocks,
                                 write_receipt)
        from lab3_equations import render_equations
        from lab3_layout import polish_body
        proof=Path(evidence_directory) if evidence_directory else Path(destination).resolve().parent/"Проверка"
        images=normalize_saved_figures(images,paragraphs,proof)
        consoles=console_evidence(proof)
        if "ожидание завершается" in str(updates.get("358","")).lower():
            updates["358"]="Для 3D-анимации в модели размещены банкомат, зона ожидания и места обслуживания клиентов."
        if "ожидание завершается" in str(updates.get("364","")).lower():
            updates["364"]=""
        for item in layout["paragraphs"]:
            original=item["text"]
            if re.fullmatch(r"\s*7\. Пример запуска модели \(50 билетов\)\s*",original):
                updates[item["id"]]=original.replace(" (50 билетов)","")
        for key,replacement in {
                "457": "Для обоих сценариев использованы одинаковые интенсивность, длительность и зерно. "
                       "В таблице 9 приведены результаты адаптивного распределения.",
                "783": "В таблице 15 аналитические значения и результаты OptQuest приведены в отдельных столбцах.",
                "809": "В таблице 16 приведены результаты двух запусков OptQuest при разных значениях σ.",
                }.items():
            old=updates.get(key)
            old="".join(old) if isinstance(old,list) else old
            if old and ("заданы в таблице 9" in old or "первая строка результатов" in old.lower()):
                updates[key]=replacement
    from capture_figures import validate_capture_figure
    lab1=str(plan.get("lab"))=="1"
    lab2=str(plan.get("lab"))=="2"
    early_proof=Path(evidence_directory) if evidence_directory else Path(destination).resolve().parent/"Проверка"
    for key, requirement in required_images.items():
        if requirement.get("source_kind") == "anylogic-window-capture":
            try:
                if lab1:
                    from lab1_report import verify_figure
                    verify_figure(int(key)-3,images[key],early_proof)
                elif lab2:
                    from lab2_report import verify_figure
                    verify_figure(key,images[key],early_proof)
                else:
                    validate_capture_figure(images[key])
            except ValueError as error:
                caption=requirement.get("field") or f"Иллюстрация {key}"
                raise ValueError(f"{caption}: нужен снимок настоящих блоков AnyLogic. {error}") from error
    body = [str(v) if not isinstance(v,list) else "".join(v) for k,v in paragraphs.items()
            if k in required_text and required_text[k]["section"] != "Титульный лист"
            and len((str(v) if not isinstance(v,list) else "".join(v)).split()) >= 6]
    hits = check_reuse(CATALOG, body)
    if hits:
        raise ValueError("Переформулируйте совпадения с отчётами: " + dumps(hits[:6]))
    def format_lab3(document):
        render_equations(document,plan)
        preserve_legacy_paragraphs(document,paragraphs,managed)
        format_tables(document,plan,model_directory=proof.parent,evidence=proof,consoles=consoles)
        captions={key:"".join(value) if isinstance(value,list) else value
                  for key,value in {**updates,**paragraphs}.items()}
        check_report_content(document,captions,images,consoles,proof)
        write_console_blocks(document,consoles)
        restore_model_listings(document,proof.parent)
        remove_source_notes(document)
        preserve_cover(document)
        format_body(document)
        polish_body(document)
    if lab1:
        from lab1_report import format_report
    else:
        format_report=format_lab3 if lab3 else None
    result=refill_reference(source,destination,dict(
        sha256=layout["sha256"] if lab3 else plan["report_sha256"], paragraphs=updates, images=images,
        keep_paragraphs=[p["id"] for p in layout["paragraphs"] if p["id"] not in updates],
        keep_images=[p["id"] for p in layout["images"] if p["id"] not in images]),
        format_document=format_report)
    if lab3:
        write_receipt(Path(destination).resolve(),images,evidence_directory=evidence_directory)
    return result


def stage_template(lab, task, destination, model=1, root=None):
    from projects import copy_resources, new_directory
    options = templates(lab, root)["models"].get(task, [])
    if not 1 <= model <= len(options) or options[model - 1]["kind"] != "alp":
        raise ValueError(f"Готовый ALP для {task} в этом комплекте отсутствует")
    source = Path(options[model - 1]["file"]).resolve(strict=True)
    if not source.is_relative_to(template_root(root)):
        raise ValueError("Модель должна находиться внутри комплекта")
    with new_directory(destination) as stage:
        shutil.copytree(source.parent, stage, dirs_exist_ok=True)
        copy_resources(source, stage, False)
    return {"model": str(Path(destination).resolve() / source.name), "template": str(source)}


def fill_model(lab, task, destination, values, model=1, root=None):
    from tempfile import TemporaryDirectory
    from projects import create_project, new_directory
    from template_fill import patch_model
    with TemporaryDirectory() as working, new_directory(destination) as output:
        info = stage_template(lab, task, Path(working) / "template", model=model, root=root)
        source = Path(info["model"])
        patch_model(source, values.get("block_code", {}))
        options = values.get("spec", {})
        generated = create_project(source, Path(working) / "generated", options)
        shutil.copytree(Path(working) / "generated", output, dirs_exist_ok=True)
        for resource in source.parent.iterdir():
            target = output / resource.name
            if resource.is_dir():
                shutil.copytree(resource,target,dirs_exist_ok=True)
            elif resource != source and not resource.name.endswith(".fill.json") and not target.exists():
                shutil.copy2(resource,target)
    return {"model": str(Path(destination).resolve() / Path(generated["model"]).name),
            "template": info["template"]}


def examples(query="",limit=20):
    from projects import installation
    host = installation()
    if host is None:
        return []
    base = Path(os.environ.get("ProgramData", "C:/ProgramData")) / host.name / "eclipse/plugins"
    if not 1 <= limit <= 100:
        raise ValueError("limit must be 1–100")
    return [str(p) for p in sorted(base.glob("com.anylogic.examples_*/**/*.alp"))
            if all(word.casefold() in p.stem.casefold() for word in query.split())][:limit]


def video(model, destination, seconds=None, three_d=True, speed=None, screenshot=False, camera=None, warmup=None, shots=None, tour=False, profile=None, plan=None, tanker=True):
    from video_demo import record_demo
    if warmup is None:
        warmup = 30 if tour else 3
    if tour:
        from models import load
        _,tour_model=load(Path(model))
        if any(n.firstChild and n.firstChild.data=="прибытиеАвтомобилей" for n in tour_model.getElementsByTagName("Name")):
            from station_tour import record_station_tour
            return record_station_tour(model,destination,profile or "hd",1 if speed is None else speed,tanker=tanker,plan=plan)
        if not any(n.firstChild and n.firstChild.data=='Carton' for n in tour_model.getElementsByTagName('Name')):
            from scene_tour import record_scene_tour
            options={"plan":plan} if plan else {}
            return record_scene_tour(model,destination,96 if seconds is None else seconds,
                                     3 if speed is None else speed,warmup,profile or "hd",**options)
        from video_demo import record_tour
        from video_plan import planned_seconds
        duration = planned_seconds(model) if seconds is None else seconds
        options={"plan":plan} if plan else {}
        return record_tour(model, destination, duration, 2 if speed is None else speed, warmup, profile or "hd",**options)
    if seconds is None:
        seconds = 20
    if speed is None:
        speed = 1
    if shots is not None:
        from video_story import record_story
        return record_story(model,destination,shots)
    if not 3 <= seconds <= 120:
        raise ValueError("Длительность записи должна быть от 3 до 120 секунд")
    root = Path(destination).resolve()
    root.mkdir(parents=True, exist_ok=False)
    record_demo(Path(model).resolve(strict=True), root, root, seconds, three_d, 3, speed, screenshot,camera,warmup)
    return {"video": str(root / "demo.mp4"), "screenshot": str(root / "scene.png") if screenshot else None}


def run_model(model, destination, experiment, timeout=720, until="finished", close=None, metrics=None):
    if until not in {"started", "finished"}:
        raise ValueError("until: started или finished")
    if not 0 <= timeout <= 900:
        raise ValueError("timeout: 0–900 секунд (0 — без лимита)")
    out = Path(destination)
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise FileExistsError(f"Укажите пустой каталог запуска: {out}")
    args = ["run", Path(model).resolve(strict=True), "--experiment", experiment, "--out", destination,
            "--timeout", timeout, "--until", until]
    if close is not None:
        args.append("--close" if close else "--no-close")
    if metrics:
        args.extend(["--metrics", dumps(metrics)])
    return native(args, result_path=Path(destination) / "result.json")


def close_run(destination):
    from bridge.anylogic import close_run_tree
    folder=Path(destination).resolve(strict=True)
    token=(folder/"run.id").read_text(encoding="ascii").strip()
    result=load_json(folder/"result.json")
    if result.get("project")!=f"AnyLab_{token}":
        raise ValueError("Каталог не совпадает с идентификатором запуска AnyLab")
    return {"closed_runtime_pids":close_run_tree(result)}


def calibrated_run(source, destination, experiment, minutes=12, member=None, metrics=None, keep_final_open=False):
    from experiments import budget
    seconds = 60 * float(minutes)
    if not math.isfinite(seconds) or not 0 < seconds <= 900:
        raise ValueError("Укажите бюджет до 15 минут")
    dest = Path(destination).resolve()
    dest.mkdir(parents=True, exist_ok=False)
    started = time.monotonic()
    def remaining():
        left = int(seconds - (time.monotonic() - started))
        if left < 1:
            raise TimeoutError("Время истекло до запуска следующего этапа")
        return left
    pilot = budget(source, dest / "pilot", experiment, minutes, member=member)
    tick = time.monotonic()
    evidence = run_model(pilot["model"], dest / "pilot-run", experiment, remaining(), close=True,
                         metrics=metrics)
    measured = time.monotonic() - tick
    sim = max(.20, float(evidence.get("simulation_seconds", measured)))
    overhead = max(0.0, measured - sim)
    plan = budget(source, dest / "planned", experiment, remaining() / 60, sim,
                  member=member, overhead_seconds=overhead)
    run = run_model(plan["model"], dest / "run", experiment, remaining(), close=not keep_final_open, metrics=metrics)
    return {"pilot_wall_seconds": round(measured, 2), "plan": plan, "run": run,
            "total_seconds": round(time.monotonic() - started, 2)}


def dispatch(action, params):
    from studio_build import build as studio_build, catalog as studio_catalog
    from studio_web import open_studio
    from pdf_export import export_pdf
    from template_fill import fill_report
    from reference_docx import inspect_reference, refill_reference
    from scenarios import conveyor_scenario, conveyor_capacity
    from lr5_bundle import bundle_lab5
    from capture_figures import capture_figure
    from diagram_routing import layout_diagrams
    import experiments
    import materials
    import projects
    functions = {
        "studio_open": open_studio,
        "studio_catalog": studio_catalog,
        "studio_build": studio_build,
        "tasks": task_data,
        "templates": templates,
        "prepare_lab": prepare_lab,
        "conveyor_scenario": conveyor_scenario,
        "conveyor_capacity": conveyor_capacity,
        "bundle_lab5": bundle_lab5,
        "finish_lab_report": finish_lab_report,
        "capture_figure": capture_figure,
        "stage_template": stage_template,
        "fill_model": fill_model,
        "fill_report": fill_report,
        "inspect_reference": inspect_reference,
        "refill_reference": refill_reference,
        "examples": examples,
        "video": video,
        "index": index_sources,
        "sources": lambda: materials.list_sources(CATALOG),
        "search": lambda query, limit=12: materials.search(CATALOG, query, limit),
        "inspect": inspect_model,
        "layout_diagrams": layout_diagrams,
        "generate": projects.create_project,
        "budget": experiments.budget,
        "calibrate": calibrated_run,
        "run": run_model,
        "close_run": close_run,
        "report": lambda spec, destination: materials.write_report(CATALOG, spec, destination),
        "pdf": export_pdf,
        "check_text": lambda paragraphs: materials.check_reuse(CATALOG, paragraphs),
        "doctor": lambda: native(["doctor"]),
        "windows": lambda: native(["windows"]),
        "capture": lambda window, destination: native(["capture", "--window", window, "--out", destination]),
        "record": lambda window, destination, seconds=20: native(["record", "--window", window,
                                     "--out", destination, "--seconds", seconds]),
    }
    if action not in functions:
        raise ValueError(f"Неизвестная команда {action!r}")
    if isinstance(params.get("source"), str) and "!/" in params["source"]:
        params = dict(params)
        src, member = params["source"].split("!/", 1)
        if params.get("member", member) != member:
            raise ValueError("Указаны разные пути внутри архива")
        params.update(source=src, member=member)
    return functions[action](**params)


# One schema is shared by the CLI and the tool discovery endpoint.
COMMANDS = {
    "layout_diagrams": ("Развести подписи, блоки и провода в готовом ALP перед прогоном и съёмкой.",
                        ("model",), {"model":"string"}),
    "studio_open": ("Открыть локальную веб-мастерскую для ЛР1–7.", ("destination",), {"destination":"string"}),
    "studio_catalog": ("Показать лабораторные, шаблоны и дополнения веб-мастерской.", (), {}),
    "studio_build": ("Собрать комплект ЛР1–7 или подготовить модели ЛР4–7.", ("raw","destination"),
                     {"raw":"object","destination":"string","prepare_only":"boolean","preview_only":"boolean"}),
    "tasks": ("Список лабораторных и вариантов или условия всех заданий указанной работы.", (), {"lab":"integer","variant":"string"}),
    "templates": ("Показать локальные образцы всех заданий и общий шаблон DOCX по лабораторной.", ("lab",), {"lab":"integer","root":"string"}),
    "prepare_lab": ("Подготовить DOCX и проекты всех заданий из встроенного или выбранного комплекта.",
                    ("lab","destination"), {"lab":"integer","variant":"string","destination":"string","root":"string","variant_inputs":"object",
                                                     "student":"string","group":"string","teacher":"string",
                                                     "station":"string","station_plan":"string","addition":"string"}),
    "conveyor_scenario": ("Подготовить прогон ЛР5. Полный режим добавляет сборку с поперечной подачей детали и разгрузку по трём складам.",
                           ("source","destination","rate"), {"source":"string","destination":"string","rate":"number",
                                                             "horizon":"number","seed":"integer","full_line":"boolean",
                                                             "palette":"string","layout":"string","component":"string","scene":"object"}),
    "conveyor_capacity": ("Измерить выпуск и область насыщения полного конвейера на сетке интенсивностей в ограниченном бюджете.",
                          ("source","destination"), {"source":"string","destination":"string","rates":"array",
                                                        "horizon":"number","seed":"integer","minutes":"number"}),
    "bundle_lab5": ("Собрать ЛР5 с двумя ALP и двумя видео, общим отчётом и CSV.",
                    ("destination","student","model_1","model_2","video_1","video_2","docx","pdf","capacity"),
                    {k:"string" for k in ("destination","student","model_1","model_2","video_1","video_2","docx","pdf","capacity","evidence")}),
    "finish_lab_report": ("Заполнить отчёт из подготовленного комплекта. Титул берётся из lab-plan.json.",
                          ("workspace","destination","paragraphs","images"),
                          {"workspace":"string","destination":"string","paragraphs":"object","images":"object"}),
    "capture_figure": ("Обрезать или собрать вертикально настоящие кадры capture без перерисовки. sources: объекты path и необязательный box [left,top,right,bottom].",
                       ("sources","destination"), {"sources":"array","destination":"string"}),
    "stage_template": ("Скопировать готовую модель ALP и её ресурсы в новый рабочий каталог.", ("lab","task","destination"), {"lab":"integer","task":"string","destination":"string","model":"integer","root":"string"}),
    "fill_model": ("Заполнить переменные и свойства блоков в копии готового ALP.", ("lab","task","destination","values"),
                   {"lab":"integer","task":"string","destination":"string","values":"object","model":"integer","root":"string"}),
    "fill_report": ("Заполнить поля, таблицы и места для снимков в готовом DOCX.", ("template","destination","values"),
                    {"template":"string","destination":"string","values":"object"}),
    "inspect_reference": ("Разметить абзацы, ячейки и изображения оригинального DOCX с привязкой к хешу.", ("template",), {"template":"string"}),
    "refill_reference": ("Заменить содержимое в оригинальной структуре DOCX, сохранив оформление.", ("template","destination","values"),
                         {"template":"string","destination":"string","values":"object"}),
    "examples": ("Найти установленные примеры AnyLogic (по словам в английском названии).", (), {"query":"string","limit":"integer"}),
    "video": ("Записать демонстрацию одним планом или списком shots с 2D, 3D и крупными планами.", ("model","destination"), {"model":"string","destination":"string","seconds":"integer","three_d":"boolean","speed":"number","screenshot":"boolean","camera":"object","warmup":"number","shots":"array", "tour":"boolean","profile":"string"}),
    "index": ("Обновить индекс материалов. По умолчанию берётся список из sources.json.", (), {"paths":"array"}),
    "sources": ("Показать доступные и отсутствующие материалы, включая модели внутри архивов.", (), {}),
    "search": ("Найти фрагменты материалов и координаты источников.", ("query",), {"query":"string", "limit":"integer"}),
    "inspect": ("Прочитать структуру ALP, имена элементов, параметры, геометрию и эксперименты.", ("source",), {"source":"string", "member":"string"}),
    "generate": ("Создать вариант модели и ресурсы в новом каталоге. Настройки описаны в README.", ("source","destination","spec"),
                 {"source":"string", "member":"string", "destination":"string", "spec":"object"}),
    "budget": ("Подготовить копию для пилота либо применить его замер к числу прогонов.", ("source","destination","experiment"),
               {"source":"string","destination":"string","experiment":"string","minutes":"number","pilot_seconds":"number","overhead_seconds":"number","member":"string"}),
    "calibrate": ("Выполнить пилот и затем серию в общем бюджете до 15 минут.", ("source","destination","experiment"),
               {"source":"string","destination":"string","experiment":"string","minutes":"number","member":"string","metrics":"object"}),
    "run": ("Запустить эксперимент. По завершении процессы запуска закрываются. Для съёмки используйте until=started, затем close_run.", ("model","destination","experiment"),
            {"model":"string","destination":"string","experiment":"string","timeout":"integer","until":"string","close":"boolean","metrics":"object"}),
    "close_run": ("Закрыть процессы конкретного запуска после кадра или записи.", ("destination",), {"destination":"string"}),
    "windows": ("Получить идентификаторы окон для захвата.", (), {}),
    "capture": ("Сохранить снимок выбранного окна в PNG.", ("window","destination"), {"window":"string","destination":"string"}),
    "record": ("Записать окно демонстрации в MP4.", ("window","destination"), {"window":"string","destination":"string","seconds":"integer"}),
    "check_text": ("Проверить предложения по образцам, истории и первичным материалам.", ("paragraphs",), {"paragraphs":"array"}),
    "report": ("Создать DOCX по образцу, спецификации и снимкам.", ("spec","destination"), {"spec":"object","destination":"string"}),
    "pdf": ("Экспортировать DOCX в PDF. Движок auto, word, libreoffice или reportlab.", ("source","destination"), {"source":"string","destination":"string","engine":"string"}),
    "doctor": ("Проверить наличие AnyLogic и средств захвата.", (), {}),
}


def tools_list():
    return [{"name": name, "description": description, "inputSchema": {
        "type": "object", "properties": {k: {"type": v} for k, v in fields.items()},
        "required": list(required), "additionalProperties": False}}
        for name, (description, required, fields) in COMMANDS.items()]


def mcp(list_tools=tools_list, call=dispatch):
    versions = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
    for line in sys.stdin.buffer:
        msg = {}
        try:
            msg = json.loads(line)
            method = msg["method"]
            if "id" not in msg:
                continue
            p = msg.get("params", {})
            if method == "initialize":
                version = p.get("protocolVersion")
                result = {"protocolVersion": version if version in versions else versions[0],
                          "capabilities": {"tools": {}}, "serverInfo": {"name":"anylab","version":"1.0"}}
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": list_tools()}
            elif method == "resources/list":
                result = {"resources": []}
            elif method == "resources/templates/list":
                result = {"resourceTemplates": []}
            elif method == "tools/call":
                try:
                    data = call(p["name"], p.get("arguments", {}))
                    result = {"content": [{"type":"text","text":dumps(data)}]}
                except Exception as err:
                    result = {"isError": True, "content": [{"type":"text","text":str(err)}]}
            else:
                raise LookupError(method)
            reply = {"result": result}
        except Exception as err:
            reply = {"error":{"code": -32601 if isinstance(err, LookupError) else -32600,
                              "message": str(err)}}
        reply.update(jsonrpc="2.0", id=msg.get("id") if isinstance(msg, dict) else None)
        print(dumps(reply), flush=True)


def json_arg(value):
    return load_json(value[1:]) if value.startswith("@") else json.loads(value)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    cli = argparse.ArgumentParser(description="Локальная мастерская моделей AnyLogic")
    subs = cli.add_subparsers(dest="action", required=True)
    subs.add_parser("serve", help="MCP-сервер по stdio")
    for action, (description, required, fields) in COMMANDS.items():
        cmd = subs.add_parser(action, help=description, description=description)
        for key, kind in fields.items():
            kwargs = {"required": key in required, "default": argparse.SUPPRESS}
            if kind == "boolean":
                kwargs["action"] = argparse.BooleanOptionalAction
            else:
                kwargs["type"] = {"string":str,"integer":int,"number":float,"array":json_arg,"object":json_arg}[kind]
            cmd.add_argument("--" + key.replace("_","-"), **kwargs)
    params = vars(cli.parse_args())
    action = params.pop("action")
    if action == "serve":
        mcp()
        return
    try:
        print(json.dumps(dispatch(action, params), ensure_ascii=False, indent=2, default=str))
    except Exception as err:
        print(dumps({"error": str(err)}), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
