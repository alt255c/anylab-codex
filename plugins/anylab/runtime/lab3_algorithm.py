"""Draw the probability sampling algorithm used in the Lab 3 theory section."""

from decimal import Decimal
from io import BytesIO
from itertools import accumulate
from pathlib import Path
import os

from PIL import Image, ImageDraw, ImageFont

from lab3_equations import order_inputs, lottery_inputs


def _font(size):
    paths = (
        Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "times.ttf",
        Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "arial.ttf",
        Path("/System/Library/Fonts/Supplemental/Times New Roman.ttf"),
        Path("/usr/share/fonts/truetype/liberation2/LiberationSerif-Regular.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"),
    )
    for path in paths:
        if path.is_file():
            font = ImageFont.truetype(str(path), size)
            missing = bytes(font.getmask("\U0010FFFF"))
            if all(bytes(font.getmask(letter)) != missing for letter in "U~СзйАвБнТ<"):
                return font
    raise RuntimeError("Для схемы ЛР3 нужен шрифт с кириллицей: Times New Roman, Arial, Liberation Serif или DejaVu Serif.")


def render_algorithm(plan):
    orders = order_inputs(plan)
    lottery = lottery_inputs(plan)
    if orders:
        probabilities = orders[1:]
        outcomes = ("С задержкой", "В срок", "Отказ")
    elif lottery:
        probabilities = lottery[2]
        outcomes = ("Автомобиль", "Техника", "Аксессуары", "Без выигрыша")
    else:
        return None

    limits = list(accumulate(Decimal(str(p)) for p in probabilities))[:len(outcomes)-1]
    width, gap = 640, 160
    image = Image.new("RGB", (width, 280 + gap * len(limits)), "white")
    draw = ImageDraw.Draw(image)
    font, label = _font(31), _font(25)

    def arrow(start, end):
        draw.line((start, end), fill="black", width=3)
        x, y = end
        tail = ((x-12,y-7),(x-12,y+7)) if start[0]!=x else ((x-7,y-12),(x+7,y-12))
        draw.polygon((end,*tail), fill="black")

    def box(x, y, text):
        draw.rectangle((x-100,y-30,x+100,y+30),outline="black",width=3)
        fitted = font if draw.textlength(text,font=font)<=176 else label
        draw.text((x,y),text,anchor="mm",font=fitted,fill="black")

    x, outcome = 180, 520
    box(x, 46, "U ~ U(0; 1)")
    for index, cutoff in enumerate(limits):
        y = 160 + gap * index
        draw.polygon(((x,y-50),(x+120,y),(x,y+50),(x-120,y)), outline="black", width=3)
        value = format(cutoff, ".2f").replace(".", ",")
        draw.text((x,y),f"U < {value}",anchor="mm",font=font,fill="black")
        arrow((x+120,y),(outcome-100,y))
        draw.text((360,y-20),"да",anchor="mm",font=label,fill="black")
        box(outcome,y,outcomes[index])
        arrow((x,76 if index==0 else y-gap+50),(x,y-50))
        draw.text((x+34,y+76),"нет",anchor="mm",font=label,fill="black")
    final = 160 + gap * len(limits)
    arrow((x,final-gap+50),(x,final-30))
    box(x,final,outcomes[-1])
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    buffer.seek(0)
    return buffer
