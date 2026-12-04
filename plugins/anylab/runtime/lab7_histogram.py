"""Native AnyLogic histograms and their verified report captures."""
import csv
from math import isclose
from pathlib import Path
from tempfile import TemporaryDirectory

from bridge.anylogic import put
from capture_figures import capture_figure, validate_capture_figure
from models import child, load
from projects import copy_atomic

BINS = 20
BACKGROUND = (237, 247, 247)
BAR = (18, 106, 112)
ORIGINAL = "Гистограмма – окно AnyLogic.png"
FIGURE = "Гистограмма отклика.png"
DATA = "Интервалы гистограммы AnyLogic.csv"


def _color(rgb):
    return str(-16777216 + sum(channel << shift for channel,shift in zip(rgb,(16,8,0))))


def install(editor, owner, presentation, x, y, width, height, data_name, caption, *, capture=False):
    from lab7 import BASE
    _, proto=load(BASE/"templates/models/3.1/1/Model.alp")
    main=child(proto,"ActiveObjectClasses/ActiveObjectClass")
    analysis=child(owner,"AnalysisData")
    if analysis is None:
        analysis=owner.appendChild(editor.doc.createElement("AnalysisData"))
    points=editor.clone(main.getElementsByTagName("HistogramData")[0],data_name)
    for key,value in {"X":"32","Y":"-172","PresentationFlag":"false","ShowLabel":"false","AutoUpdate":"false",
                      "NumberOfIntervals":str(BINS),"InitialIntervalSize":"0.5",
                      "CalculateCDF":"false","CalculatePercentiles":"false"}.items():
        put(points,key,value)
    analysis.appendChild(points)

    chart=editor.clone(main.getElementsByTagName("Histogram")[0],"гистограмма7")
    for key,value in {"X":x,"Y":y,"Width":width,"Height":height,"ShowCDF":"false","ShowMean":"true",
                      "BackgroundColor":_color(BACKGROUND) if capture else "-1",
                      "BorderColor":"-4535348","DrawMode":"SHAPE_DRAW_2D"}.items():
        put(chart,key,str(value))
    area=child(chart,"ChartArea")
    for key,value in {"XOffset":79,"YOffset":27,"Width":width-118,"Height":height-98}.items():
        put(area,key,str(value))
    put(child(chart,"Legend"),"Size","37")
    item=child(chart,"HistogramDataExpression")
    put(item,"Expression",data_name)
    put(item,"Title",caption)
    put(item,"ColorPDF",_color(BAR))
    put(item,"ColorMean",_color((173,76,30)))
    presentation.appendChild(chart)


def metric_fields():
    native={"hist_n":"гистДанные7.count()", "hist_min":"гистДанные7.getXMin()",
            "hist_width":"гистДанные7.getIntervalWidth()", "hist_mean":"гистДанные7.mean()"}
    native.update({f"hist_{i}":f"гистДанные7.getPDF({i})" for i in range(BINS)})
    return {key:f"(root.номерРежима==0 ? root.{value} : 0)" for key,value in native.items()}


def capture(source,evidence,baseline):
    from PIL import Image

    with Image.open(source) as opened:
        image=opened.convert("RGB")
    pixels=image.load()
    # Use the chart's own background color to locate it in the native window.
    bounds=_region(image,BACKGROUND)
    bars=_region(image,BAR)
    if not bounds or not bars or bounds[2]-bounds[0]<330 or bounds[3]-bounds[1]<180:
        raise ValueError("ЛР7 · на снимке завершённого прогона не видна гистограмма AnyLogic")
    if not (bounds[0]<bars[0]<bars[2]<bounds[2] and bounds[1]<bars[1]<bars[3]<bounds[3]):
        raise ValueError("ЛР7 · снимок гистограммы обрезан")
    if pixels[bounds[0]+3,bounds[1]+3]!=BACKGROUND:
        raise ValueError("ЛР7 · не найдена область гистограммы AnyLogic")

    size=int(float(baseline["hist_n"]))
    counts=[round(float(baseline[f"hist_{i}"])*size) for i in range(BINS)]
    if (size<=0 or size!=float(baseline["r2"]) or sum(counts)!=size
            or not isclose(float(baseline["hist_mean"]),float(baseline["r5"]),rel_tol=1e-10)):
        raise ValueError("ЛР7 · число наблюдений гистограммы или её среднее расходится с базовым прогоном")
    start,step=map(float,(baseline["hist_min"],baseline["hist_width"]))
    if step<=0:
        raise ValueError("ЛР7 · пустая шкала гистограммы")

    original=evidence/ORIGINAL
    copy_atomic(source,original)
    sidecar=source.with_name(source.name+".capture.json")
    copy_atomic(sidecar,original.with_name(original.name+".capture.json"))
    figure=evidence/FIGURE
    with TemporaryDirectory(prefix="anylab7-hist-") as work:
        target=Path(work)/FIGURE
        capture_figure([{"path":str(original),"box":list(bounds)}],target)
        copy_atomic(target,figure)
        proof=target.with_name(target.name+".figure.json")
        copy_atomic(proof,figure.with_name(proof.name))
    validate_capture_figure(figure)
    with (evidence/DATA).open("w",encoding="utf-8-sig",newline="") as stream:
        writer=csv.writer(stream)
        writer.writerow(("Нижняя граница, мин","Верхняя граница, мин","Число заявок","Доля"))
        for i,count in enumerate(counts):
            writer.writerow((format(start+i*step,".12g"),format(start+(i+1)*step,".12g"),count,count/size))


def _region(image,color):
    from PIL import Image,ImageChops
    difference=ImageChops.difference(image,Image.new("RGB",image.size,color))
    red,green,blue=difference.split()
    mask=ImageChops.lighter(ImageChops.lighter(red,green),blue).point(lambda value:0 if value else 255)
    return mask.getbbox()
