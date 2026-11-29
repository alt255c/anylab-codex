"""Optional scenery placed off the process and road networks."""

FACTORY = {
    "display": [(24,44,45,12,0,20,"50775F"),(25,45,43,10,20,1,"B3D1B4")],
    "storage": [(88,y,38,13,0,36,"596D65") for y in (25,48,71)],
    "lights": [(x,25,3,3,0,40,"42515A") for x in (174,260,360)]
              + [(x-8,20,19,9,39,2,"F1DBA4") for x in (174,260,360)],
    "inspection": [(221,62,30,16,0,15,"587084"),(220,61,32,18,15,2,"ABBDC5")],
    "bins": [(x,92,10,11,0,12,color) for x,color in ((43,"5D884B"),(56,"9C7544"),(69,"577E96"))],
    "lockers": [(x,12,13,11,0,30,"476368") for x in (315,331,347)],
    "guard": [(x,111,3,3,0,11,"B28744") for x in (180,200,220,240)],
}

FORECOURT = {
    "lighting": [(x,565,4,4,0,32,"354F57") for x in (118,180)]
                + [(x-4,563,12,7,31,2,"FAE3AB") for x in (118,180)],
    "price_board": [(20,654,5,6,0,32,"334D53"),(17,653,18,5,20,12,"568E79")],
    "garden": [(18,y,15,12,.5,3,"527655") for y in (371,390,410)],
    "bike_rack": [(x,535,3,10,0,8,"718C8B") for x in (91,98,105)],
    "patio": [(x,566,13,13,0,7,"BEA17B") for x in (108,130,152)],
    "charger": [(22,611,6,8,0,16,"3A7C83"),(22,610,6,2,9,4,"9CD9D6")],
    "waste": [(x,583,6,6,0,9,color) for x,color in ((130,"618266"),(138,"7593A6"))],
    "service": [(28,667,8,7,0,14,"537D86")],
    "accessible": [(29,620,28,2,.15,.1,"75ACE0"),(29,636,28,2,.15,.1,"75ACE0")],
}


def place(catalog, fixture, addons):
    for name, shapes in catalog.items():
        if name in addons:
            for index, shape in enumerate(shapes):
                fixture(f"anylab_{name}_{index}",*shape)


def decorate_forecourt(fixture, addons):
    place(FORECOURT,fixture,addons)


def decorate_factory(main, fixture, addons):
    place(FACTORY,fixture,addons)
    if "staff_caps" not in addons:
        return
    from bridge.anylogic import field, put
    from models import child
    for figure in main.getElementsByTagName("Figure3D"):
        name=field(figure,"Name").lower()
        resource=child(figure,"ResourceReference")
        mesh=field(resource,"ClassName").lower() if resource else ""
        if not any(label in (name+" "+mesh) for label in ("worker","person","man_")):
            continue
        for mapping in figure.getElementsByTagName("ColorMapping"):
            if field(mapping,"Name") == "jumpsuit":
                put(mapping,"Color",str(0x397F58-2**24))
                break
