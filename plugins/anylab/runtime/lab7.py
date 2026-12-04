"""Lab 7 variants, independent ALP projects and evidence-based reports."""
import csv
import json
from pathlib import Path
from math import factorial, isclose, isfinite
from tempfile import mkdtemp

from bridge.anylogic import put
import lab7_histogram
import lab7_study
from models import child, children, load

BASE = Path(__file__).resolve().parent
EXPERIMENT = "РежимыЛР7"
CONFIRM = "ТочностьЛР7"
CONFIRM_LONG = "РасширеннаяТочностьЛР7"
CONFIRM_DATA = "Контроль точности AnyLogic.csv"
METRICS = (
    "Поступило", "Потеряно", "Завершено", "Средняя очередь", "Ожидание, мин",
    "Время в системе, мин", "Обработка, мин", "Загрузка", "Принято",
    "Вероятность ожидания", "Переключения кванта", "Среднее число доступных серверов",
    "Готовность системы", "Отказы при входе", "Класс 1", "Класс 2", "Класс 3",
    "Ожидание класса 1", "Ожидание класса 2", "Ожидание класса 3", "Переключения сервера",
    "Среднее время переключения, мин", "Периоды недоступности", "Максимальная очередь",
    "Пропускная способность, заданий/мин", "Вероятность отказа при входе", "Дисперсия загрузки",
    "Доля простоя системы", "Простой на отказ, мин", "", "Передача запроса, мин", "Передача ответа, мин",
)
SERVER_METRICS = {32:"Загрузка",40:"Завершено",48:"Средняя обработка, мин",56:"Готовность",
                  64:"Отказы",72:"Среднее восстановление, мин",80:"Потери при отказе",88:"Наработка, мин",
                  96:"Занятость, мин",104:"Средняя очередь"}


def definitions():
    return json.loads((BASE/"data/lab7.json").read_text(encoding="utf-8"))


def cases(variant, seed):
    base=dict(rate=.8, servers=1, buffer=1000000, rule=0, quantum=.5, scale=1, mix=0,
              net=0, upper=5, threshold=5, mtbf=500, mttr=20, sw=.5)
    base.update({
        2:dict(rate=1.4,servers=2), 3:dict(rate=.9,buffer=3), 4:dict(mix=.375),
        5:dict(rate=.6,mix=.15), 6:dict(rate=.5,mix=.15), 7:dict(rate=2,servers=3),
        8:dict(rate=2.1,servers=3,buffer=20), 9:dict(rate=50,servers=2,scale=.8,net=.05),
        10:dict(rate=2,servers=2,scale=.8,buffer=20),
        11:dict(rate=1.8,servers=3,buffer=10), 12:dict(servers=2,buffer=1000000,rule=1),
    }.get(variant,{}))
    result=[]
    def add(label, *, repeat=0, **changes):
        result.append((label,(seed+repeat)%2147483648,{**base,**changes}))
    def sweep(key, title, values, **changes):
        for value in values:
            add(f"{title} = {value}",**{key:value,**changes})
    add("Основной режим")
    if variant==2: sweep("servers","Процессоры",(1,2,3,4))
    if variant==3: sweep("buffer","Места в буфере",(0,1,3,5,10))
    if variant==4:
        for value in (.1,.2,.3,.4):
            add(f"Высокий приоритет λ = {value}",rate=value+.5,mix=value/(value+.5))
    if variant==5:
        sweep("rate","Интенсивность",(.4,.6,.7,.8))
        add("Процессор быстрее в 1,25 раза",scale=.8)
        add("Доля длительных заданий 0,25",mix=.25)
    if variant==6:
        for rule,label in enumerate(("FIFO","SJF","Приоритет","Round Robin")): add(label,rule=rule)
        sweep("quantum","Квант RR",(.1,.25,.5,1,2),rule=3)
    if variant==7:
        for i in range(1,5): add(f"Повтор {i+1}",repeat=i)
        sweep("servers","Процессоры",(1,2,3,4,5))
    if variant==8:
        labels=("Случайный","Round Robin","Наименьшая загрузка","Наименьшая очередь")
        for mix,kind in ((0,"одинаковые"),(1,"разные")):
            for rule,label in enumerate(labels): add(f"{label} · {kind}",rule=rule,mix=mix)
        for rate in (1.5,2.1,2.4,2.7):
            for rule,label in enumerate(labels): add(f"{label} · λ = {rate}",rate=rate,rule=rule)
    if variant==9:
        sweep("net","Задержка",(.01,.05,.1,.25)); sweep("servers","Серверы",(1,2,3,4))
        add("Ограниченный буфер · 20 мест",buffer=20)
    if variant==10:
        add("Без масштабирования",upper=2)
        sweep("threshold","Порог включения",(3,5,8,10))
        sweep("upper","Максимум ВМ",(2,3,5,8))
        sweep("rate","Интенсивность",(1.5,2,2.5,3.5))
    if variant==11:
        sweep("mtbf","MTBF",(200,500,1000,2000)); sweep("mttr","MTTR",(5,20,50,100))
        sweep("servers","Серверы",(1,2,3))
    if variant==12:
        add("Без резерва",servers=0,sw=0); add("Холодный резерв",rule=0); add("Горячий резерв",rule=1)
        for rule in (0,1):
            label="холодный" if rule==0 else "горячий"
            sweep("servers",f"Резервы · {label}",(0,1,2,3),rule=rule)
            sweep("sw",f"Задержка · {label}",(0,.5,2,5),rule=rule)
    return result


def java_literal(text):
    return json.dumps(text,ensure_ascii=False)


