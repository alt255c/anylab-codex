"""Validate and compile editable camera stages into an isolated recording project."""

import json
import math
import re
import subprocess
from functools import lru_cache
from pathlib import Path


TABS = {"keep":"Текущая вкладка","2d":"План 2D","3d":"Сцена 3D","logic":"Блок-схема"}
EVENTS = {
    "4": {"arrival":"Вход пассажира"},
    "5": {"arrival":"Подача коробки","part":"Подача детали","fragile":"Подача хрупкой коробки"},
    "6": {"arrival":"Машина заехала","fueling":"Началась заправка","exit":"Машина выехала",
          "driver":"Водитель вышел из машины","cashier":"Водитель дошёл до кассы",
          "return":"Водитель вернулся","enter_canopy":"Машина заехала под навес",
          "leave_canopy":"Машина выехала из-под навеса",
          "tanker":"Въехал бензовоз","unload":"Начался слив","half":"Слита половина объёма"},
}
TARGETS = {
    "4":{"agent":"Последний вошедший пассажир"},
    "5":{"agent":"Последняя коробка","part":"Последняя поданная деталь",
         "fragile":"Последняя хрупкая коробка","manual":"Последняя коробка ручной сборки"},
    "6":{"hero":"Первая машина","agent":"Последняя прибывшая машина","background":"Вторая машина",
         "departing":"Третья машина","driver":"Водитель первой машины","tanker":"Бензовоз"},
}

CONVEYOR_ROUTES = {
    "5.1":[(-180,430,230),(-180,360,160),(50,350,200),(380,420,220),(620,470,300),(-350,1050,800)],
    "5.2":[(-590,470,230),(-390,360,160),(50,350,200),(380,420,220),(1060,450,210),(1250,700,400),(-500,1550,1300)],
}


def stage(title, tab="keep", duration=6, **action):
    return {"title":title,"duration":duration,"action":{"tab":tab,**action},"triggers":[]}


@lru_cache(maxsize=6)
def default_plan(part):
    base=[stage("Общий план","2d",4),stage("Блок-схема","logic",4)]
    if part.startswith("4"):
        from scene_tour import route_for
        from bridge.anylogic import field
        from models import load
        path=Path(__file__).with_name("templates")/"models"/part/"1"/"Model.alp"
        _,model=load(path)
        main=next(n for n in model.getElementsByTagName("ActiveObjectClass") if field(n,"Name")=="Main")
        _,route,labels=route_for(main)
    elif part.startswith("5"):
        route=[[*point,35,-45] for point in CONVEYOR_ROUTES[part]]
        labels=(["Запас поддонов"] if part=="5.2" else [])+[
            "Лист на поддоне","Подача детали","Ручная подача","Развилка и упаковка","Разгрузка","Общий вид"]
        if part=="5.1":
            labels.remove("Разгрузка")
    else:
        arrival=stage("Заезд и заправка","3d",35,follow="hero",transition=2)
        arrival["triggers"].append({"event":"fueling","action":{
            "tab":"3d","follow":"hero","position":[53,76,33],"transition":2}})
        base.append(arrival)
        if part=="6.2":
            driver=stage("Водитель и касса","3d",42,follow="driver",transition=1.5)
            driver["triggers"].append({"event":"return","action":{"tab":"3d","follow":"hero","transition":1.5}})
            driver["triggers"].append({"event":"leave_canopy","action":{
                "tab":"3d","follow":"hero","position":[110,105,78],"transition":2}})
            base.append(driver)
        base.extend([stage("Движение на АЗС","3d",23,follow="background",transition=2),
                     stage("Выезд с АЗС","3d",12,follow="departing",transition=2)])
        tanker=stage("Слив бензовоза","2d",36,follow="tanker",transition=1.5)
        tanker["triggers"].append({"event":"half","action":{"tab":"3d","follow":"tanker","transition":2}})
        base.append(tanker)
        base.append(stage("Общий вид АЗС","3d",6,position=[1120,920,510],rotation=[39,-138],transition=2))
        return base
    base.extend(stage(title,"3d",9,position=point[:3],rotation=point[3:],transition=2)
                for title,point in zip(labels,route))
    return base


def editor_catalog(parts):
    lab=parts[0][0]
    return {"plans":{part:default_plan(part) for part in parts},"tabs":TABS,
            "events":EVENTS[lab],"targets":TARGETS[lab]}


