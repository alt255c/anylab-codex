"""Case design and analysis for the Lab 7 simulation study."""
from dataclasses import dataclass
from itertools import product
from math import ceil, sqrt
from statistics import mean, stdev

REVISION = 2
PILOT = 24
CONFIRMATION = 64
LONG_CONFIRMATION = 160
REPEATS = 4
RELATIVE_ERROR = .05
T95 = (
    12.706205,4.302653,3.182446,2.776445,2.570582,2.446912,2.364624,2.306004,2.262157,2.228139,
    2.200985,2.178813,2.160369,2.144787,2.131450,2.119905,2.109816,2.100922,2.093024,2.085963,
    2.079614,2.073873,2.068658,2.063899,2.059539,2.055529,2.051831,2.048407,2.045230,2.042272,
)

RULES = {6: ("FIFO", "SJF", "Приоритет", "Round Robin"),
         8: ("Случайный", "Round Robin", "Наименьшая загрузка", "Наименьшая очередь"),
         12: ("Холодный резерв", "Горячий резерв")}

LABELS = {
    "rate": "Входная интенсивность, 1/мин", "scale": "Множитель времени обработки",
    "servers": "Число серверов", "buffer": "Ёмкость очереди", "high": "Срочный поток, 1/мин",
    "low": "Обычный поток, 1/мин", "mix": "Доля длинных заданий", "rule": "Правило",
    "quantum": "Квант, мин", "net": "Сетевая задержка в одну сторону, мин",
    "upper": "Максимум ВМ", "threshold": "Порог запуска ВМ", "mtbf": "MTBF, мин",
    "mttr": "MTTR, мин", "sw": "Задержка переключения, мин",
}

# The one-factor study holds every setting besides its indicated factor fixed.
# The factorial design uses the Cartesian product of the two indicated levels.
DESIGNS = {
    1: (("rate", (.6,.8,.9)), (("rate", (.6,.9)), ("scale", (.8,1)))),
    2: (("servers", (2,3,4)), (("servers", (2,4)), ("rate", (1.1,1.8)))),
    3: (("buffer", (1,3,6)), (("buffer", (1,6)), ("rate", (.7,1.1)))),
    4: (("high", (.2,.3,.4)), (("high", (.2,.4)), ("low", (.35,.55)))),
    5: (("mix", (.10,.15,.25)), (("mix", (.10,.25)), ("scale", (.8,1)))),
    6: (("rule", (0,1,2,3)), (("rule", (0,3)), ("rate", (.35,.65)))),
    7: (("servers", (3,4,5)), (("servers", (3,5)), ("rate", (1.6,2.4)))),
    8: (("rule", (0,1,2,3)), (("rule", (0,3)), ("buffer", (10,30)))),
    9: (("net", (.01,.05,.10,.25)), (("net", (.01,.10)), ("servers", (2,4)))),
    10: (("threshold", (3,5,8)), (("threshold", (3,8)), ("upper", (3,8)))),
    11: (("mttr", (5,20,50)), (("mttr", (5,50)), ("servers", (2,3)))),
    12: (("servers", (0,1,2,3)), (("servers", (1,3)), ("rule", (0,1)))),
}

CRITERIA = {
    1: "Среднее время в системе + 4 × (1/множитель − 1).",
    2: "Среднее время в системе + 0,35 × число процессоров сверх двух.",
    3: "Доля отказов при входе + 0,01 × число мест в очереди.",
    4: "Сумма среднего ожидания обычных заданий, удвоенного ожидания срочных заданий и 4 × (1/множитель − 1).",
    5: "Среднее время в системе + 4 × (1/множитель − 1).",
    6: "Среднее время в системе + 0,002 мин × число переключений кванта на завершённое задание.",
    7: "Среднее время в системе + 0,35 × число процессоров сверх трёх.",
    8: "Среднее время в системе + 10 × доля потерь среди вышедших заявок + 0,02 × число мест в очереди.",
    9: "Среднее время ответа + 1 мин × число серверов сверх двух.",
    10: "Среднее время в системе + 0,25 × среднее число доступных ВМ + 5 × доля потерь среди вышедших заявок.",
    11: "Доля потерь среди вышедших заявок + 0,01 × число серверов сверх двух + 0,002 × (20/MTTR).",
    12: "Доля времени простоя + 0,001 × число резервов + 0,0005 × число резервов в горячем режиме.",
}


@dataclass(frozen=True)
class Run:
    label: str
    seed: int
    params: dict
    phase: str
    cell: int = 0
    repeat: int = 0
    levels: tuple = ()


def number(value, digits=4):
    return f"{value:.{digits}g}".replace(".",",")


def factor_label(variant, key):
    if key=="servers" and variant==12:
        return "Число резервов"
    return LABELS[key]


def level_text(variant, key, value):
    if key=="rule" and variant in RULES:
        return RULES[variant][value]
    return number(value)


def point_label(variant, levels):
    return " · ".join(f"{factor_label(variant,key)} = {level_text(variant,key,value)}" for key,value in levels)


