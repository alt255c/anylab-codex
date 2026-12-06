"""Run the current Studio job's experiments under the desktop Windows account."""
from concurrent.futures import ThreadPoolExecutor, TimeoutError
import json
import os
from pathlib import Path
import subprocess
import sys

from anylab import mcp
from studio_editor import Editor
from studio_process import windows_job

BRIDGE=Path(__file__).with_name("bridge")/"anylogic.py"


def run_experiment(model, destination, experiment, metrics, capture_result=None):
    command=[sys.executable,"-X","utf8",str(BRIDGE),"run",str(model),"--out",str(destination),
             "--experiment",experiment,"--timeout","0","--until","finished","--close"]
    if metrics:
        command.extend(["--metrics",json.dumps(metrics,ensure_ascii=False)])
    if capture_result:
        command.extend(["--capture-result",str(capture_result)])
    with subprocess.Popen(command,encoding="utf-8",stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                          creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)) as proc:
        close_job=None
        try:
            if os.name=="nt":
                try:
                    close_job=windows_job(proc.pid)
                except OSError:
                    # The bridge still closes the IDE and its tagged child processes.
                    pass
            _,stderr=proc.communicate()
        finally:
            if close_job:
                close_job()
    log=destination/"result.json"
    if not log.is_file():
        raise RuntimeError(f"AnyLogic · {experiment} · нет файла {log}\n{stderr.strip()}")
    result=json.loads(log.read_text(encoding="utf-8"))
    if proc.returncode or not result.get("finished"):
        error=result.get("error") or "Эксперимент AnyLogic не завершился"
        sources=[f"Результат: {log}"]
        if result.get("console_log"):
            sources.append(f"Консоль: {result['console_log']}")
        if stderr.strip():
            sources.append(stderr.strip())
        raise RuntimeError("\n".join([f"AnyLogic · {Path(model).name} · {experiment}",error,*sources]))
    return result


def serve(workspace):
    workspace=workspace.resolve(strict=True)
    properties={"model":{"type":"string"},"destination":{"type":"string"},
                "experiment":{"type":"string"},"metrics":{"type":"object"},
                "capture_result":{"type":"string","description":"Путь для PNG окна после завершения эксперимента, до его закрытия"}}
    run={"name":"run","description":"Запустить настольный AnyLogic и выполнить эксперимент текущей сборки.",
         "inputSchema":{"type":"object","properties":properties,"additionalProperties":False,
                        "required":["model","destination","experiment"]}}
    status={"name":"experiment_status","description":"Подождать до 40 секунд и получить состояние последнего эксперимента.",
            "inputSchema":{"type":"object","properties":{},"additionalProperties":False}}
    cancel={"name":"cancel_experiment","description":"Остановить работающий эксперимент этой сборки и закрыть его процессы.",
            "inputSchema":{"type":"object","properties":{},"additionalProperties":False}}
    open_editor={"name":"open_editor","description":"Открыть отдельный редактор AnyLogic с копией ALP текущей сборки, без прогона.",
                 "inputSchema":{"type":"object","properties":{"model":{"type":"string"}},"required":["model"],"additionalProperties":False}}
    capture_editor={"name":"capture_editor","description":"Снять собственное окно редактора в PNG с .capture.json. Координаты действий берутся из последнего снимка. Допустимы click, double_click, scroll со steps и необязательным ctrl, key со значением Escape, Home, End, Up, Down, Left, Right, PageUp, PageDown, Enter или Tab.",
                    "inputSchema":{"type":"object","properties":{"destination":{"type":"string"},"actions":{"type":"array","items":{"type":"object"}}},
                                   "required":["destination"],"additionalProperties":False}}
    close_editor={"name":"close_editor","description":"Закрыть редактор этой сборки.",
                  "inputSchema":{"type":"object","properties":{},"additionalProperties":False}}
    editor=Editor(workspace)
    active=None
    active_destination=None
    failed_license=None

    def local(value):
        path=(workspace/value).resolve()
        if path==workspace or not path.is_relative_to(workspace):
            raise ValueError("Файл или каталог запуска находится вне этой сборки")
        return path

    def result():
        nonlocal failed_license
        try:
            return active.result(timeout=40)
        except TimeoutError:
            try:
                evidence=json.loads((active_destination/"result.json").read_text(encoding="utf-8"))
            except (OSError,ValueError):
                evidence={}
            return {"state":"waiting","compiled":evidence.get("compiled",False),
                    "started":evidence.get("started",False),"finished":evidence.get("finished",False)}
        except RuntimeError as error:
            if "лицензия недействительна" in str(error):
                failed_license=error
            raise

    def call(name,params):
        nonlocal active, active_destination
        if name=="open_editor" and params.keys()=={"model"}:
            return editor.open(local(params["model"]))
        if name=="capture_editor" and not params.keys()-{"destination","actions"} and "destination" in params:
            return editor.capture(local(params["destination"]),params.get("actions",[]))
        if name=="close_editor" and not params:
            return editor.close()
        if name=="experiment_status" and not params and active is not None:
            return result()
        if name=="cancel_experiment" and not params and active is not None:
            if not active.done() and (active_destination/"run.id").exists():
                (active_destination/"cancelled").touch()
            return result()
        if name!="run" or params.keys()-properties.keys():
            raise ValueError("Неизвестный инструмент или параметры")
        if failed_license:
            raise failed_license
        if active is not None and not active.done():
            raise ValueError("Эксперимент уже запущен. Вызовите experiment_status")
        model=local(params["model"])
        if model.suffix.lower()!=".alp":
            raise ValueError("Ожидается файл ALP")
        active_destination=local(params["destination"])
        capture=local(params["capture_result"]) if "capture_result" in params else None
        active=pool.submit(run_experiment,model,active_destination,params["experiment"],params.get("metrics"),capture)
        return result()

    with ThreadPoolExecutor(max_workers=1) as pool:
        try:
            mcp(lambda:[run,status,cancel,open_editor,capture_editor,close_editor],call)
        finally:
            editor.close()
            if active and not active.done() and (active_destination/"run.id").exists():
                (active_destination/"cancelled").touch()


if __name__=="__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    serve(Path(sys.argv[1]))