def make_model(variant, path, seed=73, config=None):
    config=config or {}
    doc,model=load(BASE/"templates/models/1.1/1/Model.alp")
    main=children(child(model,"ActiveObjectClasses"),"ActiveObjectClass")[0]
    level=child(main,"Presentation/Level")
    scene=level.appendChild(doc.createElement("Presentation"))
    experiment=child(model,"Experiments/SimulationExperiment")
    text_proto=child(experiment,"Presentation/Text")
    from conveyor import LineEditor
    editor=LineEditor(doc,model,main)
    for tag in ("Outputs","Variables","Events","Functions","StatechartElements","DataSets","Datasets","Charts"):
        node=child(main,tag)
        if node is not None: main.removeChild(node)
    for node in list(children(scene)): scene.removeChild(node)
    put(model,"Name",f"Lab7V{variant:02}")
    put(model,"JavaPackageName",f"lab7v{variant:02}")
    editor.package=f"lab7v{variant:02}"
    put(main,"SceneBackgroundColor","-1")
    put(child(model,"Frame"),"Width","1370")
    put(child(model,"Frame"),"Height","850")
    put(child(experiment,"PresentationProperties"),"ExecutionMode","virtualTime")
    put(child(experiment,"PresentationProperties"),"Title",f"ЛР7 · вариант {variant}")
    put(child(experiment,"ModelTimeProperties"),"FinalTime","10000")
    put(experiment,"SeedValue",str(seed))
    _,prototype=load(BASE/"templates/models/6.1/1/Model.alp")
    proto_main=children(child(prototype,"ActiveObjectClasses"),"ActiveObjectClass")[0]
    def shape(proto,name,**fields):
        node=editor.clone(proto,name)
        for key,value in fields.items(): put(node,key,str(value))
        scene.appendChild(node)
        return node

    def label(name,text,x,y,size=16,code=""):
        node=shape(text_proto,name,X=x,Y=y,Text=text,TextCode=code,DrawMode="SHAPE_DRAW_2D",Color="-14272965")
        put(child(node,"Font"),"Size",str(size))

    definition=definitions()[str(variant)]
    label("heading7",f"ЛР7 · Вариант {variant}",32,24,23)
    from textwrap import fill
    label("subject7",fill(definition["title"],width=107),32,61,17)
    if config.get("student"):
        label("student7",f"{config['student']} · {config['group']}",32,83,13)
    from lab7_native_flow import install
    graph_code,summary_top=install(editor,proto_main,variant,label)
    label("interval7","Горизонт прогона 10 000 мин · прогрев 1 000 мин",32,summary_top,14)
    label("results7","Показатели текущего режима",32,summary_top+34,19)
    for i,index in enumerate((0,2,1,3,4,5,7,24)):
        label(f"metric7_{index}",METRICS[index],32+(i%2)*425,summary_top+69+(i//2)*30,15,
              java_literal(METRICS[index]+": ") + f'+ String.format(java.util.Locale.ROOT, "%.3f", lab7Result({index}))')
    lab7_histogram.install(editor,main,scene,835,summary_top+12,515,226,"гистДанные7","Время в системе, мин")
    put(child(model,"Frame"),"Height",str(max(850,summary_top+255)))
    runs=lab7_study.plan(variant,seed)
    confirmation=lab7_study.confirmation_plan(variant,seed,lab7_study.LONG_CONFIRMATION)
    arguments=["new Config7("+",".join(map(str,(run.seed,*run.params.values())))+")" for run in runs+confirmation]
    put(main,"AdditionalClassCode",(BASE/"lab7_engine.java").read_text(encoding="utf-8")+
        f"\nprivate static final int VARIANT7={variant};\nprivate final Config7[] cases7={{\n"
        +",\n".join("    "+argument for argument in arguments)+"\n};\n"+graph_code)
    put(main,"StartupCode","lab7StartModel();")
    _variation(editor,prototype,proto_main,runs)
    put(experiment,"BeforeSimulationRunCode","getEngine().setDefaultRandomGenerator(new java.util.Random(root.lab7Seed()));")
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(doc.toxml(encoding="utf-8"))


def _variation(editor, prototype, proto_main, runs):
    from bridge.anylogic import field
    doc, main = editor.doc, editor.main
    variables = main.appendChild(doc.createElement("Variables"))
    proto = next(v for v in children(child(proto_main,"Variables"),"Variable") if v.getAttribute("Class")=="Parameter")
    parameter = editor.clone(proto,"номерРежима")
    for key,value in {"X":"32","Y":"-110","ShowLabel":"false"}.items():
        put(parameter,key,value)
    put(child(parameter,"Properties"),"Type","int")
    put(child(parameter,"Properties/DefaultValue"),"Code","0")
    variables.appendChild(parameter)
    container=child(editor.model,"Experiments")
    experiment=editor.clone(child(prototype,"Experiments/ParamVariationExperiment"),EXPERIMENT)
    experiment.setAttribute("ActiveObjectClassId",field(main,"Id"))
    keep={"Id","Name","SeedValue","SelectionModeForSimultaneousEvents","VmArgs","CommandLineArguments",
          "AllowParallelEvaluations","UseFreeformParameters","NumberOfRuns","ModelTimeProperties",
          "PresentationProperties","ReplicationsProperties"}
    for node in list(children(experiment)):
        if node.tagName not in keep:
            experiment.removeChild(node)
    put(experiment,"AllowParallelEvaluations","false")
    put(experiment,"NumberOfRuns",str(len(runs)))
    put(experiment,"UseFreeformParameters","false")
    put(experiment,"BeforeSimulationRunCode","getEngine().setRealTimeMode(false); "
        "getEngine().setDefaultRandomGenerator(new java.util.Random(root.lab7Seed()));")
    put(experiment,"AfterSimulationRunCode","if(root.номерРежима==0) "
        "for(double response : root.lab7ResponseSamples()) итоги7.add(response);")
    put(child(experiment,"ModelTimeProperties"),"FinalTime","10000")
    put(child(experiment,"PresentationProperties"),"Title","ЛР7 · Исследовательские режимы")
    variation=experiment.appendChild(doc.createElement("RangeVariationParamValue"))
    put(variation,"Id",field(parameter,"Id"))
    put(variation,"Type","RANGE")
    for tag,value in {"From":"0","To":str(len(runs)-1),"Step":"1"}.items():
        node=variation.appendChild(doc.createElement(tag))
        node.setAttribute("Class","CodeValue")
        put(node,"Code",value)
    presentation=experiment.appendChild(doc.createElement("Presentation"))
    lab7_histogram.install(editor,experiment,presentation,65,58,900,480,"итоги7",
                           "Время в системе, мин · основной прогон после прогрева",capture=True)
    container.appendChild(experiment)
    for name,count in ((CONFIRM,lab7_study.CONFIRMATION),(CONFIRM_LONG,lab7_study.LONG_CONFIRMATION)):
        control=editor.clone(experiment,name)
        for tag in ("AnalysisData","Presentation","AfterSimulationRunCode"):
            control.removeChild(child(control,tag))
        put(control,"NumberOfRuns",str(count))
        control_range=child(control,"RangeVariationParamValue")
        put(control_range,"Id",field(parameter,"Id"))
        put(child(control_range,"From"),"Code",str(len(runs)))
        put(child(control_range,"To"),"Code",str(len(runs)+count-1))
        put(child(control,"PresentationProperties"),"Title",f"ЛР7 · Контроль точности · {count} прогонов")
        container.appendChild(control)


def columns(variant):
    common=[0,2,3,4,5,7,24]
    extra={1:[9],2:[32,33,34,35],3:[8,1,25],4:[14,15,17,18],5:[6,14,15,16,23],
           6:[10,6],7:[32,33,34,35,36,40,41,42,48,49,50,96,97,98],
           8:[1,32,33,34,26,104,105,106],9:[1,6,30,31,32,33,34,35],10:[1,11],
           11:[1,12,*[offset+i for offset in (56,64,72,80,88) for i in range(3)]],
           12:[1,11,12,20,21,22,27,28]}
    return list(dict.fromkeys(common+extra[variant]))


def metric_name(i):
    if i<len(METRICS): return METRICS[i]
    offset=next(offset for offset in reversed(SERVER_METRICS) if offset<=i)
    return f"{SERVER_METRICS[offset]} S{i-offset+1}"


def run_cases(path, variant, seed, evidence, work, note=lambda message: None):
    import anylab
    from projects import copy_atomic
    directory=Path(mkdtemp(prefix="прогон-",dir=work))
    runs=lab7_study.plan(variant,seed)
    indices=columns(variant)
    checks={
        "index":"номерРежима", "clock":"lab7Clock()", "arrived":"lab7Arrivals()", "exited":"lab7Exits()",
        "pml_arrived":"lab7PortArrivals()", "pml_exited":"lab7PortExits()",
        "remaining":"lab7InSystem()", "served_in":"lab7Starts()", "pml_served_in":"lab7PortEntries()",
        "queue_out":"lab7QueuedOut()", "pml_queue_out":"lab7PortPasses()",
        "last_arrival":"lab7LastArrival()", "last_completion":"lab7LastCompletion()",
    }
    fields={**checks,**{f"r{j}":f"lab7Result({j})" for j in indices}}

    def native(experiment,folder,expressions,chart=None):
        extra=["--capture-result",chart] if chart else []
        anylab.native(["run",path,"--experiment",experiment,"--out",folder,"--timeout",600,
                       "--until","finished","--close","--metrics",json.dumps(expressions),*extra],
                       result_path=folder/"result.json")
        metrics=folder/"metrics.csv"
        with metrics.open(encoding="utf-8",newline="") as stream:
            measured=list(csv.DictReader(stream))
        return metrics,measured

    chart=directory/"Гистограмма.png"
    measured_fields={**fields,**lab7_histogram.metric_fields()}
    metrics,measured=native(EXPERIMENT,directory/"run",measured_fields,chart)
    _validate_runs(variant,runs,measured,checks,measured_fields)
    lab7_histogram.capture(chart,evidence,measured[0])
    copy_atomic(metrics,evidence/"Протокол потока AnyLogic.csv")
    (evidence/"Схема и результаты AnyLogic.png").unlink(missing_ok=True)
    _,_,target,half,needed=lab7_study.precision(runs,measured)
    control_file=evidence/CONFIRM_DATA
    control_plan=[]
    control_rows=[]
    if needed and half>target:
        count=lab7_study.CONFIRMATION if needed<=lab7_study.CONFIRMATION*.75 else lab7_study.LONG_CONFIRMATION
        control_plan=lab7_study.confirmation_plan(variant,seed,count)
        note(f"ЛР7 · пилотная полуширина выше цели, выполняются {len(control_plan)} независимых контрольных прогонов")
        name=CONFIRM if count==lab7_study.CONFIRMATION else CONFIRM_LONG
        control_csv,control_rows=native(name,directory/"контроль",fields)
        _validate_runs(variant,control_plan,control_rows,checks,fields,len(runs))
        copy_atomic(control_csv,control_file)
    else:
        control_file.unlink(missing_ok=True)
    with (evidence/"Эксперименты AnyLogic.csv").open("w",encoding="utf-8-sig",newline="") as stream:
        writer=csv.writer(stream)
        writer.writerow(["Индекс","Эксперимент","Режим","Ячейка","Повтор","Зерно",*runs[0].params,
                         *[metric_name(j) for j in indices],"Целевая функция"])
        for i,(run,row) in enumerate(zip(runs+control_plan,measured+control_rows,strict=True)):
            objective=lab7_study.score(variant,run,row) if run.phase=="оптимизация" else ""
            writer.writerow([i,run.phase,run.label,run.cell,run.repeat,run.seed,*run.params.values(),
                             *[row[f"r{j}"] for j in indices],objective])
    raw=evidence/"Измерения AnyLogic.csv"
    with raw.open("w",encoding="utf-8-sig",newline="") as stream:
        writer=csv.writer(stream)
        writer.writerow(["Режим","Зерно",*runs[0].params,*[metric_name(j) for j in indices]])
        for run,row in zip(runs,measured,strict=True):
            if run.phase=="задание":
                writer.writerow([run.label,run.seed,*run.params.values(),*[row[f"r{j}"] for j in indices]])
    return str(raw)


def _validate_runs(variant,runs,measured,checks,fields,offset=0):
    if len(measured)!=len(runs) or not all(isfinite(float(row[key])) for row in measured for key in fields):
        raise ValueError("ЛР7 · AnyLogic не вернул полный набор конечных значений")
    measured.sort(key=lambda row:float(row["index"]))
    for i, row in enumerate(measured):
        counts = {key:float(row[key]) for key in checks}
        if (counts["index"]!=offset+i or counts["clock"]!=10000
                or counts["arrived"]!=counts["pml_arrived"] or counts["exited"]!=counts["pml_exited"]
                or counts["arrived"]!=counts["exited"]+counts["remaining"]
                or not counts["served_in"]==counts["pml_served_in"]==counts["queue_out"]==counts["pml_queue_out"]
                or counts["last_arrival"]<9000 or counts["last_completion"]<9000):
            raise ValueError(f"ЛР7 · нарушение баланса потока в режиме «{runs[i].label}»: {counts}")
        if variant==8 and any(float(row[f"r{j}"])<=0 for j in (32,33,34)):
            raise ValueError(f"ЛР7 · балансировщик не задействовал все серверы в режиме «{runs[i].label}»")
        if variant==9:
            parts=sum(float(row[f"r{j}"]) for j in (4,6,30,31))
            if not all(float(row[f"r{j}"])>0 for j in (30,31)) or not isclose(parts,float(row["r5"]),rel_tol=1e-8):
                raise ValueError(f"ЛР7 · неполное измерение пути запроса в режиме «{runs[i].label}»")


def prepare_reference(destination, variant, student, group, teacher):
    from anylab import task_data
    from metro_report import title_page
    from projects import new_directory
    from reference_docx import inspect_reference
    from studio_build import save_json

    definitions7=definitions()
    if str(variant) not in definitions7:
        raise ValueError("Для ЛР7 выберите вариант от 1 до 12")
    number=int(variant)
    dest=Path(destination).resolve()
    task=task_data(7,str(number))[0]
    with new_directory(dest) as stage:
        name=f"ЛР7 вариант {number:02}.alp"
        make_model(number,stage/"7.1"/name,config={"student":student,"group":group or ""})
        config={"lab":"7","variant":str(number),"student":student or "{{STUDENT}}",
                "group":group or "{{GROUP}}","teacher":teacher or "Сучков Д.И."}
        title_page(config).save(stage/"reference.docx")
        layout=inspect_reference(stage/"reference.docx")
        save_json(stage/"reference-fields.json",layout)
        plan={"lab":7,"variant":str(number),"student":student,"group":group,"teacher":config["teacher"],
              "report_reference":str(dest/"reference.docx"),"report_layout":str(dest/"reference-fields.json"),
              "tasks":[{"task":"7.1","title":task["variant_data"]["title"],"assignment":task["official_pdf"],
                        "variant_data":task["variant_data"],"models":[{"kind":"alp","model":str(dest/"7.1"/name)}]}]}
        save_json(stage/"lab-plan.json",plan)
    return plan


def theory(variant, p):
    rate,mean,servers=p["rate"],p["scale"],p["servers"]
    utilization=rate*mean/servers if servers else 0
    if variant==9:
        clients=100
        outside=2+2*p["net"]
        capacity=min(clients,servers+p["buffer"])
        weights=[1.0]
        for k in range(1,capacity+1):
            weights.append(weights[-1]*(clients-k+1)*mean/(outside*min(k,servers)))
        total=sum(weights)
        used=sum(min(k,servers)*w for k,w in enumerate(weights))/total
        throughput=used/mean
        waiting=sum(max(0,k-servers)*w for k,w in enumerate(weights))/total/throughput
        return (f"Оценка для замкнутой системы со 100 клиентами. Вне сервера проходит в среднем {outside:.2f} мин. "
                f"Модель конечного источника даёт пропускную способность {throughput:.3f} запроса/мин, "
                f"загрузку {used/servers:.3f} и ожидание {waiting:.3f} мин. "
                "Сетевая передача объединена с подготовкой запроса, поэтому оценка приближённая.")
    if variant in {1,2,3,7}:
        if variant==3:
            capacity=servers+p["buffer"]
            weights=[1]
            for k in range(1,capacity+1): weights.append(weights[-1]*rate*mean/min(k,servers))
            total=sum(weights)
            loss=weights[-1]/total
            q=sum(max(0,k-servers)*w for k,w in enumerate(weights))/total
            throughput=rate*(1-loss)
            return f"Конечная цепь рождения и гибели: p(n)/p(n−1) = λ/(min(n,c)μ). Отказ = {loss:.4f}, Lq = {q:.3f}, Wq = {q/throughput:.3f} мин, загрузка = {throughput*mean/servers:.3f}."
        if utilization>=1:
            return f"ρ = λ·E[S]/c = {utilization:.3f}. Стационарного режима нет. Средние значения в таблице относятся к конечному горизонту."
        a=rate*mean
        tail=a**servers/(factorial(servers)*(1-utilization))
        wait=tail/(sum(a**k/factorial(k) for k in range(servers))+tail)
        w=wait/(servers/mean-rate)
        return f"Формула Эрланга C: ρ = {utilization:.3f}, P(ожидания) = {wait:.4f}, Wq = {w:.3f} мин, Lq = {rate*w:.3f}, W = {w+mean:.3f} мин."
    if variant in {4,5,6}:
        probabilities,times={4:([p["mix"],1-p["mix"]],[.8,1.2]),
                             5:([.65-p["mix"],.35,p["mix"]],[.5,1.5,4]),
                             6:([.45,.4,.15],[.4,1.2,3.5])}[variant]
        mean=sum(q*t*p["scale"] for q,t in zip(probabilities,times))
        rho=rate*mean
        second=sum(2*q*(t*p["scale"])**2 for q,t in zip(probabilities,times))
        if rho>=1: return f"ρ = λ·E[S] = {rho:.3f}. При такой нагрузке стационарной очереди нет."
        residual=rate*second/2
        if variant==4:
            rho1=rate*p["mix"]*.8
            return f"M/G/1 без вытеснения: Wq₁ = R/(1−ρ₁) = {residual/(1-rho1):.3f} мин, Wq₂ = R/[(1−ρ₁)(1−ρ)] = {residual/((1-rho1)*(1-rho)):.3f} мин. ρ = {rho:.3f}."
        w=residual/(1-rho)
        return f"Для FIFO формула Поллачека–Хинчина даёт Wq = λ·E[S²]/[2(1−ρ)] = {w:.3f} мин, Lq = {rate*w:.3f}, ρ = {rho:.3f}. Остальные дисциплины сравниваются по прогонам."
    if variant==11:
        availability=p["mtbf"]/(p["mtbf"]+p["mttr"])
        return f"Готовность отдельного узла A = MTBF/(MTBF+MTTR) = {availability:.5f}; для {servers} независимых серверов вероятность доступности хотя бы одного равна {1-(1-availability)**servers:.6f}."
    if variant==12:
        a=p["mtbf"]/(p["mtbf"]+p["mttr"])
        b=700/(700+p["mttr"])
        return f"Один сервер: A = {a:.5f}. Для горячего резерва без задержки переключения оценка 1−(1−A₀)(1−Aᵣ)ᵏ = {1-(1-a)*(1-b)**servers:.6f}. Фактическое переключение увеличивает время простоя."
    return f"Предложенная нагрузка λ·E[S] = {rate*mean:.3f} серверного времени в минуту. При {servers} одинаковых серверах номинальная средняя загрузка без потерь = {utilization:.3f}; фактические очереди и потери зависят от алгоритма."


ASSUMPTIONS={
    2:"Число процессоров при сравнении варьируется от 1 до 4.",
    3:"Для исследования буфера использованы размеры 0, 1, 3, 5 и 10.",
    4:"Приоритет действует без вытеснения. Время моделирования принято 10 000 мин, прогрев 1 000 мин.",
    5:"Основная интенсивность 0,6 взята из сетки задания. Времена обслуживания экспоненциальны внутри классов. Горизонт 10 000 мин, прогрев 1 000 мин.",
    6:"Для типов используются заданные условные средние. Их взвешенное среднее равно 1,185 мин, что соответствует округлённым 1,2 мин. Приоритет соответствует классу длительности; при переключении кванта дополнительное время не начисляется.",
    7:"Свободный процессор выбирается в порядке индекса. Повторения используют разные зерна; при λ ≥ cμ результаты переходные.",
    8:"Коэффициент D определён как дисперсия загрузок. Минимальная загрузка учитывает занятость сервера; минимальная очередь сравнивает ожидающие запросы.",
    9:"Принят замкнутый сценарий. Каждый из 100 клиентов формирует следующий запрос после ответа или отказа и перерыва со средним 2 мин. Сетевая задержка действует в обе стороны. Для опыта с ограниченным буфером принято 20 мест.",
    10:"Дополнительные ВМ запускаются по одной, запуск занимает 2 мин. Выключается свободная дополнительная ВМ. Загрузка рассчитана относительно доступных ВМ.",
    11:"Запрос в работе при отказе узла теряется; ожидающие остаются в общей очереди. Наработка и ремонт измеряются по завершённым циклам соответствующей фазы.",
    12:"Горячие резервы могут отказать в ожидании, холодные – после включения. При недоступности системы запросы теряются. Стоимость сравнивается качественно через количество работающих и готовых узлов; денежные тарифы в условии отсутствуют.",
}


def verify_pdf_rows(pdf, tables):
    """Detect data rows omitted by a native DOCX converter at a page break."""
    import re
    import unicodedata
    from pypdf import PdfReader

    def compact(text):
        return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).replace("\u00ad", "")

    text=compact("".join(page.extract_text() for page in PdfReader(pdf).pages))
    position=0
    for number,table in enumerate(tables,2):
        for row in table.rows[1:]:
            expected=compact("".join(cell.text for cell in row.cells))
            found=text.find(expected,position)
            if found<0:
                raise ValueError(f"ЛР7 · в PDF не найдена строка «{row.cells[0].text}» таблицы {number}")
            position=found+len(expected)


