"""Read the local Codex CLI model catalog and validate per-job selections."""
import json
import os
from pathlib import Path

EFFORTS={"low":"Лёгкое","medium":"Среднее","high":"Высокое","xhigh":"Очень высокое"}


def options():
    home=Path(os.environ.get("CODEX_HOME") or Path.home()/".codex")
    try:
        items=json.loads((home/"models_cache.json").read_text(encoding="utf-8"))["models"]
    except (OSError,ValueError,KeyError):
        items=[]
    models={}
    for item in items:
        if item.get("visibility")!="list" or item.get("supported_in_api") is False:
            continue
        levels={level["effort"] for level in item.get("supported_reasoning_levels",[])}
        model=item["slug"]
        models[model]={"title":item.get("display_name") or model,
                       "efforts":[level for level in EFFORTS if level in levels],
                       "default_effort":item.get("default_reasoning_level"),
                       "fast":any(tier.get("id") in {"priority","fast"} for tier in item.get("service_tiers",[]) or [])
                       or "fast" in (item.get("additional_speed_tiers") or [])}
    try:
        try:
            import tomllib
        except ImportError:
            import tomli as tomllib
        defaults=tomllib.loads((home/"config.toml").read_text(encoding="utf-8"))
    except (ImportError,OSError,ValueError):
        defaults={}
    model=defaults.get("model") or ""
    return {"models":models,"efforts":EFFORTS,"default_model":model if model in models else "",
            "default_effort":defaults.get("model_reasoning_effort"),
            "default_fast":defaults.get("service_tier") in {"fast","priority"}}


def normalize(raw):
    if not raw:
        return {}
    if not isinstance(raw,dict) or set(raw)!={"model","effort","fast"}:
        raise ValueError("Проверьте настройки Codex")
    model,effort,fast=(raw[key] for key in ("model","effort","fast"))
    if not isinstance(model,str) or not isinstance(effort,str) or type(fast) is not bool:
        raise ValueError("Проверьте настройки Codex")
    entry=options()["models"].get(model)
    if not entry or effort not in entry["efforts"] or (fast and not entry["fast"]):
        raise ValueError("Эта модель или комбинация настроек отсутствует в каталоге Codex CLI")
    return {"model":model,"effort":effort,"fast":fast}


def cli_args(settings):
    if not settings:
        return []
    return ["--model",settings["model"],"-c","model_reasoning_effort="+json.dumps(settings["effort"]),
            "-c",'service_tier="fast"' if settings["fast"] else 'service_tier="default"']
