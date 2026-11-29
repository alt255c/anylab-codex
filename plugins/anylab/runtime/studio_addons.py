"""Workshop add-on groups and shared UI/API field definitions."""

import re


GROUPS = {
    "4": {"Навигация": ["sign", "guides"], "Отделка станции": ["walls"], "Торговый центр · 4.2": ["zones", "glass"]},
    "5": {"Цех и оформление": ["wall", "show_sign", "lights"], "Конвейер": ["transfer"],
          "Рабочие зоны": ["cabinet", "display", "storage", "inspection", "bins", "lockers", "staff_caps"],
          "Безопасность": ["safety", "beacons", "guard"]},
    "6": {"Павильон и кафе": ["shop", "coffee", "patio"], "Навигация и свет": ["show_sign", "price_board", "lighting"],
          "Озеленение и отдых": ["rest", "planters", "fir_trees", "garden", "waste"],
          "Парковка и сервис": ["parking", "accessible", "bike_rack", "charger", "service"]},
}


def color(value, label="Цвет"):
    return {"type": "color", "label": label, "default": "#" + value}


def integer(label, default, minimum, maximum):
    return {"type": "integer", "label": label, "default": default, "min": minimum, "max": maximum}


def string(label, default=""):
    return {"type": "text", "label": label, "default": default, "max": 50}


def sign(value):
    return {"text": string("Текст вывески"), "color": color(value, "Цвет текста"),
            "size": integer("Размер текста", 22, 10, 32)}


FIELDS = {
    "4": {
        "sign": sign("273846"),
        "guides": {"gate": string("Надпись у досмотра", "ДОСМОТР"),
                   "entry": string("Надпись у турникетов", "ТУРНИКЕТЫ"), "color": color("273846", "Цвет текста")},
        "walls": {"color": color("668F95", "Цвет стен"), "height": integer("Высота стен", 30, 20, 45)},
        "zones": {"color": color("ECE3D1", "Цвет пола")},
        "glass": {"color": color("83AEB6", "Оттенок стекла"),
                  "opacity": integer("Непрозрачность, %", 57, 15, 95)},
    },
    "5": {
        "wall": {"color": color("A75843", "Цвет кирпича")},
        "show_sign": {**sign("65492E"), "size": integer("Размер текста", 13, 10, 24)},
        "transfer": {"speed": integer("Скорость поворота, °/с", 90, 30, 180)},
        "safety": {"color": color("E7BB5C"), "count": integer("Количество полос", 8, 3, 8)},
        "cabinet": {"color": color("365A62", "Цвет корпуса")},
        "beacons": {"color": color("E8AE50", "Цвет сигнала"), "count": integer("Количество тумб", 2, 1, 2)},
        "display": {"color": color("50775F", "Цвет основания")},
        "storage": {"color": color("596D65"), "count": integer("Количество стеллажей", 3, 1, 3)},
        "lights": {"color": color("F1DBA4", "Оттенок светильников"), "count": integer("Количество светильников", 3, 1, 3)},
        "staff_caps": {"color": color("397F58", "Цвет формы")},
        "inspection": {"color": color("587084", "Цвет основания")},
        "bins": {"color": color("5D884B"), "count": integer("Количество контейнеров", 3, 1, 3)},
        "lockers": {"color": color("476368"), "count": integer("Количество шкафчиков", 3, 1, 3)},
        "guard": {"color": color("B28744"), "count": integer("Количество стоек", 4, 1, 4)},
    },
    "6": {
        "rest": {"color": color("BB996C", "Цвет сидений"), "count": integer("Количество лавок", 2, 1, 2)},
        "shop": {"color": color("385B52", "Цвет корпусов"), "count": integer("Количество витрин", 3, 1, 3)},
        "parking": {"color": color("E4E2C9", "Цвет разметки"), "count": integer("Количество мест", 4, 1, 4)},
        "planters": {"color": color("826A55", "Цвет кашпо"), "count": integer("Количество кашпо", 3, 1, 3)},
        "coffee": {"color": color("43645B", "Цвет стойки")},
        "show_sign": sign("273846"),
        "fir_trees": {"color": color("664628", "Цвет стволов"), "count": integer("Количество ёлок", 5, 1, 5),
                      "scale": integer("Масштаб, %", 100, 60, 130)},
        "lighting": {"color": color("FAE3AB", "Оттенок фонарей"), "count": integer("Количество фонарей", 2, 1, 2)},
        "price_board": {"color": color("568E79", "Цвет табло")},
        "garden": {"color": color("527655"), "count": integer("Количество клумб", 3, 1, 3)},
        "bike_rack": {"color": color("718C8B"), "count": integer("Количество секций", 3, 1, 3)},
        "patio": {"color": color("BEA17B", "Цвет столов"), "count": integer("Количество столов", 3, 1, 3)},
        "charger": {"color": color("3A7C83", "Цвет корпуса")},
        "waste": {"color": color("618266"), "count": integer("Количество урн", 2, 1, 2)},
        "service": {"color": color("537D86", "Цвет корпуса")},
        "accessible": {"color": color("75ACE0", "Цвет разметки")},
    },
}


def normalize(lab, overrides, enabled):
    if not isinstance(overrides, dict) or set(overrides) - FIELDS.get(lab, {}).keys():
        raise ValueError("Неизвестное дополнение")
    result = {}
    for addon, values in overrides.items():
        fields = FIELDS[lab][addon]
        if not isinstance(values, dict) or set(values) - fields.keys():
            raise ValueError("Неизвестная настройка дополнения")
        for key, value in values.items():
            spec = fields[key]
            kind = spec["type"]
            valid = (
                isinstance(value, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", value) if kind == "color" else
                type(value) is int and spec["min"] <= value <= spec["max"] if kind == "integer" else
                isinstance(value, str) and len(value) <= spec["max"] and "]]>" not in value
                and (not value or value.isprintable())
            )
            if not valid:
                raise ValueError(f"Проверьте поле «{spec['label']}» в дополнении")
            if addon in enabled:
                result.setdefault(addon, {})[key] = value.upper() if kind == "color" else value
    return result