def parameters(base, levels):
    changed=dict(levels)
    if "high" in changed or "low" in changed:
        high=changed.pop("high",base["rate"]*base["mix"])
        low=changed.pop("low",base["rate"]*(1-base["mix"]))
        changed.update(rate=high+low,mix=high/(high+low))
    return {**base,**changed}


def grid(*factors):
    keys, values = zip(*factors)
    return [tuple(zip(keys,combination)) for combination in product(*values)]


def candidates(variant):
    if variant in {1,4,5}: return grid(("scale",(.75,.85,1)))
    if variant==2: return grid(("servers",(2,3,4)))
    if variant==3: return grid(("buffer",(1,3,5,8)))
    if variant==6:
        return grid(("rule",(0,1,2))) + grid(("rule",(3,)),("quantum",(.1,.25,.5,1,2)))
    if variant==7: return grid(("servers",(3,4,5)))
    if variant==8: return grid(("rule",(0,1,2,3)),("buffer",(10,20,30)))
    if variant==9: return grid(("servers",(2,3,4)))
    if variant==10:
        return grid(("upper",(2,)),("threshold",(5,))) + grid(("upper",(5,8)),("threshold",(3,5,8)))
    if variant==11: return grid(("servers",(2,3)),("mttr",(10,20,30)))
    return grid(("servers",(0,)),("rule",(0,))) + grid(("servers",(1,2,3)),("rule",(0,1)))


def plan(variant, seed):
    from lab7 import cases
    legacy=cases(variant,seed)
    runs=[Run(label,value,params,"задание") for label,value,params in legacy]
    base=legacy[0][2]
    single, pair=DESIGNS[variant]
    phases=(("однофакторный",grid(single),REPEATS,10000),
            ("двухфакторный",grid(*pair),REPEATS,20000),
            ("оптимизация",candidates(variant),REPEATS,30000),
            ("пилот",[()],PILOT,40000))
    for phase,points,repeats,offset in phases:
        for i,levels in enumerate(points,1):
            label=point_label(variant,levels) if levels else "Основной режим"
            for j in range(1,repeats+1):
                runs.append(Run(label,(seed+offset+j)%2147483648,parameters(base,levels),phase,i,j,levels))
    return runs


def confirmation_plan(variant, seed, count=CONFIRMATION):
    from lab7 import cases
    base=cases(variant,seed)[0][2]
    return [Run("Основной режим",(seed+50000+i)%2147483648,base,"контроль точности",1,i)
            for i in range(1,count+1)]


def score(variant, run, row):
    p=run.params
    value=lambda i:float(row[f"r{i}"])
    response=value(5)
    increment=lambda base:p["servers"]-base
    speed=4*(1/p["scale"]-1)
    if variant in {1,5}: return response+speed
    if variant==2: return response+.35*increment(2)
    if variant==3: return value(25)+.01*p["buffer"]
    if variant==4: return value(18)+2*value(17)+speed
    if variant==6: return response+.002*value(10)/max(1,value(2))
    if variant==7: return response+.35*increment(3)
    if variant==9: return response+increment(2)
    if variant==12: return value(27)+.001*p["servers"]+.0005*p["servers"]*p["rule"]
    loss=value(1)/max(1,value(1)+value(2))
    if variant==8: return response+10*loss+.02*p["buffer"]
    if variant==10: return response+.25*value(11)+5*loss
    return loss+.01*increment(2)+.002*20/p["mttr"]


def result_by_cell(variant, runs, rows, phase):
    cells={}
    for run,row in zip(runs,rows,strict=True):
        if run.phase==phase:
            cells.setdefault(run.cell,[]).append((run,row))
    return [(items[0][0],len(items),mean(float(row["r5"]) for _,row in items),
             mean(score(variant,run,row) for run,row in items) if phase=="оптимизация" else None,
             mean(float(row["r24"]) for _,row in items)) for items in cells.values()]


def precision(runs, rows):
    values=[float(row["r5"]) for run,row in zip(runs,rows,strict=True) if run.phase=="пилот"]
    if len(values)!=PILOT:
        raise ValueError(f"ЛР7 · ожидалось {PILOT} независимых пилотных прогонов")
    average=mean(values)
    deviation=stdev(values)
    target=RELATIVE_ERROR*abs(average)
    half=T95[len(values)-2]*deviation/sqrt(len(values))
    needed=None
    if target:
        needed=next((n for n,critical in enumerate(T95,2) if critical*deviation/sqrt(n)<=target),None)
        if needed is None:
            # Above the tabulated range, t(0.975; 30) bounds the smaller
            # critical values from above.
            needed=max(len(T95)+2,ceil((T95[-1]*deviation/target)**2))
    return average,deviation,target,half,needed


def confirmation_interval(rows):
    values=[float(row["r5"]) for row in rows]
    if len(values) not in (CONFIRMATION,LONG_CONFIRMATION):
        raise ValueError("ЛР7 · контрольная серия неполна")
    average=mean(values)
    deviation=stdev(values)
    half=T95[-1]*deviation/sqrt(len(values))
    return average,deviation,half
