"""Expose only user-facing Codex messages from a build's JSONL log."""

import json
import os


def codex_messages(workspace):
    logs=[]
    for pattern in ("Задание Codex", "Отчёт Codex", "Доработка Codex", "доработка-*"):
        for directory in workspace.glob(pattern):
            path=directory/"Журнал Codex.txt"
            try:
                if path.resolve().is_relative_to(workspace.resolve()):
                    logs.append((path.stat().st_mtime_ns,path))
            except OSError:
                continue
    messages=[]
    for _,path in sorted(logs)[-4:]:
        try:
            with path.open("rb") as stream:
                start=max(0,stream.seek(0,os.SEEK_END)-256*1024)
                stream.seek(start)
                if start:
                    stream.readline()
                lines=stream.read(256*1024).split(b"\n")[:-1]
        except OSError:
            continue
        for line in lines:
            try:
                event=json.loads(line)
            except (ValueError,UnicodeError):
                continue
            if not isinstance(event,dict) or event.get("type")!="item.completed":
                continue
            item=event.get("item")
            if isinstance(item,dict) and item.get("type")=="agent_message":
                value=item.get("text")
                if isinstance(value,str) and value.strip():
                    messages.append(value.strip()[:4000])
    return messages[-32:]
