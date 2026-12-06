"""Open a job's model in a separate AnyLogic editor and capture its real UI."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess
import time
from types import SimpleNamespace
import uuid

from bridge.anylogic import adapt_alp_version, locate
from projects import copy_resources
from studio_process import windows_job


class Editor:
    def __init__(self, root):
        self.root=root
        self.process=None
        self.close_job=None
        self.model=None
        self.workspace=None

    def open(self, model):
        if self.model==model and self.process and self.process.poll() is None:
            return self.window()
        self.close()
        if model.suffix.lower()!=".alp" or not model.is_file():
            raise ValueError("Выберите существующую модель ALP этой сборки")
        self.home,version=locate()
        folder=self.root/"Редактор AnyLogic"/uuid.uuid4().hex
        folder.mkdir(parents=True)
        staged=folder/"Модель"
        staged.mkdir()
        copy_resources(model,staged,False)
        copy=staged/model.name
        from xml.dom import minidom
        document=minidom.parse(str(model))
        if adapt_alp_version(document.documentElement,version):
            copy.write_bytes(document.toxml(encoding="utf-8"))
        else:
            shutil.copy2(model,copy)
        self.workspace=folder/"workspace"
        prefs=self.workspace/".metadata"/".plugins"/"org.eclipse.core.runtime"/".settings"
        prefs.mkdir(parents=True)
        (prefs/"com.anylogic.preferences.prefs").write_text("eclipse.preferences.version=1\nShowIntro=false\n",encoding="ascii")
        self.process=subprocess.Popen([str(self.home/"AnyLogic.exe"),"-data",str(self.workspace),str(copy)],
                                      cwd=self.home,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            self.close_job=windows_job(self.process.pid)
        except OSError:
            self.close()
            raise
        self.model=model
        return self.window()

    def window(self):
        from bridge.media import windows
        if not self.process:
            raise ValueError("Сначала откройте модель в редакторе")
        for _ in range(75):
            if self.process.poll() is not None:
                raise RuntimeError("Редактор AnyLogic завершился до открытия модели")
            rows=[row for row in windows(self.home) if row["pid"]==self.process.pid]
            editor=next((row for row in rows if "anylogic" in row["title"].casefold()
                         and row["title"].casefold()!="anylogic"),None)
            if editor:
                try:
                    log=(self.workspace/".metadata"/".log").read_text(encoding="utf-8",errors="replace")
                    opened=("Restore models:" in log and "No converters need to be applied to model" in log)
                except OSError:
                    opened=False
                if opened:
                    time.sleep(.7)
                    return {"state":"ready","title":editor["title"],"hwnd":editor["hwnd"]}
            time.sleep(.4)
        return {"state":"waiting","model":str(self.model)}

    def capture(self, destination, actions):
        from bridge.media import command, editor_actions, maximize_editor
        editor=self.window()
        if editor["state"]!="ready":
            return editor
        if actions:
            editor_actions(editor["hwnd"],self.process.pid,actions)
        else:
            maximize_editor(editor["hwnd"])
        buffer=StringIO()
        with redirect_stdout(buffer):
            command(SimpleNamespace(cmd="capture",window=editor["hwnd"],out=destination),self.home)
        from capture_figures import digest
        sidecar=destination.with_name(destination.name+".capture.json")
        proof=json.loads(sidecar.read_text(encoding="utf-8"))
        proof["editor_model"]={"path":str(self.model),"sha256":digest(self.model)}
        sidecar.write_text(json.dumps(proof,ensure_ascii=False,indent=2),encoding="utf-8")
        result=json.loads(buffer.getvalue())
        result.update(state="captured",model=str(self.model))
        return result

    def close(self):
        if self.close_job:
            self.close_job()
            self.close_job=None
        elif self.process and self.process.poll() is None:
            self.process.kill()
        if self.process:
            self.process.wait(timeout=10)
            self.process=None
        self.model=None
        self.workspace=None
        return {"state":"closed"}
