"""Recover quantities from the recorded annual inventory experiment."""
import csv
import hashlib
import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
from xml.etree import ElementTree as ET


PRICE_PARAMETERS = ("Себестоимость", "Распродажа", "НормальнаяЦена")
REPORT_FIELDS = {
    "Смоделировано дней": "days",
    "Годовая прибыль, руб.": "profit",
    "Все издержки, руб.": "cost",
    "Потери от избытка, руб.": "over",
    "Потери от дефицита, руб.": "under",
}


def _number(text):
    value = Decimal("".join(text.split()).replace(",", "."))
    if not value.is_finite():
        raise ValueError("Ожидалось конечное число")
    return value


def _inventory_basis(model):
    root = ET.parse(model)
    main = root.find(".//ActiveObjectClass[Name='Main']")
    simulation = root.find(".//SimulationExperiment[Name='Simulation']")
    if main is None or simulation is None:
        return None
    required = {
        "Дней++;",
        "Избыток=Math.max(0,РазмерЗакупки-Спрос);",
        "Недостаток=Math.max(0,Спрос-РазмерЗакупки);",
        "ПотериИзбыток+=Избыток*(Себестоимость-Распродажа);",
        "ПотериДефицит+=Недостаток*(НормальнаяЦена-Себестоимость);",
    }
    actions = [
        {re.sub(r"\s+", "", statement) + ";" for statement in (action.text or "").split(";")[:-1]}
        for action in main.findall(".//EmbeddedObject/Parameters/Parameter/Value/Code")
    ]
    if sum(required <= statements for statements in actions) != 1:
        return None
    if any(len(parameter) != 1 for parameter in simulation.findall("Parameters/Parameter")
           if parameter.findtext("ParameterName") in PRICE_PARAMETERS):
        return None
    variables = {variable.findtext("Name"): variable for variable in main.findall("Variables/Variable")}
    for name in ("Дней", "ПотериИзбыток", "ПотериДефицит"):
        if variables[name].findtext("Properties/InitialValue/Code") != "0":
            return None
    return tuple(_number(variables[name].findtext("Properties/DefaultValue/Code", ""))
                 for name in PRICE_PARAMETERS)


def annual_quantities(model_folder, evidence, report_rows):
    """Return year demand, excess and shortage for matching verified financial data."""
    if model_folder is None or evidence is None:
        return None
    models = list(model_folder.glob("*.alp"))
    if len(models) != 1:
        return None
    model = models[0]
    try:
        basis = _inventory_basis(model)
        if basis is None:
            return None
        cost, salvage, retail = basis
        if not salvage < cost < retail:
            return None
        reported = dict(report_rows)
        expected = {metric: _number(reported[label]) for label, metric in REPORT_FIELDS.items()}
        digest = hashlib.sha256(model.read_bytes()).hexdigest()
    except (OSError, ET.ParseError, KeyError, TypeError, ValueError, InvalidOperation):
        return None

    # Proof may point to a launch copy from before unrelated edits to the final model.
    workspace = evidence.resolve().parent.parent
    confirmed = set()
    for path in evidence.glob("*-result.json"):
        try:
            result = json.loads(path.read_text(encoding="utf-8-sig"))
            if result.get("state") != "finished" or result.get("experiment") != "Simulation":
                continue
            if Path(result["model"]).name != model.name:
                continue
            if result.get("sha256") != digest:
                saved = Path(result["instrumented_model"]).resolve()
                if not saved.is_relative_to(workspace) or _inventory_basis(saved) != basis:
                    continue
            metrics = path.with_name(path.name.removesuffix("-result.json") + "-metrics.csv")
            with metrics.open(encoding="utf-8-sig", newline="") as file:
                entries = list(csv.DictReader(file))
            if len(entries) != 1 or any(_number(entries[0][key]) != value for key, value in expected.items()):
                continue
            days = expected["days"]
            production = _number(entries[0]["volume"])
            excess = expected["over"] / (cost - salvage)
            shortage = expected["under"] / (retail - cost)
            demand = days * production - excess + shortage
            values = (demand, excess, shortage)
            if (days == 365 and expected["cost"] == expected["over"] + expected["under"]
                    and expected["profit"] + expected["cost"] == demand * (retail - cost)
                    and all(value >= 0 and value == value.to_integral_value() for value in values)):
                confirmed.add(tuple(map(int, values)))
        except (OSError, ET.ParseError, KeyError, AttributeError, TypeError, ValueError, InvalidOperation):
            continue
    return confirmed.pop() if len(confirmed) == 1 else None
