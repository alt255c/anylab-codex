"""Validate the three early labs before accepting a Codex delivery."""
from pathlib import Path
import re

from models import child, children, field, index_model, load, set_parameters


EXPERIMENTS = {
    "1.1": ("ExpC1Q0", "TriC1Q0"),
    "1.2": ("ExpC1Q5", "TriC1Q5"),
    "1.3": ("ExpC2Q4", "TriC2Q4", "ExpC3Q3", "TriC3Q3"),
    "2.1": ("FixedProbabilities", "TriangularProbabilities"),
}
PARTS = {"1": ("1.1", "1.2", "1.3"), "2": ("2.1", "2.2"), "3": ("3.1", "3.2", "3.3")}
REPLICATIONS = {"2.2": 10, "3.3": 100}


class EarlyDeliveryError(ValueError):
    def __init__(self, part, message):
        super().__init__(message)
        self.step = part


def set_ship_probabilities(model, condition):
    """Set the eight variant inputs of the prepared two-experiment model."""
    index = index_model(model)
    if "Main.ТреугольныйРежим" not in index or not isinstance(condition,dict):
        return False
    names = {"P":"P", "Q":"Q", "A min":"Pmin", "A max":"Pmax", "A mode":"Pmode",
             "B min":"Qmin", "B max":"Qmax", "B mode":"Qmode"}
    values = {names[name]:float(value.replace(",","."))
              for name,value in re.findall(r"([AB] (?:min|max|mode)|P|Q)\s*=\s*(\d+(?:[,.]\d+)?)",
                                           condition.get("text",""))}
    if set(values)==set(names.values()):
        set_parameters(index,{f"Main.{name}":value for name,value in values.items()})
        return True
    return False


def instructions(lab):
    if lab == "2":
        fixed, triangular = EXPERIMENTS["2.1"]
        return f"""Поставка ЛР2: два ALP, по одному в каталогах 2.1 и 2.2.
В 2.1 создай в одной модели два SimulationExperiment: {fixed} и {triangular}.
Сравни фиксированные и треугольные вероятности на одинаковом числе испытаний и сверь базовый режим с аналитикой.
В 2.2 сохрани в одной модели Simulation и два эксперимента варьирования, без репликаций и с не менее чем 10 репликациями на точку.
Построй графики AnyLogic, в отчёте покажи среднее, минимум и максимум серии и число репликаций."""
    if lab == "3":
        return """Поставка ЛР3: три ALP, по одному в 3.1, 3.2 и 3.3.
В 3.1 сохрани симуляцию по своему варианту. В 3.2 сохрани симуляцию банка, варьирование интенсивности и эксперименты для сравнения двух правил маршрутизации в одной модели. Сравнение можно оформить вторым варьированием или двумя отдельными симуляциями при контрольной нагрузке.
В 3.3 сохрани в одном ALP годовую симуляцию, варьирование без репликаций, варьирование со 100 репликациями на точку и две оптимизации для исходного и изменённого разброса спроса."""
    cases = "\n".join(f"- {part} · {', '.join(EXPERIMENTS[part])}." for part in PARTS[lab])
    return f"""Поставка ЛР1: ровно три ALP во всём «Комплекте», по одному в каталогах 1.1, 1.2 и 1.3.
Запускаемые эксперименты SimulationExperiment внутри этих моделей:
{cases}
Exp использует экспоненциальное распределение, Tri – треугольное. C – число каналов, Q – число мест в очереди.
Распределение, число каналов и вместимость задай параметрами модели для каждого эксперимента.
Оба исходных проекта 1.3 используй как образцы для одного параметризованного ALP. Покажи три отдельные линии обслуживания с собственными блоками Delay и общей очередью. При двух каналах третий не принимает заявки. Обе базовые конфигурации дают семь состояний.
Вариации вместимости очереди для поиска требуемого уровня отказов выполняй в тех же ALP дополнительными экспериментами или варьированием параметра.
Прогони обязательные эксперименты из трёх итоговых моделей и назови их в отчёте. Измерения и параметры прогона положи в «Комплект/Проверка».
Рабочие ALP для отдельных прогонов оставляй вне «Комплекта». При повторе учти прежние измерения, если их параметры совпадают с итоговой моделью."""


