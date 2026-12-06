"""Fill an original DOCX by position, keeping its Word layout objects."""
import hashlib
from pathlib import Path
import re

from docx import Document


def load_template(path):
    source = Path(path).resolve(strict=True)
    if source.suffix.lower() != ".docx":
        raise ValueError("Для сохранения исходной структуры нужен DOCX")
    data = source.read_bytes()
    return source, hashlib.sha256(data).hexdigest(), Document(source)


def fields(doc):
    # The order is stable for identical input bytes, including paragraphs within tables.
    text = {str(i): p for i, p in enumerate(doc.element.body.xpath(".//w:p"), 1)
            if any((n.text or "").strip() for n in p.xpath(".//w:t"))}
    images = {str(i): image for i,image in enumerate(doc.element.body.xpath(".//a:blip[@r:embed]"),1)}
    return text, images


def inspect_reference(template):
    source, digest, doc = load_template(template)
    text, images = fields(doc)
    paragraphs = [{"id": key, "text": "".join(t.text or "" for t in p.xpath(".//w:t")),
                   "runs": [t.text or "" for t in p.xpath(".//w:t")],
                   "in_table": bool(p.xpath("ancestor::w:tc")),
                   "style": next(iter(p.xpath("./w:pPr/w:pStyle/@w:val")), "Normal")}
                  for key,p in text.items()]
    figures=[]
    for key, image in images.items():
        drawing=next(iter(image.xpath("ancestor::w:drawing[1]")),None)
        layout=drawing.xpath(".//wp:extent") if drawing is not None else []
        name=drawing.xpath(".//wp:docPr/@name") if drawing is not None else []
        figures.append({"id":key,"name":name[0] if name else "",
                        "size_emu":dict(layout[0].attrib) if layout else {}})
    return {"template":str(source),"sha256":digest,"paragraphs":paragraphs,"images":figures}


def checked_mapping(nodes, updates, keep, kind):
    if not isinstance(updates,dict) or not isinstance(keep,list):
        raise ValueError(f"{kind}: укажите словарь замен и список сохраняемых идентификаторов")
    changed = set(updates)
    kept = set(keep)
    if changed & kept or (changed | kept) - nodes.keys():
        raise ValueError(f"{kind}: неверные или пересекающиеся идентификаторы")
    missing = nodes.keys() - changed - kept
    if missing:
        raise ValueError(f"{kind}: без решения остались поля {', '.join(sorted(missing,key=int))}")


def caption_runs(paragraph, value, nodes):
    """Keep the original Word sequence field between the caption's two text runs."""
    from docx.oxml.ns import qn

    match=re.fullmatch(r"(Рисунок|Таблица)\s+(\d+)(\s+[–—-]\s+.*)",value)
    if not match:
        return None
    label,number,description=match.groups()
    instruction=paragraph.xpath(".//w:instrText")
    if len(instruction)!=1 or not re.match(rf"\s*SEQ\s+{label}\b",instruction[0].text or ""):
        return None
    runs=list(paragraph.iter())
    position=runs.index(instruction[0])
    separator=next((i for i in range(position+1,len(runs))
                    if runs[i].get(qn("w:fldCharType"))=="separate"),None)
    end=next((i for i in range(position+1,len(runs))
              if runs[i].get(qn("w:fldCharType"))=="end"),None)
    if separator is None or end is None or separator>=end:
        return None
    prefix=next((node for node in nodes if runs.index(node)<position),None)
    counter=next((node for node in nodes if separator<runs.index(node)<end),None)
    suffix=next((node for node in nodes if runs.index(node)>end),None)
    if prefix is None or counter is None or suffix is None:
        return None
    text={prefix:label+" ",counter:number,suffix:description}
    return [text.get(node,"") for node in nodes]


def refill_reference(template, destination, values, *, format_document=None):
    from docx.oxml.ns import qn
    source, digest, doc = load_template(template)
    if values.get("sha256") != digest:
        raise ValueError("Шаблон изменился. Повторите разметку его полей.")
    text, images = fields(doc)
    replacements, assets = values.get("paragraphs",{}), values.get("images",{})
    checked_mapping(text,replacements,values.get("keep_paragraphs",[]),"Текст")
    checked_mapping(images,assets,values.get("keep_images",[]),"Снимки")
    for key,new in replacements.items():
        nodes = text[key].xpath(".//w:t")
        if isinstance(new,str):
            # Preserve the first original run properties. Use a list for mixed text styling.
            new = caption_runs(text[key],new,nodes) or [new] + [""] * (len(nodes)-1)
        if not isinstance(new,list) or len(new)!=len(nodes) or any(
                not isinstance(item,str) or "\n" in item or "\r" in item for item in new):
            raise ValueError(f"Абзац {key}: заполните {len(nodes)} текстовых полей или передайте строку")
        for node,val in zip(nodes,new):
            node.text = val
            if val != val.strip():
                node.set(qn("xml:space"),"preserve")
    for key,path in assets.items():
        source_image = str(Path(path).resolve(strict=True)) if isinstance(path,(str,Path)) else path
        rel,image = doc.part.get_or_add_image(source_image)
        images[key].set(qn("r:embed"),rel)
        drawing = images[key].xpath("ancestor::w:drawing[1]")
        if drawing:
            # Fit within the reference's box without changing the image's aspect ratio.
            extent = drawing[0].xpath(".//wp:extent")[0]
            width, height = int(extent.get("cx")), int(extent.get("cy"))
            ratio = image.px_width / image.px_height
            fitted_width = min(width, round(height * ratio))
            fitted_height = round(fitted_width / ratio)
            extent.set("cx",str(fitted_width))
            extent.set("cy",str(fitted_height))
            for shape_extent in drawing[0].xpath(".//a:xfrm/a:ext"):
                shape_extent.set("cx",str(fitted_width))
                shape_extent.set("cy",str(fitted_height))
    remaining=[]
    for paragraph in doc.element.body.xpath(".//w:p"):
        remaining.extend(re.findall(r"\{\{[^{}]+\}\}","".join(t.text or "" for t in paragraph.xpath(".//w:t"))))
    if remaining:
        raise ValueError("В отчёте остались незаполненные поля: "+", ".join(sorted(set(remaining))))
    if format_document:
        format_document(doc)
    # Keep cover/section/header relationships. Drop old embedded screenshots from body.
    references = {v for n in doc.element.iter() for k,v in n.attrib.items()
                  if k.startswith("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}")}
    for rel in list(doc.part.rels.values()):
        if rel.reltype.rsplit("/",1)[-1]=="image" and rel.rId not in references:
            del doc.part.rels[rel.rId]
    dest = Path(destination).resolve()
    if dest.suffix.lower() != ".docx":
        raise ValueError("Нужен выходной DOCX")
    dest.parent.mkdir(parents=True,exist_ok=True)
    with dest.open("xb") as stream:
        from report_typography import normalize_dashes
        normalize_dashes(doc)
        doc.save(stream)
    return {"report":str(dest),"template":str(source),"template_sha256":digest,
            "updated_paragraphs":len(replacements),"updated_images":len(assets)}
