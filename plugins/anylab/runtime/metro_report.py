"""Lay out Lab 4 reports using the bundled anonymized reference."""
import csv
from datetime import date
from io import BytesIO
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement
from docx.shared import Cm, Pt, RGBColor
from PIL import Image, ImageDraw, ImageFont

REPORT_TEMPLATES=Path(__file__).with_name("templates")/"reports"
GOALS={
    "4.1":"Построить имитационную модель пассажиропотока станции метро и исследовать зависимость максимальных очередей в двух вестибюлях от входной интенсивности.",
    "4.2":"Расширить модель станции торговым центром и оценить, как длительность покупок и интенсивность пассажиропотоков влияют на среднее время завершённых посещений.",
}
EXPERIMENTS={
    "ВарьированиеИнтенсивностиВход":(
        "Зависимость максимальных очередей от интенсивности входа", "Интенсивность",
        ("Очередь к турникетам 1","Очередь к турникетам 2","Очередь к кассе 1","Очередь к кассе 2"), None),
    "ВарьированиеВремявТЦ":(
        "Время в ТЦ при разной интенсивности входа с улицы", "Вход с улицы",
        ("Среднее время в ТЦ",), "Множитель"),
    "ВлияниеПотокаМетроНаТц":(
        "Время в ТЦ при изменении интенсивности выхода из метро", "Выход из метро",
        ("Среднее время в ТЦ",), None),
}


def title_page(config):
    document=Document(REPORT_TEMPLATES/"lab-6.docx")
    body=document.element.body
    title_end=next(p._p for p in document.paragraphs if "{{YEAR}}" in p.text)
    for node in tuple(title_end.itersiblings()):
        if node is not body.sectPr:
            body.remove(node)
    identity={"№6":f"№{config['lab']}","{{YEAR}}":str(date.today().year),"{{STUDENT}}":config["student"],
              "{{GROUP}}":config["group"],"{{TEACHER}}":config["teacher"] or "–",
              "{{VARIANT}}":config["variant"]}
    paragraphs=[*document.paragraphs,*(p for cell in document.tables[1].rows[0].cells for p in cell.paragraphs)]
    for paragraph in paragraphs:
        for marker,value in identity.items():
            if marker in paragraph.text:
                runs=paragraph.runs
                runs[0].text=paragraph.text.replace(marker,value)
                for run in runs[1:]:
                    run.text=""
    retained=set(body.xpath(".//a:blip/@r:embed"))
    for key,rel in list(document.part.rels.items()):
        if rel.reltype.endswith("/image") and key not in retained:
            document.part.drop_rel(key)
    for name,size in (("Normal",12),("Heading 1",16),("Heading 2",14),("Caption",11)):
        style=(document.styles[name] if name in document.styles else
               document.styles.add_style(name,WD_STYLE_TYPE.PARAGRAPH))
        style.font.name="Times New Roman"
        style.font.color.rgb=RGBColor(0,0,0)
        style.font.size=Pt(size)
        style.font.italic=False
        if name.startswith("Heading"):
            style.font.bold=True
            style.paragraph_format.keep_with_next=True
            style.paragraph_format.space_before=Pt(12)
            style.paragraph_format.space_after=Pt(6)
    return document


CHART_LABELS = {
    "Чел. в очереди": ("People in queue", "待ち人数"),
    "Среднее время, мин": ("Mean time, min", "平均時間（分）"),
    "чел/ч": ("people/h", "人/時"),
    "кор./мин": ("boxes/min", "箱/分"),
    "авт./ч": ("cars/h", "台/時"),
    "Коробок за прогон": ("Boxes per run", "1試行あたりの箱数"),
    "Автомобилей за прогон": ("Cars per run", "1試行あたりの車両数"),
    "Интенсивность": ("Arrival rate", "到着率"),
    "Спрос": ("Demand", "需要"),
    "Обработано": ("Processed", "処理済み"),
    "Обслужено": ("Served", "処理済み車両"),
    "Правило": ("Rule", "規則"),
    "Вход с улицы": ("Street arrivals", "地上からの流入"),
    "Выход из метро": ("Metro exits", "地下鉄からの流出"),
    "Множитель": ("Multiplier", "倍率"),
    "Среднее время в ТЦ": ("Mean time in mall", "商業施設の平均滞在時間"),
    **{f"Очередь к турникетам {i}": (f"Turnstile queue {i}", f"改札{i}の待ち列") for i in (1, 2)},
    **{f"Очередь к кассе {i}": (f"Ticket counter queue {i}", f"窓口{i}の待ち列") for i in (1, 2)},
}


