"""Apply the report's punctuation convention while preserving Word runs."""

from docx.oxml.ns import qn


def normalize_dashes(document):
    changed = False
    for part in document.part.package.parts:
        element = getattr(part, "element", None)
        if element is None:
            continue
        for node in element.iter(qn("w:t"), qn("m:t")):
            if node.text and "—" in node.text:
                node.text = node.text.replace("—", "–")
                changed = True
    return changed
