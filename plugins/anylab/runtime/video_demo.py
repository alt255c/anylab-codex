"""Record a separate live simulation so a completed statistics run stays reproducible."""
import shutil
import time
from pathlib import Path
from xml.dom import minidom

import anylab
from bridge.anylogic import close_recording_run, direct, field, put


def presentation_copy(model, folder, three_d, speed=1, camera=None):
    shutil.copytree(model.parent, folder)
    target = folder / model.name
    doc = minidom.parse(str(target))
    simulations = doc.getElementsByTagName("SimulationExperiment")
    if not simulations:
        raise ValueError("Для видео нужен эксперимент Simulation в проекте")
    experiment = simulations[0]
    settings = direct(experiment, "PresentationProperties")[0]
    if field(settings,"ExecutionMode") != "realTimeScaled":
        put(settings,"ExecutionMode","realTimeScaled")
    put(settings,"RealTimeScale",str(speed))
    agent = next(a for a in doc.getElementsByTagName("ActiveObjectClass")
                 if field(a,"Id") == experiment.getAttribute("ActiveObjectClassId"))
    for viewport in agent.getElementsByTagName("Control"):
        if viewport.getAttribute("Type")=="Window3D":
            put(viewport,"MakeDefaultViewArea","true" if three_d else "false")
    if three_d:
        window = next((w for w in agent.getElementsByTagName("Control") if w.getAttribute("Type")=="Window3D"),None)
        if window is None:
            raise ValueError("В корневом агенте нет окна 3D. Выберите запись текущего вида.")
        if camera:
            selected = next(c for c in agent.getElementsByTagName("Camera3D") if field(c,"Name")==field(window,"Camera"))
            for key,value in camera.items():
                if key not in {"X","Y","Z","RotationX","RotationZ"} or not isinstance(value,(int,float)):
                    raise ValueError("Камера принимает числовые X, Y, Z, RotationX, RotationZ")
                put(selected,key,str(value))
    # Select a tab through the model's own navigation, preserving its window.
    startup=field(agent,"StartupCode")
    put(agent,"StartupCode",startup+"\nnavigate("+("view3D" if three_d else "viewLogic")+");")
    target.write_bytes(doc.toxml(encoding="utf-8"))
    return target, field(experiment,"Name")


def record_demo(model, root, files, seconds, three_d, minutes, speed=1, screenshot=False, camera=None, warmup=3):
    if not isinstance(speed,(int,float)) or not 0.1 <= speed <= 20:
        raise ValueError("Скорость демонстрации должна быть от 0,1 до 20")
    if not 0 <= warmup <= 60:
        raise ValueError("Ожидание наполнения сцены должно составлять 0–60 секунд")
    path,experiment = presentation_copy(Path(model),root/"video-project",three_d,speed,camera)
    evidence = anylab.run_model(path,root/"video-run",experiment,min(180,minutes*60),until="started",close=False)
    try:
        for _ in range(30):
            window=next((w for w in anylab.native(["windows"]) if evidence["project"] in w["title"]),None)
            if window:
                time.sleep(warmup)
                anylab.native(["record","--window",window["hwnd"],"--out",files/"demo.mp4","--seconds",seconds])
                if screenshot:
                    anylab.native(["capture","--window",window["hwnd"],"--out",files/"scene.png"])
                return
            time.sleep(.5)
        raise ValueError("Окно симуляции не появилось для записи")
    finally:
        close_recording_run(evidence,root/"video-run")


def tour_timing(seconds,full=False):
    """Spend most of the recording on assembly and the two packing routes."""
    two=min(15.0,seconds*.25)
    scale=(seconds-two)/84.0
    weights=[6,16,12,22,8,6,2] if full else [6,18,14,26,8,2]
    holds=[value*scale for value in weights]
    moves=[2*scale]*(len(weights)-1)
    starts=[two]
    for hold,move in zip(holds,moves): starts.append(starts[-1]+hold+move)
    return {"two_d_seconds":two,"holds":holds,"moves":moves,"starts":starts}


