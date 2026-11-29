"""Fill the mathematical parts of the Lab 3 template from assignment data."""

import re
from decimal import Decimal
from statistics import NormalDist

from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt
from docx.text.paragraph import Paragraph


def _condition(plan, index):
    tasks=plan.get("tasks",[])
    if index>=len(tasks):
        return ""
    return (tasks[index].get("variant_data") or {}).get("text","")


def inventory_inputs(plan):
    """Get demand, deviations and prices from the official variant row."""
    condition=_condition(plan,2)
    names=("N","σ","C1","C2","C3","σ1")
    values=dict(re.findall(r"(N|σ1?|C[123])\s*=\s*(\d+(?:[,.]\d+)?)",condition))
    if all(name in values for name in names):
        return {name:Decimal(values[name].replace(",", ".")) for name in names}
    return None


def order_inputs(plan):
    """Get the three order outcome probabilities and the period size."""
    if str(plan.get("variant"))!="2":
        return None
    condition=_condition(plan,0)
    probabilities=dict(re.findall(r"[РP]([123])\b.*?равна\s*(\d+[,.]\d+)",condition,re.S))
    count=re.search(r"\bN\s*(?:=|равно)\s*(\d+)",condition)
    if len(probabilities)==3 and count:
        values=tuple(Decimal(probabilities[str(i)].replace(",", ".")) for i in range(1,4))
        if all(0<=p<=1 for p in values) and sum(values)==1:
            return int(count[1]),*values
    return None


def lottery_inputs(plan):
    if str(plan.get("variant"))!="3":
        return None
    condition=_condition(plan,0)
    outcomes=re.findall(
        r"[РP][123]\s+выигрыша.*?(\d+)\s+(тыс\.\s+)?руб\.\s*равна\s*(\d+[,.]\d+)",
        condition,re.I | re.S)
    tickets=re.search(r"купил\s+(\d+)\s+лотерейн",condition)
    if len(outcomes)!=3 or not tickets:
        return None
    prizes=tuple(int(amount)*(1000 if thousands else 1) for amount,thousands,_ in outcomes)
    probabilities=tuple(Decimal(prob.replace(",",".")) for _,_,prob in outcomes)
    if all(0<=prob<=1 for prob in probabilities) and sum(probabilities)<=1:
        return int(tickets[1]),prizes,probabilities
    return None


def _number(value, digits=None):
    if digits is not None:
        return f"{value:.{digits}f}".replace(".",",").replace("-","−")
    return format(Decimal(value).normalize(),"f").replace(".",",").replace("-","−")


def _run(text):
    run=OxmlElement("m:r")
    token=OxmlElement("m:t")
    token.set(qn("xml:space"),"preserve")
    token.text=text
    run.append(token)
    return run


def _compound(tag, **parts):
    node=OxmlElement(f"m:{tag}")
    for label,value in parts.items():
        part=OxmlElement(f"m:{label}")
        part.append(_run(value) if isinstance(value,str) else value)
        node.append(part)
    return node


def _sub(label, value):
    return _compound("sSub",e=label,sub=value)


def _sup(label, value):
    return _compound("sSup",e=label,sup=value)


def _math(paragraph, *components):
    # Replace the contents of an original formula slot, keeping its paragraph style.
    paragraph.clear()
    group=OxmlElement("m:oMathPara")
    settings=OxmlElement("m:oMathParaPr")
    alignment=OxmlElement("m:jc")
    alignment.set(qn("m:val"),"center")
    settings.append(alignment)
    group.append(settings)
    equation=OxmlElement("m:oMath")
    for component in components:
        equation.append(_run(component) if isinstance(component,str) else component)
    group.append(equation)
    paragraph._p.append(group)
    paragraph.alignment=WD_ALIGN_PARAGRAPH.CENTER
    formatting=paragraph.paragraph_format
    formatting.left_indent=formatting.first_line_indent=Pt(0)
    formatting.space_after=Pt(4)
    formatting.keep_together=True


def _write_text(paragraph, text):
    if paragraph.runs:
        paragraph.runs[0].text=text
        for run in paragraph.runs[1:]:
            run.text=""
    else:
        paragraph.add_run(text)


def _orders(paragraphs, inputs):
    count,late,on_time,failed=inputs
    p=late+on_time
    _write_text(paragraphs[64],f"Индикатор I равен 1, если заказ выполнен с задержкой или в срок, "
                f"и 0 при отказе. При независимых исходах число выполненных заказов X за {count} "
                "испытаний имеет биномиальное распределение.")
    _math(paragraphs[65],"E[X] = N·p = ",f"{count}·{_number(p,2)} = {_number(count*p)}")
    _math(paragraphs[66],"Var(X) = N·p·(1 − p) = ",
          f"{count}·{_number(p,2)}·{_number(failed,2)} = {_number(count*p*failed)}")
    _write_text(paragraphs[91],"Границы интервалов получаем суммированием вероятностей исходов.")
    _math(paragraphs[92],_sub("L","i")," = ",_sub("P","1")," + … + ",_sub("P","i"))
    _math(paragraphs[94],_sub("L","1")," = ",_sub("P","1"),f" = {_number(late,2)}")
    _math(paragraphs[95],_sub("L","2")," = ",_sub("P","1")," + ",_sub("P","2"),
          f" = {_number(late,2)} + {_number(on_time,2)} = {_number(p,2)}")
    _math(paragraphs[96],_sub("L","3")," = ",_sub("L","2")," + ",_sub("P","3"),
          f" = {_number(p,2)} + {_number(failed,2)} = 1")
    _write_text(paragraphs[98],"Равномерная случайная величина U принимает значения от 0 до 1. "
                "Каждому интервалу соответствует один исход.")