def plot(rows, x_key, y_keys, group, *, x_unit="чел/ч", y_label=None, language="ru"):
    from studio_languages import image_font

    def label_for(value):
        labels=CHART_LABELS.get(value)
        return labels[0 if language=="en" else 1] if labels and language!="ru" else value

    series={}
    for row in rows:
        for column in y_keys:
            label=f"{label_for(group)} {row[group]:g}" if group else label_for(column)
            series.setdefault(label,[]).append((row[x_key],row[column]))
    all_x=sorted({x for points in series.values() for x,_ in points})
    low,high=all_x[0],all_x[-1]
    ymax=max(1,max(y for points in series.values() for _,y in points)*1.12)
    colors=("#126351","#944960","#2f5794","#874c22")
    image=Image.new("RGB",(1120,585),"white")
    draw=ImageDraw.Draw(image)
    font=image_font(language,23) if language=="ja" else ImageFont.truetype("arial.ttf",23)
    left,right,top,bottom=108,1070,55,392
    x_pixel=lambda value: left+(right-left)*((value-low)/(high-low) if high!=low else .5)
    y_pixel=lambda value: bottom-(bottom-top)*value/ymax
    for i in range(6):
        value=i*ymax/5
        y=y_pixel(value)
        draw.line((left,y,right,y),fill="#d5d5d5",width=2)
        draw.text((left-12,y),f"{value:.3g}",font=font,fill="black",anchor="rm")
    draw.line((left,top,left,bottom,right,bottom),fill="black",width=2)
    for value in all_x:
        draw.text((x_pixel(value),bottom+14),f"{value:g}",font=font,fill="black",anchor="mt")
    unit=y_label or ("Чел. в очереди" if x_key=="Интенсивность" else "Среднее время, мин")
    draw.text((left,18),label_for(unit),font=font,fill="black")
    axis=f"{label_for(x_key)}, {label_for(x_unit)}" if x_unit else label_for(x_key)
    draw.text(((left+right)/2,446),axis,font=font,fill="black",anchor="mt")
    for i,(label,points) in enumerate(series.items()):
        color=colors[i%len(colors)]
        values={}
        for x,y in points:
            values.setdefault(x,[]).append(y)
        pixels=[(x_pixel(x),y_pixel(sum(ys)/len(ys))) for x,ys in sorted(values.items())]
        if len(pixels)>1:
            draw.line(pixels,fill=color,width=4)
        for x,y in pixels:
            draw.ellipse((x-5,y-5,x+5,y+5),fill=color)
        x,y=left+480*(i%2),493+37*(i//2)
        draw.line((x,y+12,x+30,y+12),fill=color,width=4)
        draw.text((x+42,y),label,font=font,fill="black")
    data=BytesIO()
    image.save(data,"PNG")
    data.seek(0)
    return data


def metro_document(config, measurements, captures, text, shot_labels, user_photo=None):
    document=title_page(config)
    figures=tables=0

    def heading(number,title):
        document.add_heading(f"{number}. {title}",2)

    def paragraph(value):
        p=document.add_paragraph(value)
        p.alignment=WD_ALIGN_PARAGRAPH.JUSTIFY
        p.paragraph_format.first_line_indent=Cm(1.25)
        return p

    def figure(source, label):
        nonlocal figures
        figures+=1
        with Image.open(source) as image:
            w,h=image.size
        if isinstance(source,BytesIO):
            source.seek(0)
        p=document.add_paragraph()
        p.alignment=WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.keep_with_next=True
        p.add_run().add_picture(str(source) if isinstance(source,Path) else source,width=Cm(min(15.5,9*w/h)))
        caption=document.add_paragraph(f"Рисунок {figures} – {label}",style="Caption")
        caption.alignment=WD_ALIGN_PARAGRAPH.CENTER

    def experiment(name, location):
        nonlocal tables
        title,x_key,columns,group=EXPERIMENTS[name]
        with Path(location).open(encoding="utf-8-sig",newline="") as stream:
            reader=csv.DictReader(stream)
            header=reader.fieldnames
            rows=[{key:float(value) for key,value in row.items()} for row in reader]
        tables+=1
        caption=document.add_paragraph(f"Таблица {tables} – {title}",style="Caption")
        caption.paragraph_format.keep_with_next=True
        table=document.add_table(rows=1,cols=len(header),style="Table Grid")
        table.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
        for cell, label in zip(table.rows[0].cells,header):
            cell.paragraphs[0].add_run(label).bold=True
        for row in rows:
            for cell,key in zip(table.add_row().cells,header):
                cell.text=f"{row[key]:.5g}".replace(".",",")
        for row in table.rows:
            row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
            for cell in row.cells:
                for p in cell.paragraphs:
                    p.paragraph_format.space_after=Pt(3)
                    for run in p.runs:
                        run.font.size=Pt(9)
        paragraph(f"Число завершённых прогонов – {len(rows)}.")
        figure(plot(rows,x_key,columns,group,language=config.get("report_language","ru")),title)

    for number,(part,sheets) in enumerate(measurements.items(),1):
        title=document.add_heading(f"Задача №{number}",1)
        title.alignment=WD_ALIGN_PARAGRAPH.CENTER
        title.paragraph_format.page_break_before=True
        heading(1,"Цель задачи")
        paragraph(GOALS[part])
        heading(2,"Планировка станции метро" if part=="4.1" else "Планировка станции метро и торгового центра")
        figure(captures[part]["План"],"Двумерный план станции" if part=="4.1" else "Двумерный план станции и торгового центра")
        heading(3,"Разметка и движение пассажиров" if part=="4.1" else "Разметка и маршруты посетителей")
        paragraph(text["parts"][part]["method"])
        heading(4,"Пример запуска модели и ракурсы камер")
        for i,label in enumerate(shot_labels.get(part,[]),1):
            key=f"Ракурс {i}"
            if key in captures[part]:
                figure(captures[part][key],label)
        for section,(name,path) in enumerate(sheets.items(),5):
            heading(section,EXPERIMENTS[name][0])
            experiment(name,path)
        heading(5+len(sheets),"Вывод по задаче")
        paragraph(text["parts"][part]["findings"])
    document.add_heading("Общий вывод",1)
    paragraph(text["conclusion"])
    if config["notes"]:
        document.add_heading("Примечания",2)
        paragraph(config["notes"])
    if user_photo:
        document.add_heading("Приложение",2)
        figure(user_photo,"Дополнительное фото пользователя")
    return document


def render_pdf(document, output):
    """Render the same report content without a dependency on desktop Word."""
    import os
    from xml.sax.saxutils import escape
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Image as PdfImage, KeepTogether, PageBreak, Paragraph as PdfParagraph
    from reportlab.platypus import SimpleDocTemplate, Spacer, Table as PdfTable

    fonts=Path(os.environ.get("WINDIR","C:/Windows"))/"Fonts"
    pdfmetrics.registerFont(TTFont("AnyLabTimes",str(fonts/"times.ttf")))
    pdfmetrics.registerFont(TTFont("AnyLabTimesBold",str(fonts/"timesbd.ttf")))
    base=ParagraphStyle("body",fontName="AnyLabTimes",fontSize=12,leading=15,spaceAfter=7,
                        alignment=TA_JUSTIFY,firstLineIndent=1.25*cm)
    centered=ParagraphStyle("center",parent=base,alignment=TA_CENTER,firstLineIndent=0)
    heading=ParagraphStyle("heading",parent=base,fontName="AnyLabTimesBold",fontSize=14,
                           leading=17,spaceBefore=10,firstLineIndent=0,alignment=TA_LEFT,keepWithNext=True)
    task=ParagraphStyle("task",parent=heading,fontSize=16,leading=19,alignment=TA_CENTER)
    caption=ParagraphStyle("caption",parent=centered,fontSize=11,leading=13,spaceBefore=6)
    cell=ParagraphStyle("cell",parent=base,fontSize=9,leading=11,spaceAfter=0,
                        alignment=TA_LEFT,firstLineIndent=0)
    cell_header=ParagraphStyle("cell header",parent=cell,fontName="AnyLabTimesBold")
    width=A4[0]-4.5*cm

    def line(text, style):
        return PdfParagraph(escape(text).replace("\n","<br/>"),style)

    def images(node):
        for rel_id in node.xpath(".//a:blip/@r:embed"):
            yield document.part.related_parts[rel_id].blob

    identity=[c.text for c in document.tables[1].rows[0].cells]
    title=list(document.paragraphs)
    title_end=next(p for p in title if p.text.startswith("Москва"))
    logos=[]
    for blob in images(document.tables[0]._tbl):
        logo=PdfImage(BytesIO(blob))
        scale=min(2.7*cm/logo.imageWidth,2.7*cm/logo.imageHeight)
        logo.drawWidth=logo.imageWidth*scale
        logo.drawHeight=logo.imageHeight*scale
        logos.append(logo)
    report_subject=next(p.text for p in title if p.text.startswith("О выполнении лабораторной работы"))
    story=[*(line(p.text,centered) for p in title[:3]),Spacer(1,.65*cm),
           PdfTable([logos],colWidths=[width/len(logos)]*len(logos),style=[("ALIGN",(0,0),(-1,-1),"CENTER")]),
           Spacer(1,2.3*cm),line("ОТЧЕТ",task),
           line(report_subject,centered),Spacer(1,4.25*cm),
           PdfTable([[line(text,cell) for text in identity]],colWidths=[3*cm,5*cm],hAlign="RIGHT"),
           Spacer(1,4.9*cm),line(title_end.text,centered)]
    picture=None
    for node in title_end._p.itersiblings():
        tag=node.tag.rsplit("}",1)[-1]
        if tag=="tbl":
            table=Table(node,document)
            rows=[[line(c.text,cell_header if not i else cell) for c in row.cells] for i,row in enumerate(table.rows)]
            grid=[("GRID",(0,0),(-1,-1),.35,colors.black),("VALIGN",(0,0),(-1,-1),"TOP")]
            for i,row in enumerate(table.rows):
                for j,table_cell in enumerate(row.cells):
                    fill=table_cell._tc.xpath("./w:tcPr/w:shd/@w:fill")
                    if fill and len(fill[0])==6:
                        grid.append(("BACKGROUND",(j,i),(j,i),colors.HexColor("#"+fill[0])))
            story.append(PdfTable(rows,colWidths=[width/len(rows[0])]*len(rows[0]),repeatRows=1,
                                  style=grid))
        elif tag=="p":
            p=Paragraph(node,document)
            if p.paragraph_format.page_break_before:
                story.append(PageBreak())
            blob=next(images(node),None)
            if blob:
                picture=PdfImage(BytesIO(blob))
                scale=min(width/picture.imageWidth,9*cm/picture.imageHeight)
                picture.drawWidth=picture.imageWidth*scale
                picture.drawHeight=picture.imageHeight*scale
            elif picture is not None:
                items=[picture,line(p.text,caption)]
                if isinstance(story[-1],PdfParagraph) and story[-1].style is heading:
                    items.insert(0,story.pop())
                story.append(KeepTogether(items))
                picture=None
            elif p.text:
                style={"Heading 1":task if p.text.startswith(("Задача","Задание")) else heading,
                       "Heading 2":heading,"Caption":caption}.get(p.style.name,base)
                item=line(p.text,style)
                if p.text.startswith("Таблица "):
                    item.keepWithNext=True
                story.append(item)
    SimpleDocTemplate(str(output),pagesize=A4,leftMargin=3*cm,rightMargin=1.5*cm,
                      topMargin=2*cm,bottomMargin=2*cm).build(story)