def record_tour(model, destination, seconds=96, speed=2, warmup=30, profile="hd", *, plan=None):
    """One live run: 2D first, then a camera travelling over the conveyor."""
    import json, os
    if profile not in {"hd", "light", "window"}:
        raise ValueError("Профиль видео: hd, light или window")
    if not isinstance(seconds,int) or not 10 <= seconds <= 150:
        raise ValueError("Продолжительность tour: 10–150 секунд")
    if not isinstance(speed,(int,float)) or not 0.1 <= speed <= 20:
        raise ValueError("Скорость tour: 0.1–20")
    if not isinstance(warmup,(int,float)) or not 0 <= warmup <= 120:
        raise ValueError("Ожидание наполнения сцены: 0–120 секунд")
    timing=tour_timing(seconds)
    from models import load, child, children
    root=Path(destination).resolve();root.mkdir(parents=True,exist_ok=False)
    path,experiment=presentation_copy(Path(model).resolve(strict=True),root/"video-project",False,speed)
    doc,model_xml=load(path)
    main=next(a for a in children(child(model_xml,"ActiveObjectClasses"),"ActiveObjectClass") if field(a,"Name")=="Main")
    if not any(field(a,"Name")=="Carton" for a in children(child(model_xml,"ActiveObjectClasses"),"ActiveObjectClass")):
        raise ValueError("Кинопроход tour настроен для конвейеров ЛР5")
    from conveyor import LineEditor
    from logic_view import add_logic_view
    add_logic_view(LineEditor(doc,model_xml,main))
    full=any(field(n,"Name")=="warehouseNetwork" for n in main.getElementsByTagName("Network"))
    timing=tour_timing(seconds,full)
    window=next(w for w in main.getElementsByTagName("Control") if w.getAttribute("Type")=="Window3D")
    put(child(model_xml,"Experiments/SimulationExperiment/ModelTimeProperties"),"FinalTime","36000")
    put(window,"FollowCamera","true")
    put(window,"FarClippingDistance","10000")
    # A fitted overview belongs only to the recording copy, not the ALP profile.
    areas={field(a,"Name"):a for a in children(child(main,"Areas"),"Area")}
    width=2700 if full else 1950
    for key,value in {"X":"-700","Y":"-400","Width":str(width),"Height":str(width*.6)}.items():
        put(areas["viewLogic"],key,value)
    put(areas["view3D"],"X","5000")
    put(window,"X","5000")
    zoom=1000.0/width
    # Keep operational initialization (including the real pallet inventory).
    # Recording setup only appends view settings; replacing StartupCode can
    # silently leave the loading line without supplies while manual flow runs.
    put(main,"StartupCode",field(main,"StartupCode")+"\nselectedViewArea=viewLogic; viewLogic.navigateTo(); getPresentation().setZoomAndPanningEnabled(false); panelGroup.setScale("+str(1/zoom)+"); panelGroup.setPos("+str(-700+width/2)+","+str(-400+20/zoom)+"); rectangle.setWidth(1000);")
    # Demonstration operates the same manual entry as the button; the delivered
    # model keeps Source.MANUAL and does not introduce an automatic arrival rate.
    put(main,"StartupCode",field(main,"StartupCode")+'''
class AnyLabDemoManualInput extends com.anylogic.engine.DynamicEvent {
 AnyLabDemoManualInput(){super(Main.this,20);}
 @Override public void execute(){source1.inject(1);new AnyLabDemoManualInput();}
}
new AnyLabDemoManualInput();
''')
    route=([[-590,470,230,35,-45],[-390,360,160,35,-45],[50,350,200,35,-45],[380,420,220,35,-45],[1060,450,210,35,-45],[1250,700,400,35,-45],[-500,1550,1300,35,-45]] if full else
           [[-180,430,230,35,-45],[-180,360,160,35,-45],[50,350,200,35,-45],[380,420,220,35,-45],[620,470,300,35,-45],[-350,1050,800,35,-45]])
    from video_plan import load_plan
    route,timing,chosen_plan=load_plan(model,route,timing,seconds)
    literal="new double[][]{"+",".join("{"+",".join(str(v) for v in row)+"}" for row in route)+"}"
    marker=root/"begin-tour"
    code="""
final double[] tourEpoch = {-1};
final boolean[] tour3D = {false};
final boolean[] tourDiagram = {false};
final double[][] tourRoute = ROUTE;
final double[] tourStarts = STARTS;
final double[] tourHolds = HOLDS;
getEngine().setRealTimeScale(12);
class AnyLabLiveCameraTour extends com.anylogic.engine.DynamicEvent {
    AnyLabLiveCameraTour() { super(Main.this, 0.15); }
    @Override public void execute() {
        if (tourEpoch[0] < 0 && java.nio.file.Files.exists(java.nio.file.Path.of(MARKER))) {
            getEngine().setRealTimeScale(SPEED);
            tourEpoch[0] = System.nanoTime() / 1e9;
        }
        if (tourEpoch[0] >= 0) {
            double elapsed = System.nanoTime() / 1e9 - tourEpoch[0];
            if (elapsed >= TWO*.54 && elapsed < TWO && !tourDiagram[0]) {
                anylabBlockDiagram.navigateTo();
                tourDiagram[0] = true;
            }
            if (elapsed >= DURATION+2.5) {
                viewLogic.setX(-700); viewLogic.setY(-400);
                viewLogic.setWidth(OVERVIEW); viewLogic.setHeight(OVERVIEW*.6);
                viewLogic.navigateTo(); selectedViewArea=viewLogic;
                panelGroup.setScale(OVERVIEW/1000.0);
                panelGroup.setPos(-700+OVERVIEW/2.0,-400+20*OVERVIEW/1000.0);
                return;
            }
            if (elapsed >= TWO) {
                if (!tour3D[0]) { panelGroup.setScale(1); navigate(view3D); tour3D[0] = true; }
                panelGroup.setPos(5500,20);
                int station=0;
                while(station<tourRoute.length-1 && elapsed>=tourStarts[station+1]) station++;
                int segment=Math.min(tourRoute.length-2,station);
                double move=station==tourRoute.length-1 ? 1 : tourStarts[station+1]-tourStarts[station]-tourHolds[station];
                double u=(station==tourRoute.length-1) ? 1 : Math.max(0,Math.min(1,(elapsed-tourStarts[station]-tourHolds[station])/move));
                u=u*u*(3-2*u);
                double[] v = new double[5];
                for(int k=0;k<5;k++) v[k]=tourRoute[segment][k]*(1-u)+tourRoute[segment+1][k]*u;
                camera.setPos(v[0],v[1],v[2]);
                camera.setRotationX(Math.toRadians(v[3]));
                camera.setRotationZ(Math.toRadians(v[4]));
                camera.update();
            }
            if (elapsed > DURATION+3) return;
        }
        new AnyLabLiveCameraTour();
    }
}
new AnyLabLiveCameraTour();
""".replace("ROUTE",literal).replace("STARTS","new double[]{"+",".join(map(str,timing["starts"]))+"}").replace("HOLDS","new double[]{"+",".join(map(str,timing["holds"]))+"}").replace("SPEED",str(speed)).replace("MARKER",json.dumps(str(marker),ensure_ascii=False)).replace("OVERVIEW",str(width)).replace("TWO",str(timing["two_d_seconds"])).replace("DURATION",str(seconds))
    if plan:
        from studio_video_editor import add_signals, compile_plan
        part="5.2" if full else "5.1"
        add_signals(main, LineEditor(doc,model_xml,main), part)
        code="\ngetEngine().setRealTimeScale(12);\n"+compile_plan(
            plan,part,marker,root/"custom-finished",root/"custom-camera.csv","camera","viewLogic","view3D",speed,.12)
    put(main,"StartupCode",field(main,"StartupCode")+code)
    path.write_bytes(doc.toxml(encoding="UTF-8"))
    evidence=anylab.run_model(path,root/"video-run",experiment,180,until="started",close=False)
    try:
        for _ in range(40):
            window=next((w for w in anylab.native(["windows"]) if evidence["project"] in w["title"]),None)
            if window:
                (root/"ready.json").write_text(json.dumps(window,ensure_ascii=False),encoding="utf-8")
                time.sleep(warmup)
                anylab.native(["capture","--window",window["hwnd"],"--out",root/"ready.png"])
                if os.environ.get("ANYLAB_TOUR_WAIT_FOR_START") == "1":
                    for _ in range(600):
                        if (root/"record-now").exists(): break
                        time.sleep(.2)
                    else: raise TimeoutError("Не получен сигнал начала записи")
                fps = 7 if profile == "light" else 20 if profile=="hd" else 12
                import math
                limit=math.ceil(sum(step["duration"] for step in plan))+10 if plan else seconds
                finish=["--finish-marker",root/"custom-finished"] if plan else []
                recording=anylab.native(["record", "--window", window["hwnd"], "--out", root/"demo.mp4",
                               "--seconds", limit, "--profile", profile, "--fps", fps,
                               "--start-marker",marker,*finish])
                if plan:
                    from studio_video_editor import capture_manifest
                    return {"video":str(root/"demo.mp4"),"tour":str(capture_manifest(root,plan,recording,fps,speed))}
                (root/"tour.json").write_text(json.dumps({"live_single_run":True,"capture_profile":profile,"capture_fps":fps,"capture_backend":recording.get("backend","unknown"),"seconds":seconds,"2d_seconds":timing["two_d_seconds"],"camera_route":route,"hold_seconds":timing["holds"],"station_start_seconds":timing["starts"],"warmup_wall_seconds":warmup,"warmup_speed":12,"playback_speed":speed,"angles_degrees":route[0][3:5],"agreed_plan":chosen_plan},indent=2),encoding="utf-8")
                return {"video":str(root/"demo.mp4"),"tour":str(root/"tour.json")}
            time.sleep(.5)
        raise RuntimeError("Окно записи не появилось")
    finally:
        close_recording_run(evidence,root/"video-run")
