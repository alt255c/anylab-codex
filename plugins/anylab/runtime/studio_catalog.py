"""Named scene combinations and small geometric parts for the workshop."""

PARTS = {
    "bolt": ("Болт", "#929EAB", "bolt"), "gear": ("Шестерня", "#B49A65", "gear"),
    "bearing": ("Подшипник", "#7E98B2", "ring"), "washer": ("Шайба", "#9DAAB4", "washer"),
    "knob": ("Ручка регулировки", "#6B4C9B", "gear"), "bearing_brass": ("Латунное кольцо", "#B38645", "ring"),
    "battery": ("Батарейка", "#C69A50", "battery"), "bottle": ("Флакон", "#5D9BAA", "bottle"),
    "jar": ("Баночка", "#A05A76", "bottle"), "soap": ("Брусок мыла", "#B8A4D0", "bar"),
    "ingot": ("Металлический слиток", "#C5A056", "bar"), "tile": ("Керамическая плитка", "#76A88F", "tile"),
    "domino": ("Домино", "#333F51", "tile"), "dice": ("Игральный кубик", "#D2D8D9", "cube"),
    "tea": ("Пачка чая", "#79924F", "cube"), "cookie": ("Печенье", "#C28B4F", "disc"),
    "token": ("Жетон", "#D2A14B", "disc"), "puck": ("Шайба хоккейная", "#494D53", "disc"),
}

COMPOSITIONS = {
    "5": {
        "standard": {"label":"Обычная", "template":"classic", "component":"blue_sleeve",
                     "layout":"extended_offset", "addons":[]},
        "luxury": {"label":"Luxury · кирпичи", "template":"retro_factory", "component":"brick",
                   "layout":"smooth_s", "addons":["wall","show_sign","display","lights"], "sign":"LUXURY BRICKS",
                   "colors":{"ordinary":"#A97040","fragile":"#842E42","manual":"#264E65","tape":"#CCAA61"}},
        "vkusvill": {"label":"ВкусВилл", "template":"smart_factory", "component":"coffee",
                     "layout":"extended_offset", "addons":["wall","show_sign","display","storage","staff_caps"],
                     "sign":"ВкусВилл", "colors":{"ordinary":"#31855C","fragile":"#A7CC70","manual":"#1E5142",
                                                "sheet":"#DDECC6","tape":"#E8D282"}},
    },
    "6": {
        "city": {"label":"Городская АЗС", "template":"graphite", "addons":["shop","parking","lighting","price_board"]},
        "eco": {"label":"Лесная АЗС", "template":"teal", "addons":["rest","planters","fir_trees","garden","bike_rack"]},
        "roadside": {"label":"Трассовая АЗС и кафе", "template":"sand",
                     "addons":["rest","shop","coffee","parking","patio","lighting","charger"]},
    },
}
