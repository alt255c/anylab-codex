"""Build the connected process models for the twelve computing-system variants."""
from bridge.anylogic import field, put
from conveyor import set_param
from models import child, children, set_points
from orthogonal_diagrams import PIN_OFFSETS, axis

LIBRARY = "com.anylogic.libraries.processmodeling"


def install(editor, station, variant, label):
    for group in (editor.embedded, editor.connectors):
        for item in list(children(group)):
            group.removeChild(item)
    prototypes = {}
    from lab7 import BASE
    from models import load
    _, original = load(BASE / "templates/models/1.1/1/Model.alp")
    for owner in (station, child(original, "ActiveObjectClasses/ActiveObjectClass")):
        for item in children(child(owner, "EmbeddedObjects")):
            prototypes.setdefault(field(child(item, "ActiveObjectClass"), "ClassName"), item)
    # Use the Delay and binary selection templates with the default Agent type.
    for item in children(child(child(original, "ActiveObjectClasses/ActiveObjectClass"), "EmbeddedObjects")):
        kind = field(child(item, "ActiveObjectClass"), "ClassName")
        if kind in {"Source", "Delay", "SelectOutput", "Sink"}:
            prototypes[kind] = item
    editor.blocks.clear()
    placements = {}
    sources, queues, services, sinks = [], [], [], []
    row = 215 if variant==5 else 170
    lower = row

    def add(kind, name, title, x, y, **params):
        nonlocal lower
        pins = PIN_OFFSETS["processmodeling." + kind]
        pin = pins["out" if kind == "Source" else "in"]
        node = editor.block(prototypes["Delay" if kind == "Wait" else kind], name, x, y-pin[1])
        put(node, "ShowLabel", "false")
        if kind in {"Wait", "SelectOutput5"}:
            actual = child(node, "GenericParameterSubstitute")
            if actual is not None:
                node.removeChild(actual)
        if kind == "Wait":
            put(child(node, "ActiveObjectClass"), "ClassName", kind)
            parameters = child(node, "Parameters")
            for item in list(children(parameters)):
                parameters.removeChild(item)
            for name_ in params:
                put(parameters.appendChild(editor.doc.createElement("Parameter")), "Name", name_)
        for key, value in params.items():
            set_param(node, key, value)
        if kind in {"Source","Delay"}:
            field_name, unit_class, unit = ("rate","RateUnits","PER_MINUTE") if kind=="Source" else ("delayTime","TimeUnits","MINUTE")
            parameter = next(p for p in children(child(node,"Parameters")) if field(p,"Name")==field_name)
            value = child(parameter,"Value")
            value.setAttribute("Class","CodeUnitValue")
            put(value,"Unit",unit)
            child(value,"Unit").setAttribute("Class",unit_class)
        label("blockLabel7_" + name, title, x+(8 if kind=="Wait" else -10), y-44, 13)
        placements[name] = kind, x, y-pin[1]
        lower = max(lower, y+15)
        return name

    def pin(name, port):
        kind, x, y = placements[name]
        dx, dy = PIN_OFFSETS["processmodeling." + kind][port]
        return x+dx, y+dy

    def connect(start, end, port="out", *, via=None, turn=None):
        a, b = pin(start, port), pin(end, "in")
        if via is not None:
            points = [a, *via, b]
        elif port == "outF":
            points = [a, (a[0], b[1]), b]
        elif a[1] != b[1]:
            x = turn if turn is not None else (a[0]+b[0])//2
            points = [a, (x, a[1]), (x, b[1]), b]
        else:
            points = [a, b]
        clean = [p for i, p in enumerate(points) if i == 0 or p != points[i-1]]
        if any(axis(p, q) is None for p, q in zip(clean, clean[1:])):
            raise ValueError(f"ЛР7 · диагональ {start} → {end}")
        node = editor.clone(editor.connector, "link7_" + str(editor.next_id))
        put(node, "X", str(a[0]))
        put(node, "Y", str(a[1]))
        for side, name, port_name in (("Source", start, port), ("Target", end, "in")):
            reference = child(node, side + "EmbeddedObjectReference")
            for key, value in (("ItemName", name), ("ClassName", "Main"), ("PackageName", editor.package)):
                put(reference, key, value)
            reference = child(node, side + "ConnectableItemReference")
            for key, value in (("ItemName", port_name), ("ClassName", placements[name][0]), ("PackageName", LIBRARY)):
                put(reference, key, value)
        set_points(node, [(x-a[0], y-a[1], 0) for x, y in clean])
        editor.connectors.appendChild(node)

    def source(name, title, x, y, kind=-1, closed=False):
        name=add("Source", name, title, x, y, arrivalType="self.MANUAL" if closed else "self.RATE",
                 rate=f"lab7Rate({kind})", newEntity=f"lab7New({kind})",
                 onExit="" if closed or variant==8 else "lab7Arrival(agent);")
        sources.append(name+".out")
        return name

    def delay(name, title, x, y, duration, on_enter="", on_exit="", pool=True):
        return add("Delay", name, title, x, y, type="self.TIMEOUT", capacity="1",
                   maximumCapacity=str(pool).lower(), delayTime=duration,
                   onEnter=on_enter, onAtExit="", onExit=on_exit)

    def queue(title, x, y):
        i = len(queues)
        name = add("Wait", f"очередь{i+1}", title, x, y, maximumCapacity="true",
                   onEnter=f"lab7Queued(agent,{i});", onExit=f"lab7Dequeued(agent,{i});")
        queues.append(name)
        return name

    def server(title, x, y, pool=False):
        i = len(services)
        name = delay(f"обработка{i+1}", title, x, y, "lab7Duration(agent)",
                     f"lab7Start(agent,{i});", "lab7Served(agent);", pool)
        services.append(name)
        return name

    def select(name, title, x, y, condition):
        return add("SelectOutput", name, title, x, y, conditionIsProbabilistic="false",
                   condition=condition, choiceIsVolatile="true",
                   onAtEnter="", onEnter="", onExitTrue="", onExitFalse="")

    def router(title, x, y, key):
        return add("SelectOutput5", "маршрутизация", title, x, y, type="self.TYPE_CONDITIONS",
                   choiceIsVolatile="true", **{f"condition{i}":f"{key}(agent)=={i-1}" for i in range(1,5)})

    def sink(name, title, x, y, accepted=True):
        name=add("Sink", name, title, x, y,
                 onEnter="lab7Complete(agent,true);" if accepted else "lab7Reject(agent,true);")
        sinks.append(name+".in")
        return name

    def branch(bus, i, name, x):
        port = f"out{i+1}"
        elbow = pin(bus, port)[0]+25+22*(4-i)
        connect(bus, name, port, turn=min(elbow,x-20))

    if variant == 9:
        entry=source("заявки", "100 клиентов", 54, row, closed=True)
        think=delay("подготовка", "Формирование запроса", 190, row, "lab7Think()",
                    on_exit="lab7Arrival(agent);")
        request=delay("передачаЗапроса", "Передача запроса", 350, row, "lab7Job(agent).request",
                      "lab7NetworkStart(agent);","lab7NetworkEnd(agent,true);")
        test=select("допуск", "Проверка буфера", 485, row, "lab7Allowed(agent)")
        wait=queue("Очередь сервера", 625, row)
        work=server("Серверный пул", 770, row, pool=True)
        response=delay("ответ", "Передача ответа", 907, row, "lab7Job(agent).response",
                       "lab7NetworkStart(agent);","lab7NetworkEnd(agent,false);")
        success=delay("получение", "Ответ получен", 1050, row, "0", on_exit="lab7Complete(agent,false);")
        discard=delay("отказ", "Отказ в приёме", 610, 285, "0", on_exit="lab7Reject(agent,false);")
        again=delay("новыйЦикл", "Следующий запрос", 1210, 315, "0")
        for a,b in zip((entry,think,request,test,wait,work,response), (think,request,test,wait,work,response,success)):
            connect(a,b,"outT" if a==test else "out")
        connect(test,discard,"outF")
        connect(success,again,turn=1125)
        connect(discard,again,via=[(900,285),(900,365),(1210,365)])
        connect(again,think,via=[(1250,450),(190,450)])
        sources=[think+".out"]
        sinks=[success+".out",discard+".out"]
        lower=460
    elif variant == 8:
        entry=source("заявки","Поступление",54,row)
        prepare=delay("выборМаршрута","Выбор маршрута",187,row,"0",on_enter="lab7Arrival(agent);")
        balance=router("Балансировщик",340,row,"lab7Port")
        connect(entry,prepare)
        connect(prepare,balance)
        for i in range(3):
            y=row+105*i
            wait=queue(f"Очередь {i+1}",555,y)
            work=server(f"Сервер {i+1}",735,y)
            end=sink(f"выполнено{i+1}","Завершение",910,y)
            branch(balance,i,wait,555)
            connect(wait,work)
            connect(work,end)
        lost=sink("отказ","Буфер заполнен",555,row+315,False)
        branch(balance,3,lost,555)
    else:
        wait_x=430 if variant in {3,4,5,10,11,12} else 216
        title={4:"Приоритетная очередь",6:"Очередь планировщика",10:"Очередь ВМ"}.get(variant,"Очередь")
        wait=queue(title,wait_x,row)
        if variant in {4,5}:
            names=("Высокий приоритет","Обычные задания") if variant==4 else ("Короткие задания","Средние задания","Длительные задания")
            offsets=(0,96) if variant==4 else (-58,0,96)
            for i,(name,offset) in enumerate(zip(names,offsets)):
                entry=source("заявки" if i==0 else f"поток{i+1}",name,54,row+offset,i)
                if offset:
                    connect(entry,wait,via=[(wait_x,row+offset)])
                else:
                    connect(entry,wait)
        else:
            entry=source("заявки","Поступление",54,row)
            if variant in {3,10,11,12}:
                test=select("допуск","Проверка допуска",226,row,"lab7Allowed(agent)")
                lost=sink("отказВхода","Отказ при входе",wait_x-54,row+108,False)
                connect(entry,test)
                connect(test,wait,"outT")
                connect(test,lost,"outF")
            else:
                connect(entry,wait)
        parallel={2:4,7:5,10:3,11:3,12:4}.get(variant,1)
        if parallel==1:
            work=server("Процессор",wait_x+178,row)
            if variant==6:
                result=select("квант","Задание завершено?",wait_x+330,row,"lab7Successful(agent)")
                end=sink("выполнено","Завершение",wait_x+483,row)
                connect(work,result)
                connect(result,end,"outT")
                a=pin(result,"outF")
                connect(result,wait,"outF",via=[(a[0],306),(wait_x,306)])
                label("returnHint7","Следующий квант",wait_x+87,317,13)
                lower=338
            else:
                connect(work,sink("выполнено","Завершение",wait_x+340,row))
            connect(wait,work)
        else:
            dispatch=router("Назначение ресурса",wait_x+141,row,"lab7Port")
            connect(wait,dispatch)
            work_x=wait_x+357
            for i in range(parallel):
                y=row+(121 if variant in {11,12} else 92)*i
                title={
                    10:("ВМ 1","ВМ 2","Доп. ВМ 3–8"),
                    11:("Сервер 1","Сервер 2","Сервер 3"),
                    12:("Основной","Резерв 1","Резерв 2","Резерв 3"),
                }.get(variant,tuple(f"Процессор {j+1}" for j in range(parallel)))[i]
                work=server(title,work_x,y,pool=variant==10 and i==2)
                branch(dispatch,i,work,work_x)
                if variant in {11,12}:
                    result=select(f"исход{i+1}","Исход обработки",work_x+135,y,"lab7Successful(agent)")
                    connect(work,result)
                    connect(result,sink(f"готово{i+1}","Завершение",work_x+295,y),"outT")
                    connect(result,sink(f"сбой{i+1}","Потеря при отказе",work_x+295,y+60,False),"outF")
                else:
                    connect(work,sink(f"готово{i+1}","Завершение",work_x+162,y))

    events=editor.main.appendChild(editor.doc.createElement("Events"))
    event_proto=children(child(station,"Events"),"Event")[0]

    def event(name, title, x, y, action):
        item=editor.clone(event_proto,name)
        for key,value in {"X":str(x),"Y":str(y),"Action":action,"PresentationFlag":"false"}.items():
            put(item,key,value)
        for key in ("OccurrenceTime","RecurrenceCode"):
            put(child(item,"Properties/"+key),"Code","10001")
        events.appendChild(item)
        label(f"blockLabel7_{name}",title,x+19,y-7,13)

    y=lower+52
    event("назначить7","Назначение ожидающих заданий",54,y,"назначить7.suspend(); lab7Dispatch();")
    if variant in {10,11,12}:
        title={10:"Включение и отключение ВМ",11:"Отказы и ремонт серверов",12:"Отказы, ремонт и включение резерва"}[variant]
        event("управление7",title,407,y,"управление7.suspend(); lab7Control();")
    code = "private com.anylogic.libraries.processmodeling.Wait lab7Queue(int i) { return new com.anylogic.libraries.processmodeling.Wait[]{"+",".join(queues)+"}[i]; }\n"
    code += "private com.anylogic.libraries.processmodeling.Delay lab7ServerBlock(int i) { return new com.anylogic.libraries.processmodeling.Delay[]{"+",".join(services)+"}[i]; }\n"
    code += "private void lab7SetControl(double delay) { "+("управление7.restart(delay);" if variant in {10,11,12} else "")+" }\n"
    code += "private void lab7StartClients() { "+("заявки.inject(100);" if variant==9 else "")+" }\n"
    code += "private int lab7IdleClients() { return "+("подготовка.size()" if variant==9 else "0")+"; }\n"
    code += "public long lab7PortEntries() { return "+"+".join(name+".in.count()" for name in services)+"; }\n"
    code += "public long lab7PortPasses() { return "+"+".join(name+".out.count()" for name in queues)+"; }\n"
    code += "public long lab7PortArrivals() { return "+"+".join(port+".count()" for port in sources)+"; }\n"
    code += "public long lab7PortExits() { return "+"+".join(port+".count()" for port in sinks)+"; }\n"
    return code,y+30