def _lottery(paragraphs, inputs):
    count,prizes,probabilities=inputs
    complement=1-sum(probabilities)
    _write_text(paragraphs[64],"Четвёртый исход — билет без выигрыша. Его вероятность дополняет "
                "сумму вероятностей выигрышей до единицы.")
    _math(paragraphs[65],_sub("P","4")," = 1 − ",_sub("P","1")," − ",_sub("P","2")," − ",_sub("P","3"),
          f" = {_number(complement,2)}")
    _write_text(paragraphs[91],"Границы интервалов получаем суммированием вероятностей исходов.")
    _math(paragraphs[92],_sub("L","i")," = ",_sub("P","1")," + … + ",_sub("P","i"))
    cumulative=0
    for index,probability in enumerate((*probabilities,complement),1):
        cumulative+=probability
        if index==1:
            previous=[]
        else:
            previous=[_sub("L",str(index-1))," + "]
        _math(paragraphs[93+index],_sub("L",str(index))," = ",*previous,
              _sub("P",str(index)),f" = {_number(cumulative,2)}")
    mean=sum(price*prob for price,prob in zip(prizes,probabilities))
    _math(paragraphs[273],"E[X] = ",_sub("a","1"),"·",_sub("P","1")," + ",_sub("a","2"),
          "·",_sub("P","2")," + ",_sub("a","3"),"·",_sub("P","3"),f" = {_number(mean)}")
    _math(paragraphs[277],"E[S] = N·E[X] =",f" {count}·{_number(mean)} = {_number(count*mean)}")


def _inventory(paragraphs, values):
    demand,sigma,retail,cost,salvage,other=(values[key] for key in ("N","σ","C1","C2","C3","σ1"))
    if not (salvage<cost<retail and sigma>0 and other>0):
        return
    over=cost-salvage
    under=retail-cost
    alpha=under/(under+over)
    quantile=Decimal(str(NormalDist().inv_cdf(float(alpha))))
    _write_text(paragraphs[555],"Оптимальный выпуск определяем по квантилю нормального распределения спроса. "
                "Критический уровень зависит от издержек дефицита и избытка.")
    _math(paragraphs[556],_sub("Q","опт")," = N + σ·",_sub("z","α"))
    _write_text(paragraphs[558],f"Средний суточный спрос равен {_number(demand)} уп., "
                f"стандартное отклонение — {_number(sigma)} уп.")
    _write_text(paragraphs[559],"В аналитическом расчёте годовые потери равны ожидаемым суточным потерям, "
                "умноженным на 365. Суточные потери L зависят от выпуска Q и реализованного спроса D.")
    _math(paragraphs[560],"L(Q,D) = ",f"{_number(over)}·max(Q − D, 0) + {_number(under)}·max(D − Q, 0)")
    _math(paragraphs[564],_sub("c","д")," = ",_sub("C","1")," − ",_sub("C","2"),
          f" = {_number(retail)} − {_number(cost)} = {_number(under)}")
    _math(paragraphs[565],_sub("c","и")," = ",_sub("C","2")," − ",_sub("C","3"),
          f" = {_number(cost)} − {_number(salvage)} = {_number(over)}")
    _math(paragraphs[567],"α = ",_compound("f",num=_sub("c","д"),den="cд + cи")," = ",
          _compound("f",num=_number(under),den=f"{_number(under)} + {_number(over)}"),
          f" ≈ {_number(alpha,5)}")
    _math(paragraphs[568],_sub("z","α")," = ",_sup("Φ","−1"),"(α)",
          f" ≈ {_number(quantile,5)}")
    _math(paragraphs[569],_sub("Q","опт"),f" ≈ {_number(demand)} + {_number(sigma)}·({_number(quantile,5)})"
          f" ≈ {_number(demand+sigma*quantile,1)}")
    _write_text(paragraphs[571],"Полученное значение — аналитический ориентир в упаковках в сутки. "
                "Сравнение с результатами моделирования приведено в таблице 15.")
    _math(paragraphs[644],"N − 2σ",f" = {_number(demand-2*sigma)}")
    _math(paragraphs[645],"N + 2σ",f" = {_number(demand+2*sigma)}")
    _math(paragraphs[788],"N − 2",_sub("σ","1"),f" = {_number(demand-2*other)}",
          "          N + 2",_sub("σ","1"),f" = {_number(demand+2*other)}")
    _math(paragraphs[789],_sub("Q","опт"),f" ≈ {_number(demand)} + {_number(other)}·({_number(quantile,5)})"
          f" ≈ {_number(demand+other*quantile,1)}")


def render_equations(document, plan):
    """Restore native Word equations before the formatter removes template rows."""
    paragraphs={index:Paragraph(node,document) for index,node in
                enumerate(document.element.body.xpath(".//w:p"),1)}
    orders=order_inputs(plan)
    if orders:
        _orders(paragraphs,orders)
    lottery=lottery_inputs(plan)
    if lottery:
        _lottery(paragraphs,lottery)
    inventory=inventory_inputs(plan)
    if inventory:
        _inventory(paragraphs,inventory)