def normalize_plans(value, parts, tanker=True):
    if not isinstance(value,dict) or set(value)-{p for p in parts if p[0] in "456"}:
        raise ValueError("Сценарий должен относиться к заданию ЛР4–6")
    output={}
    for part,items in value.items():
        lab=part[0]
        if not isinstance(items,list) or not 1<=len(items)<=30:
            raise ValueError(f"{part}: нужно от 1 до 30 этапов записи")
        tab="2d"

        def number(x,lo,hi):
            if type(x) not in (int,float) or not math.isfinite(x) or not lo<=x<=hi:
                raise ValueError(f"{part}: недопустимое число в сценарии")
            return float(x)

        def action(raw,current):
            if not isinstance(raw,dict):
                raise ValueError(f"{part}: настройте действие этапа")
            target=raw.get("tab","keep")
            follow=raw.get("follow","")
            if not isinstance(target,str) or target not in TABS or not isinstance(follow,str) or follow not in {"",*TARGETS[lab]}:
                raise ValueError(f"{part}: неизвестная вкладка или объект")
            if (follow=="driver" and part=="6.1") or (follow=="tanker" and not tanker):
                raise ValueError(f"{part}: объект сопровождения отсутствует в модели")
            current=current if target=="keep" else target
            result={"tab":target,"follow":follow,"transition":number(raw.get("transition",0),0,30)}
            for key, size, limit in (("position",3 if current=="3d" else 2,100000),
                                      ("rotation",2 if current=="3d" else 1,360)):
                values=raw.get(key)
                if values is not None:
                    if current=="logic" or not isinstance(values,list) or len(values)!=size:
                        raise ValueError(f"{part}: проверьте координаты и углы выбранного вида")
                    result[key]=[number(x,-limit,limit) for x in values]
            if current=="logic" and follow:
                raise ValueError(f"{part}: сопровождение доступно в 2D и 3D")
            return result,current

        steps=[]
        for item in items:
            if not isinstance(item,dict) or not isinstance(item.get("title"),str) or not 1<=len(item["title"].strip())<=64:
                raise ValueError(f"{part}: задайте имя этапа длиной до 64 символов")
            commands,tab=action(item.get("action"),tab)
            triggers=item.get("triggers",[])
            if not isinstance(triggers,list) or len(triggers)>8:
                raise ValueError(f"{part}: допускается до восьми триггеров на этап")
            validated=[]
            for trigger in triggers:
                event=trigger.get("event") if isinstance(trigger,dict) else None
                if not isinstance(event,str) or event not in EVENTS[lab] or (
                    part=="6.1" and event in {"driver","cashier","return"}) or (
                    not tanker and event in {"tanker","unload","half"}):
                    raise ValueError(f"{part}: триггер не доступен для этой модели")
                command={"event":event,"action":action(trigger.get("action"),tab)[0]}
                delay=number(trigger.get("delay",0),0,30)
                if delay:
                    command["delay"]=delay
                validated.append(command)
            steps.append({"title":item["title"].strip(),"duration":number(item.get("duration"),.5,180),
                          "action":commands,"triggers":validated})
        if sum(s["duration"] for s in steps)>900:
            raise ValueError(f"{part}: сценарий должен занимать до 900 секунд")
        output[part]=steps
    return output


def literal(value):
    return json.dumps(str(value),ensure_ascii=False)


def add_signals(main, editor, part):
    from bridge.anylogic import field, put
    from conveyor import by_name
    from models import child, load
    from station_tour import on
    variables=child(main,"Variables")
    if variables is None:
        variables=main.appendChild(main.ownerDocument.createElement("Variables"))
    _,reference=load(Path(__file__).with_name("templates")/"models"/"6.1"/"1"/"Model.alp")
    reference_main=by_name(child(reference,"ActiveObjectClasses"),"ActiveObjectClass")["Main"]
    original=by_name(child(reference_main,"Variables"),"Variable")["arrived"]
    names=["anylabLastAgent"]
    if part.startswith("5"):
        names.extend(("anylabLastPart","anylabLastFragile","anylabLastManual"))
    declarations=[(name,"com.anylogic.engine.Agent","null") for name in names]
    if not part.startswith("6"):
        declarations.append(("anylabSignals","java.util.Map<String,Integer>","new java.util.HashMap<>()"))
    for name,kind,code in declarations:
        node=editor.clone(original,name)
        props=child(node,"Properties")
        put(props,"Type",kind)
        put(child(props,"InitialValue"),"Code",code)
        variables.appendChild(node)
    blocks=by_name(child(main,"EmbeddedObjects"),"EmbeddedObject")
    signal=lambda name: f'anylabSignals.merge("{name}",1,Integer::sum);'
    if part.startswith("4"):
        for block in blocks.values():
            model_class=child(block,"ActiveObjectClass")
            if model_class is not None and field(model_class,"ClassName")=="PedSource":
                on(block,"onExit","anylabLastAgent=ped;"+signal("arrival"))
    elif part.startswith("5"):
        on(blocks["source"],"onExit","anylabLastAgent=agent;"+signal("arrival")+
           "if(agent.isFragile) {anylabLastFragile=agent;"+signal("fragile")+"}")
        on(blocks["partSource"],"onExit","anylabLastPart=agent;"+signal("part"))
        on(blocks["source1"],"onExit","anylabLastManual=agent;")