def report(config, csv_path, diagram, root, work):
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Pt
    from docx.oxml import OxmlElement
    from metro_report import title_page
    from pdf_export import export_pdf
    from studio_build import validate_title
    from studio_languages import export_document
    from tempfile import TemporaryDirectory
    from projects import copy_atomic
    from bridge.anylogic import field
    import re

    variant=int(config["variant"])
    definition=definitions()[str(variant)]
    title=definition["title"]
    runs=cases(variant,config["seed"])
    evidence=Path(csv_path).parent
    model=next((root/"7.1").glob("*.alp"))
    _,project=load(model)
    main=child(project,"ActiveObjectClasses/ActiveObjectClass")
    authored=field(main,"AdditionalClassCode")
    with (evidence/"Протокол потока AnyLogic.csv").open(encoding="utf-8-sig",newline="") as stream:
        observed=sorted(csv.DictReader(stream),key=lambda row:int(float(row["index"])))
    planned=lab7_study.plan(variant,config["seed"])
    if len(observed)!=len(planned):
        raise ValueError("ЛР7 · для отчёта нужны результаты полного плана экспериментов")
    doc=title_page(config)
    cover=doc.element.body
    for node in cover:
        for item in node.xpath(".//w:t"):
            if "{{" in (item.text or ""):
                raise ValueError(f"ЛР7 · незаполненное поле титула {item.text}")
    doc.add_page_break()
    heading=doc.add_heading("Задание 7.1",1); heading.alignment=WD_ALIGN_PARAGRAPH.CENTER
    doc.add_heading("1. Текст задания",2)
    doc.add_paragraph(f"Вариант №{variant} · {title}")
    condition_lines=[line.strip() for line in definition["condition"].splitlines() if not line.strip().isdigit()]
    (evidence/"Условие варианта.txt").write_text("\n".join(condition_lines).strip()+"\n",encoding="utf-8")
    # Preserve the wording of the assignment in the accompanying text. In the
    # report body the input and result tables are typeset with their own data.
    narrative=[]
    keep=True
    for line in condition_lines[1:]:
        if line.startswith(("Исследовательские эксперименты","Исследование размера кванта","Ожидаемый результат")):
            keep=True
        if line.startswith(("Параметр ", "Таблица результатов", "Таблица показателей",
                            "Тип задания Вероятность", "Тип Новая вероятность", "Общая таблица")):
            keep=False
        if keep and line:
            if line.startswith("•") and narrative:
                narrative[-1]+=" "+line[1:].strip()
            elif narrative and not line.startswith(("Цель работы","Постановка задачи","Исходные данные",
                    "Сбор статистики","Исследовательские эксперименты","Эксперимент","Исследование размера кванта",
                    "Ожидаемый результат","Определить:","Проверить:","Для каждого варианта")) and (
                    narrative[-1][-1] not in ".;:"):
                narrative[-1]+=" "+line
            else:
                narrative.append(line)
    for text in narrative:
        if text!="Исходные данные":
            doc.add_paragraph(text)
    doc.add_paragraph("Условие с исходными таблицами приложено в файле «Условие варианта.txt».")

    doc.add_heading("2. Структурно-функциональная модель",2)
    doc.add_paragraph("Поток проходит через входные блоки, очередь и обслуживающий ресурс. "
                      "На схеме показаны фактические ветви текущего варианта и служебные события.")
    def figure(path,caption):
        doc.add_picture(str(path),width=Cm(16))
        p=doc.paragraphs[-1]
        p.alignment=WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.keep_with_next=True
        doc.add_paragraph(caption,style="Caption").alignment=WD_ALIGN_PARAGRAPH.CENTER
    figure(diagram,"Рисунок 1 – Блок-схема в редакторе AnyLogic")
    doc.add_heading("3. Концептуальная модель и теоретический расчёт",2)
    doc.add_paragraph("Горизонт прогона 10 000 мин, переходный период 1 000 мин.")
    labels={"rate":"Интенсивность λ, заданий/мин",
            "servers":"Число резервных серверов" if variant==12 else "Число серверов",
            "buffer":"Вместимость очереди","rule":"Код правила","quantum":"Квант, мин","scale":"Среднее обслуживание или множитель",
            "mix":"Доля класса или флаг разнородности","net":"Передача в одну сторону, мин",
            "upper":"Максимум ВМ","threshold":"Порог масштабирования","mtbf":"MTBF, мин","mttr":"MTTR, мин","sw":"Переключение, мин"}
    selected={4:("mix",),5:("mix",),6:("quantum",),8:("rule",),9:("net",),10:("upper","threshold"),
              11:("mtbf","mttr"),12:("mtbf","mttr","sw")}.get(variant,())
    table_no=0
    def table(headers, rows, caption, size=9):
        nonlocal table_no
        table_no+=1
        p=doc.add_paragraph(f"Таблица {table_no} – {caption}",style="Caption")
        p.paragraph_format.keep_with_next=True
        p.alignment=WD_ALIGN_PARAGRAPH.CENTER
        t=doc.add_table(rows=1,cols=len(headers)); t.style="Table Grid"
        t.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
        for index,(row, values) in enumerate(((t.rows[0],headers),*((t.add_row(),r) for r in rows))):
            row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
            for cell,value in zip(row.cells,values):
                run=cell.paragraphs[0].add_run(str(value)); run.font.size=Pt(size)
                paragraph=cell.paragraphs[0].paragraph_format
                paragraph.space_after=Pt(3)
                # LibreOffice can drop the continuation of a short table
                # when only its heading and first row fit on the page.
                paragraph.keep_with_next=index==0 or (len(rows)<=7 and index<len(rows))
        return t
    p=runs[0][2]
    keys=("servers","buffer","scale",*selected) if variant==9 else ("rate","servers","buffer","scale",*selected)
    rows=[(labels[k],"Не ограничена" if k=="buffer" and p[k]>=1000000 else str(p[k])) for k in keys]
    if variant==9:
        rows=[("Число клиентов","100"),("Среднее время формирования запроса, мин","2"),*rows]
    table(("Показатель","Значение"),rows,"Параметры основного режима")
    mapping={
        "Source":("Формирование входного потока","Генерация агента для нового задания или клиента"),
        "Wait":("Хранение заданий в очереди","Длительность ожидания между входом и выходом"),
        "Delay":("Обработка, подготовка или передача","Продолжительность этапа и событие завершения"),
        "SelectOutput":("Условный переход","Допуск, отказ или повторная постановка в очередь"),
        "SelectOutput5":("Назначение ресурса","Выбор обслуживающей ветви из нескольких доступных"),
        "Sink":("Выход из модели","Регистрация завершения или потери заявки")
    }
    block_types=dict.fromkeys(field(child(block,"ActiveObjectClass"),"ClassName")
                              for block in children(child(main,"EmbeddedObjects"),"EmbeddedObject"))
    table(("Функция системы","Блок Main","Операция в модели"),
          [(mapping[k][0],k,mapping[k][1]) for k in block_types],"Функциональное соответствие")
    doc.add_paragraph("Интервалы входного потока формирует Source. Для экспоненциальных длительностей "
                      "в логике модели используется обратное преобразование X = −m · ln(1 − U), "
                      "где U равномерно распределена на [0; 1), а m – средняя длительность этапа. "
                      "Значения входных параметров и случайные зерна записаны отдельно для каждого режима.")
    if variant in ASSUMPTIONS: doc.add_paragraph(ASSUMPTIONS[variant])
    theory_base=theory(variant,p)
    doc.add_paragraph(theory_base)
    if variant in {2,3,4,5,7,9,11,12}:
        seen={theory_base}
        for name,_,params in runs[1:]:
            estimate=theory(variant,params)
            if estimate not in seen:
                doc.add_paragraph(f"{name}. {estimate}")
                seen.add(estimate)
    doc.add_heading("4. Листинг программы моделирования",2)
    text=["Main · дополнительный Java-код",authored,"Main · запуск",field(main,"StartupCode")]
    for event in children(child(main,"Events"),"Event"):
        text.extend((field(event,"Name"),field(event,"Action")))
    for block in children(child(main,"EmbeddedObjects"),"EmbeddedObject"):
        rows=[f"{field(param,'Name')} = {field(child(param,'Value'),'Code')}"
              for param in children(child(block,"Parameters"),"Parameter") if child(param,"Value") is not None
              and field(child(param,"Value"),"Code")]
        text.extend((field(block,"Name"),"\n".join(rows)))
    for exp in children(child(project,"Experiments")):
        for key in ("BeforeSimulationRunCode","AfterSimulationRunCode"):
            if field(exp,key): text.extend((f"{field(exp,'Name')} · {key}",field(exp,key)))
    listing=evidence/"Листинг модели AnyLogic.txt"
    listing.write_text("\n\n".join(text),encoding="utf-8")
    fragment=re.search(r"(?m)^private void lab7Complete\(.*?^}",authored,re.S|re.M)
    if not fragment:
        raise ValueError("ЛР7 · в ALP отсутствует обработчик измерений")
    doc.add_paragraph("Фрагмент Main, который регистрирует завершение заявки и добавляет наблюдение "
                      "в нативную гистограмму. Полный код Main, действия блоков и эксперимента приложены "
                      "в файле «Листинг модели AnyLogic.txt».")
    code=doc.add_paragraph().add_run(fragment[0])
    code.font.name="Consolas"
    code.font.size=Pt(8)
    code._parent.paragraph_format.keep_together=True
    doc.add_heading("5. Единичный эксперимент и распределение отклика",2)
    doc.add_paragraph("Заявки проходят через блоки схемы в течение всех 10 000 модельных минут. "
                      "Длину очереди и занятость ресурсов интегрировали по событиям этих блоков после прогрева. "
                      "Время ожидания и обработки рассчитано по заданиям, завершившимся в окне наблюдения. "
                      "Для каждого режима проверены счётчики портов и баланс заявок.")
    def display(value):
        number=float(value)
        if number.is_integer():
            return f"{int(number):,}".replace(",","\u00a0")
        return f"{number:.4g}".replace(".",",")

    def measured_value(row,index):
        if index>=32:
            offset=next(offset for offset in reversed(SERVER_METRICS) if offset<=index)
            if index-offset>=int(row["servers"]):
                return "–"
        return display(row[metric_name(index)])

    with Path(csv_path).open(encoding="utf-8-sig",newline="") as stream:
        measured=list(csv.DictReader(stream))
    first=measured[0]
    doc.add_paragraph(f"В основном прогоне с зерном {planned[0].seed} завершено {display(first['Завершено'])} "
                      f"заданий. Среднее время в системе составило {display(first['Время в системе, мин'])} мин, "
                      f"среднее ожидание – {display(first['Ожидание, мин'])} мин, "
                      f"пропускная способность – {display(first['Пропускная способность, заданий/мин'])} задания в минуту.")
    figure(evidence/lab7_histogram.FIGURE,"Рисунок 2 – Гистограмма времени в системе в настольном AnyLogic")
    doc.add_paragraph("В гистограмму вошли времена всех заявок, завершённых после прогрева в основном "
                      "прогоне. Границы интервалов и частоты приведены в файле «Интервалы гистограммы AnyLogic.csv».")
    doc.add_heading("6. Однофакторный эксперимент",2)
    factor,pair=lab7_study.DESIGNS[variant]
    label=lab7_study.factor_label(variant,factor[0])
    doc.add_paragraph(f"Изменяемый фактор – {label.lower()}. Остальные параметры фиксированы на основном уровне. "
                      "Каждая строка представляет среднее по четырём независимым повторам. "
                      "Для сопоставимости на каждом уровне использована одна и та же группа зерен.")
    summary_headers=("Уровни факторов","Прогоны","Время в системе, мин","Пропускная способность, 1/мин")
    def summary_rows(phase):
        return lab7_study.result_by_cell(variant,planned,observed,phase)
    result_tables=[]
    def verified_table(headers,rows,caption):
        result_tables.append(table(headers,rows,caption))
    verified_table(summary_headers,[(run.label,n,display(average),display(throughput))
                   for run,n,average,_,throughput in summary_rows("однофакторный")],"Эффект одного фактора")
    indices=columns(variant)
    doc.add_paragraph("Ниже приведены также отдельные прогоны из условия варианта и исходные показатели.")
    if variant in {2,7,9,11}:
        doc.add_paragraph("Прочерк в показателе сервера означает, что он отсутствовал в данном режиме.")
    for start in range(0,len(indices),4):
        metrics=indices[start:start+4]
        verified_table(["Режим",*map(metric_name,metrics)],
                       [[row["Режим"],*[measured_value(row,i) for i in metrics]] for row in measured],
                       "Результаты режимов из задания")
    doc.add_heading("7. Двухфакторный эксперимент",2)
    a,b=(lab7_study.factor_label(variant,key) for key,_ in pair)
    doc.add_paragraph(f"Варьировали два фактора, «{a}» и «{b}». В полном плане 2 × 2 "
                      "проверены все сочетания уровней. На каждое сочетание пришлось четыре прогона.")
    factorial=summary_rows("двухфакторный")
    verified_table(summary_headers,[(r.label,n,display(avg),display(x)) for r,n,avg,_,x in factorial],
                   "Матрица двухфакторного эксперимента")
    ll,lh,hl,hh=(item[2] for item in factorial)
    effect_a=(hl+hh-ll-lh)/2
    effect_b=(lh+hh-ll-hl)/2
    interaction=hh-hl-lh+ll
    doc.add_paragraph(f"При переходе на второй уровень фактора A среднее время изменилось на {display(effect_a)} мин, "
                      f"фактора B – на {display(effect_b)} мин. Контраст взаимодействия "
                      f"Y₂₂ − Y₂₁ − Y₁₂ + Y₁₁ составил {display(interaction)} мин.")
    doc.add_heading("8. Оптимизирующий эксперимент",2)
    doc.add_paragraph("Перебраны все конфигурации заданной сетки. Каждая проверена четырьмя новыми прогонами "
                      "с общей для сравнения группой зерен. Штрафные коэффициенты приняты для этого учебного эксперимента.")
    doc.add_paragraph("Критерий минимизации. "+lab7_study.CRITERIA[variant])
    optimal=summary_rows("оптимизация")
    winner=min(optimal,key=lambda item:item[3])
    verified_table(("Конфигурация","Прогоны","Время в системе, мин","Значение критерия"),
                   [(run.label,n,display(avg),display(score)) for run,n,avg,score,_ in optimal],
                   "Перебор допустимых конфигураций")
    doc.add_paragraph(f"Минимум на исследованной сетке получен при настройках «{winner[0].label}». "
                      f"Среднее значение критерия – {display(winner[3])}.")
    doc.add_heading("9. Расчёт числа реализаций",2)
    average,deviation,target,half,needed=lab7_study.precision(planned,observed)
    control_path=evidence/CONFIRM_DATA
    control=None
    if control_path.is_file():
        with control_path.open(encoding="utf-8-sig",newline="") as stream:
            control_rows=list(csv.DictReader(stream))
        control=lab7_study.confirmation_interval(control_rows)
    doc.add_paragraph(f"По {lab7_study.PILOT} независимым пилотным прогонам основного режима оценено среднее "
                      "время в системе. Приняты доверительная вероятность 95 % и относительная "
                      "полуширина интервала не более 5 % от пилотного среднего.")
    doc.add_paragraph(f"Среднее x̄ = {display(average)} мин, выборочное s = {display(deviation)} мин, "
                      f"допустимая полуширина ε = 0,05 · |x̄| = {display(target)} мин. "
                      f"Фактическая полуширина t · s/√n₀ = {display(half)} мин.")
    if needed is not None:
        doc.add_paragraph("Плановое n найдено из условия t(0,975; n − 1) · s/√n ≤ ε. "
                          f"По пилотному стандартному отклонению требуется {needed} прогонов. "
                          +("За пределами таблицы использована верхняя оценка t(0,975; 30). " if needed>31 else "")+
                          f"Интервал по {lab7_study.PILOT} фактическим повторам "
                          f"[{display(average-half)}; {display(average+half)}] мин. "
                          +("Целевая точность достигнута по пилоту." if half<=target else
                            "Пилотная полуширина превышает целевую."))
    if control:
        control_mean,control_sd,control_half=control
        doc.add_paragraph(f"На независимой контрольной серии из {len(control_rows)} прогонов "
                          f"получены среднее {display(control_mean)} мин и отклонение {display(control_sd)} мин. "
                          f"С верхним критическим коэффициентом t(0,975; 30) полуширина составила "
                          f"{display(control_half)} мин при цели {display(target)} мин, заданной по пилоту. "
                          +("Целевая точность подтверждена." if control_half<=target else
                            "На контрольной серии полуширина превышает цель."))
    pilot=[(run.seed,display(row["r5"])) for run,row in zip(planned,observed,strict=True) if run.phase=="пилот"]
    midpoint=len(pilot)//2
    verified_table(("Зерно","Среднее, мин","Зерно","Среднее, мин"),
                   [(*a,*b) for a,b in zip(pilot[:midpoint],pilot[midpoint:],strict=True)],
                   "Независимые пилотные прогоны")
    doc.add_heading("10. Выводы",2)
    doc.add_paragraph(f"В основном режиме завершено {display(first['Завершено'])} заданий. Среднее ожидание составило "
                      f"{display(first['Ожидание, мин'])} мин, загрузка – {display(first['Загрузка'])}.")
    if len(measured)>1:
        best=min(measured,key=lambda row:float(row["Ожидание, мин"]))
        worst=max(measured,key=lambda row:float(row["Ожидание, мин"]))
        doc.add_paragraph(f"Среди проверенных режимов минимальное ожидание получено в режиме «{best['Режим']}» "
                          f"({display(best['Ожидание, мин'])} мин), максимальное – «{worst['Режим']}» "
                          f"({display(worst['Ожидание, мин'])} мин).")
    precision_note=(f"Независимый контроль дал полуширину {display(control[2])} мин." if control else
                    f"Пилот дал интервал с полушириной {display(half)} мин.")
    doc.add_paragraph(f"Двухфакторный план дал контраст взаимодействия {display(interaction)} мин. "
                      f"Среди проверенных настроек оптимизационный критерий минимален в режиме «{winner[0].label}». "
                      +precision_note)
    if config.get("photo"):
        from studio_build import photo_image
        from io import BytesIO
        image=BytesIO(); photo_image(config["photo"]).save(image,format="PNG"); image.seek(0)
        doc.add_picture(image,width=Cm(13))
        doc.add_paragraph("Рисунок 3 – Дополнительная иллюстрация",style="Caption")
    if config.get("notes"): doc.add_paragraph(config["notes"])
    with TemporaryDirectory(dir=work) as staging:
        docx=Path(staging)/"Отчёт.docx"
        export_document(doc,config,docx,work/"Перевод отчёта",export_pdf,validate_title)
        pdf=docx.with_suffix(".pdf")
        verify_pdf_rows(pdf,result_tables)
        for file in (docx,pdf): copy_atomic(file,root/file.name)