def validate_experiments(lab, part, model_path, model):
    simulations = []
    variations = []
    optimizations = 0
    for experiment in children(child(model, "Experiments")):
        name = field(experiment, "Name")
        if not name:
            continue
        if experiment.tagName == "SimulationExperiment":
            simulations.append(name)
        elif experiment.tagName == "ParamVariationExperiment":
            variations.append(experiment)
        elif experiment.tagName == "OptimizationExperiment":
            optimizations += 1
    missing = [name for name in EXPERIMENTS.get(part, ()) if simulations.count(name) != 1]
    problem = ""
    if missing:
        problem = f"нужны отдельные эксперименты без дублей: {', '.join(missing)}"
    elif not simulations:
        problem = "нужен запускаемый эксперимент симуляции"
    elif part == "3.2" and (not variations or len(variations) < 2 and len(simulations) < 3):
        problem = "нужны варьирование интенсивности и эксперименты для сравнения правил маршрутизации"
    elif part in REPLICATIONS:
        minimum = REPLICATIONS[part]
        options = [child(experiment, "ReplicationsProperties") for experiment in variations]
        without = any(field(option, "UseReplication") == "false" for option in options)
        counts = [
            field(option, "MinimumReplication" if field(option, "FixedReplicationsNumber") == "false"
                  else "ReplicationPerIteration")
            for option in options if field(option, "UseReplication") == "true"
        ]
        if not without or not any(count.isdecimal() and int(count) >= minimum for count in counts):
            problem = f"нужны два варьирования: без репликаций и от {minimum} репликаций на точку"
        elif part == "3.3" and optimizations < 2:
            problem = "нужны два эксперимента оптимизации для разных разбросов спроса"
    if problem:
        raise EarlyDeliveryError(part, f"ЛР{lab} · {part} в {model_path.name} {problem}.")
    if part=="1.3":
        main=next((node for node in children(child(model,"ActiveObjectClasses"),"ActiveObjectClass")
                   if field(node,"Name")=="Main"),None)
        channels={field(node,"Name") for node in children(child(main,"EmbeddedObjects"),"EmbeddedObject")
                  if field(node,"ActiveObjectClass/ClassName") in {"Delay","Service"}
                  and field(node,"PresentationFlag")!="false"}
        connections=children(child(main,"Connectors"),"Connector")
        enters={field(node,"TargetEmbeddedObjectReference/ItemName") for node in connections}
        leaves={field(node,"SourceEmbeddedObjectReference/ItemName") for node in connections}
        if len(channels & enters & leaves)<3:
            raise EarlyDeliveryError(part,"ЛР1 · 1.3 нужны три подключённых блока обслуживания с отдельными ветками.")


def validate_models(directory, lab, task=None):
    directory = Path(directory)
    roots = [directory / task] if task else [directory]
    projects = sorted(
        path for root in roots for path in root.rglob("*")
        if path.is_file() and path.suffix.casefold() == ".alp"
    )
    models = {}
    parts = (task,) if task else PARTS[lab]
    for part in parts:
        candidates = [path for path in projects if path.parent == directory / part]
        if len(candidates) != 1:
            found = ", ".join(path.name for path in candidates) or "нет файлов"
            raise EarlyDeliveryError(part, f"ЛР{lab} · {part} нужен один ALP со всеми экспериментами. Найдено: {found}.")

        model_path = candidates[0]
        _, model = load(model_path)
        validate_experiments(lab, part, model_path, model)
        models[part] = model_path

    extras = [path.relative_to(directory).as_posix() for path in projects if path not in models.values()]
    if extras:
        raise ValueError(f"ЛР{lab} · перенесите рабочие ALP из «Комплекта»: " + ", ".join(extras))
    return {part: str(path) for part, path in models.items()}