def compile_plan(plan, part, marker, finish, trace, camera, view2d, view3d, initial_speed, cadence):
    def array(values):
        return "new double[]{"+",".join(map(str,values))+"}" if values is not None else "null"

    def action(x):
        return "new Shot("+",".join([literal(x["tab"]),array(x.get("position")),array(x.get("rotation")),
                                       str(x["transition"]),literal(x["follow"])])+")"

    steps=[]
    for item in plan:
        triggers=",".join("new Cue("+literal(t["event"])+","+str(t.get("delay",0))+","+action(t["action"])+")"
                          for t in item["triggers"])
        steps.append(f'new Beat({literal(item["title"])},{item["duration"]},{action(item["action"])},new Cue[]{{{triggers}}})')
    signals='anylabSignals.getOrDefault(key,0)'
    target='anylabLastAgent'
    if part.startswith("5"):
        target=('switch(key) {case "part" -> anylabLastPart; case "fragile" -> anylabLastFragile; '
                'case "manual" -> anylabLastManual; default -> anylabLastAgent;}')
    if part.startswith("6"):
        signals='key.equals("arrival") ? arrived : (режиссёрКадра instanceof Режиссёр ? ((Режиссёр)режиссёрКадра).signal(key) : 0)'
        driver='case "driver" -> кадрВодитель; ' if part=="6.2" else ''
        target=('switch(key) {'+driver+'case "hero" -> кадрМашина; case "tanker" -> бензовозТекущий; '
                'case "background" -> кадрФон; case "departing" -> кадрВыезд; default -> anylabLastAgent;}')
    source=Path(__file__).with_suffix(".java").read_text(encoding="utf-8")
    values={"BEATS":",".join(steps),"MARKER":literal(marker),"FINISH":literal(finish),
                      "TRACE":literal(trace),"CAMERA":camera,"VIEW2D":view2d,"VIEW3D":view3d,
            "ROTATION":literal(Path(trace).with_name("custom-rotation.csv")),
            "CUES":literal(Path(trace).with_name("custom-cues.csv")),
            "CADENCE":str(cadence),"SPEED":str(initial_speed),"SIGNALS":signals,"TARGET":target}
    return re.sub(r"@([A-Z0-9]+)@",lambda match:values[match[1]],source)


def apply_video_rotation(root):
    """AnyLogic's top-level 2D presentation cannot rotate. Rotate recorded 2D frames."""
    from bridge.media import find_encoder
    rows=[tuple(map(float,line.split(","))) for line in
          (root/"custom-rotation.csv").read_text(encoding="utf-8").splitlines()]
    if not any(start or end for _,start,end,_ in rows):
        return
    expression="0"
    for timestamp,start,end,duration in rows:
        u=f"clip((t-{timestamp:.6f})/{duration:.6f},0,1)" if duration else "1"
        angle=f"{start:.9f}+({end-start:.9f})*{u}*{u}*(3-2*{u})" if start!=end else f"{end:.9f}"
        expression=f"if(gte(t,{timestamp:.6f}),{angle},{expression})"
    video=root/"demo.mp4"
    rotated=root/"rotated.mp4"
    script=root/"rotation.ffmpeg"
    script.write_text(f"rotate=angle='{expression}':fillcolor=0x17202b",encoding="ascii")
    command=[find_encoder(),"-hide_banner","-loglevel","error","-y","-i",str(video)]
    encoding=["-c:v","libx264","-preset","veryfast","-crf","17",
              "-pix_fmt","yuv420p","-movflags","+faststart",str(rotated)]
    result=subprocess.run([*command,"-/filter:v",str(script),*encoding],capture_output=True)
    if result.returncode and b"Unrecognized option" in result.stderr:
        result=subprocess.run([*command,"-filter_script:v",str(script),*encoding],capture_output=True)
    result.check_returncode()
    rotated.replace(video)


def capture_manifest(root, plan, recording, fps, speed):
    points=[]
    trace=root/"custom-camera.csv"
    if trace.is_file():
        points=[float(s.split(",")[1]) for s in trace.read_text(encoding="utf-8").splitlines()]
    if len(points)!=len(plan) or not (root/"custom-finished").exists():
        raise RuntimeError("Сценарий камеры не дошёл до последнего этапа. Проверьте журнал AnyLogic.")
    apply_video_rotation(root)
    overview=next((t+step["duration"]*.5 for t,step in zip(points,plan)
                   if step["action"]["tab"]=="2d"),None)
    cue_log=root/"custom-cues.csv"
    cues=[{"step":int(i)+1,"event":event,"seconds":float(t)} for i,event,t in
          (line.split(",") for line in cue_log.read_text(encoding="utf-8").splitlines())] if cue_log.is_file() else []
    target=root/"tour.json"
    target.write_text(json.dumps({
        "live_single_run":True,"playback_speed":speed,"capture_fps":fps,
        "capture_backend":recording.get("backend"),"two_d_seconds":min(2,plan[0]["duration"]),
        "overview_timestamp":overview,
        "labels":[s["title"] for s in plan],"station_start_seconds":points,
        "station_hold_seconds":[s["duration"] for s in plan],"video_plan":plan,"trigger_hits":cues,
    },ensure_ascii=False,indent=2),encoding="utf-8")
    return target
