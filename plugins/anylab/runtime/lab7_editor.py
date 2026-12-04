"""Use the Main editor canvas as the source for Lab 7's report figure."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time

from PIL import Image

from bridge.anylogic import field
from capture_figures import capture_figure, digest, native_crop, validate_capture_figure
from diagram_routing import block_box
from models import child, children, load
from orthogonal_diagrams import xy
from projects import copy_atomic
from studio_editor import Editor

ORIGINAL = "Снимок редактора AnyLogic.png"
FIGURE = "Блок-схема AnyLogic.png"
AXIS_COLOR = (0, 87, 164)


def _show_main(hwnd, pid, diagnostic):
    import ctypes as c
    from ctypes import wintypes as w
    from bridge.media import bind, client_screen, editor_actions, frame, get_rect, maximize_editor, user

    user.SetProcessDpiAwarenessContext(c.c_void_p(-4))
    maximize_editor(hwnd)
    trees = []
    callback = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)

    @callback
    def find_tree(handle, _):
        name = c.create_unicode_buffer(50)
        user.GetClassNameW(handle, name, len(name))
        if name.value == "SysTreeView32" and user.IsWindowVisible(handle):
            trees.append(handle)
        return True

    user.EnumChildWindows(hwnd, find_tree, 0)
    if not trees:
        raise RuntimeError("В AnyLogic не найдено дерево проекта")
    tree = trees[0]
    send = bind(user, "SendMessageW", w.LPARAM, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
    model = send(tree, 0x110a, 0, 0)  # TVM_GETNEXTITEM, TVGN_ROOT
    send(tree, 0x1102, 2, model)  # TVM_EXPAND, TVE_EXPAND
    time.sleep(.4)
    main = send(tree, 0x110a, 4, model)  # TVGN_CHILD
    if not main:
        raise RuntimeError("В дереве проекта отсутствует Main")
    send(tree, 0x110b, 9, main)  # TVM_SELECTITEM, TVGN_CARET

    # SWT's workbench maximize button and the tree's open event need real clicks.
    # Send them only after the new editor becomes the foreground window.
    get_foreground = bind(user, "GetForegroundWindow", w.HWND)
    foreground = get_foreground()
    user.SetForegroundWindow(hwnd)
    if get_foreground() != hwnd:
        from bridge.media import get_pid, kernel
        attach = bind(user, "AttachThreadInput", w.BOOL, w.DWORD, w.DWORD, w.BOOL)
        other = get_pid(get_foreground(), None)
        current = kernel.GetCurrentThreadId()
        if other and attach(current, other, True):
            try:
                user.BringWindowToTop(hwnd)
                user.SetForegroundWindow(hwnd)
            finally:
                attach(current, other, False)
    cursor = w.POINT()
    user.GetPhysicalCursorPos(c.byref(cursor))
    tree_rect, origin = w.RECT(), w.POINT()
    get_rect(tree, c.byref(tree_rect))
    client_screen(hwnd, c.byref(origin))

    def click(x, y, count=1):
        if get_foreground() != hwnd:
            editor_actions(hwnd, pid, [{"kind": "double_click" if count==2 else "click",
                                        "x": x-origin.x, "y": y-origin.y}])
            return
        user.SetPhysicalCursorPos(x, y)
        for _ in range(count):
            user.mouse_event(2, 0, 0, 0, 0)
            user.mouse_event(4, 0, 0, 0, 0)
            time.sleep(.08)

    try:
        row_height = send(tree, 0x111c, 0, 0)  # TVM_GETITEMHEIGHT
        viewport = None
        for attempt in range(3):
            if attempt==0:
                # The tree can open Main via Enter without taking desktop focus.
                for message in (0x100,0x102,0x101):
                    send(tree,message,13,1)
            else:
                click(tree_rect.left+76, tree_rect.top+3*row_height//2, 2)
            for _ in range(10):
                time.sleep(.5)
                picture = frame(hwnd, pid)
                viewport = _canvas_axes(picture)
                if viewport:
                    break
            if viewport:
                break
        if not viewport:
            picture.save(diagnostic)
            raise RuntimeError("В AnyLogic не открылась схема Main")
        x, y, right = viewport
        pixels = picture.load()
        # Find the outlined maximize icon at the end of the editor's tab strip.
        for top in range(max(0,y-70),y-13):
            for left in range(right+8,min(right+70,picture.width-20)):
                for size in (10,12,15,16,20):
                    end = left+size-1
                    low = top+size-1
                    if all(pixels[x,row] == (0,0,0) for row in (top,low) for x in range(left,end+1)
                           ) and all(pixels[x,row] == (0,0,0) for x in (left,end) for row in range(top,low+1)):
                        click(origin.x+left+size//2, origin.y+top+size//2)
                        for _ in range(10):
                            time.sleep(.3)
                            picture = frame(hwnd, pid)
                            expanded = _canvas_axes(picture)
                            if expanded and expanded[2]-expanded[0] > right-x:
                                return
                        picture.save(diagnostic)
                        raise RuntimeError("В AnyLogic не удалось развернуть редактор схемы")
        picture.save(diagnostic)
        raise RuntimeError("В AnyLogic не найдена кнопка разворота редактора схемы")
    finally:
        user.SetPhysicalCursorPos(cursor.x, cursor.y)
        if foreground and foreground != hwnd and get_foreground() == hwnd:
            user.SetForegroundWindow(foreground)


def _canvas_axes(picture):
    pixels = picture.load()
    # The editor's blue coordinate axes locate (0,0) in a fresh 100% viewport.
    limit = min(picture.height//4, 160)
    lines = [[x for x in range(picture.width) if pixels[x,y] == AXIS_COLOR] for y in range(limit)]
    y = max(range(limit), key=lambda row: len(lines[row]))
    x = next((column-1 for column in lines[y] if column > 0
              and all(pixels[column-1,y+offset] == AXIS_COLOR for offset in range(8,28))), None)
    if x is None:
        return None
    right = x
    for column in range(x+1,picture.width):
        if pixels[column,y] in {AXIS_COLOR,(64,64,64)}:
            right = column
        elif column-right>5:
            break
    return x, y, right


def _diagram_crop(capture, blocks, bottom, labels_right):
    with Image.open(capture) as picture:
        picture = picture.convert("RGB")
    viewport = _canvas_axes(picture)
    if not viewport:
        raise ValueError("На снимке не открыта схема Main в редакторе AnyLogic")
    x, y, right = viewport
    boxes = [block_box(block) for block in blocks]
    bounds = [round(x+min(box[0] for box in boxes)-17), y+99,
              round(x+max(max(box[2] for box in boxes)+46,labels_right)), round(y+bottom)]
    if bounds[2] > right+12 or bounds[3] >= picture.height:
        raise ValueError(f"Схема Main не помещается в редакторе при масштабе 100%: {bounds}, область до x={right}")
    for left, top, right, low in boxes:
        # All of the native PML icons in this ALP use a blue fill.
        colored = sum(b-r > 33 and g-r > 12
                      for r,g,b in picture.crop((int(x+left),int(y+top),int(x+right),int(y+low))).getdata())
        if colored < 30:
            raise ValueError("На снимке редактора обрезан блок схемы Main")
    return bounds


def editor_figure(model, evidence, work):
    original = evidence / ORIGINAL
    figure = evidence / FIGURE
    proof = figure.with_name(figure.name+".figure.json")
    model_hash = digest(model)
    _, project = load(model)
    main = child(project, "ActiveObjectClasses/ActiveObjectClass")
    blocks = children(child(main, "EmbeddedObjects"), "EmbeddedObject")
    if not any(field(child(block,"ActiveObjectClass"),"ClassName")=="Wait" for block in blocks):
        raise ValueError("В этой модели ЛР7 отсутствуют блоки. Повторите подготовку модели.")
    bottom = max(block_box(block)[3]+17 for block in blocks)
    for event in children(child(main,"Events"),"Event"):
        bottom=max(bottom,xy(event)[1]+18)
    labels_right=0
    for label in children(child(main, "Presentation/Level/Presentation"), "Text"):
        if field(label,"Name").startswith("blockLabel7_"):
            labels_right=max(labels_right,xy(label)[0]+max(map(len,field(label,"Text").splitlines()),default=0)*8+16)
    try:
        receipt = json.loads(proof.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        receipt = {}
    box = None
    if receipt.get("modelSha256") == model_hash and original.is_file():
        try:
            box = _diagram_crop(original, blocks, bottom, labels_right)
            native_crop({"path": str(original), "box": box})
        except (OSError, ValueError):
            box = None
        if box and receipt.get("sources", [{}])[0].get("box") == box:
            try:
                validate_capture_figure(figure)
                return figure
            except (OSError, ValueError):
                pass  # The source is valid and can recreate an interrupted crop.
    if box is None:
        box = _capture_editor(model, evidence, work, blocks, bottom, labels_right)
    with TemporaryDirectory(prefix="anylab7-figure-") as temporary:
        staged = Path(temporary) / figure.name
        result = capture_figure([{"path": str(original), "box": box}], staged)
        staged_proof = staged.with_name(proof.name)
        content = {"kind": "anylogic-capture-figure", "sha256": digest(staged),
                   "sources": result["sources"], "modelSha256": model_hash}
        staged_proof.write_text(json.dumps(content, ensure_ascii=False, indent=2), encoding="utf-8")
        copy_atomic(staged, figure)
        copy_atomic(staged_proof, proof)
    validate_capture_figure(figure)
    return figure


def _capture_editor(model, evidence, work, blocks, bottom, labels_right):
    with TemporaryDirectory(prefix="anylab7-editor-") as temporary:
        folder = Path(temporary)
        editor = Editor(folder)
        capture = folder / ORIGINAL
        try:
            state = editor.open(model)
            if state["state"] == "waiting":
                state = editor.window()
            if state["state"] != "ready":
                raise RuntimeError("AnyLogic не открыл модель для снимка редактора")
            _show_main(state["hwnd"], editor.process.pid, work / "Редактор ЛР7 · диагностика.png")
            result = editor.capture(capture, [])
            if result["state"] != "captured":
                raise RuntimeError("Не удалось получить снимок редактора AnyLogic")
        finally:
            editor.close()
        try:
                box = _diagram_crop(capture, blocks, bottom, labels_right)
        except ValueError:
            copy_atomic(capture, work / "Редактор ЛР7 · диагностика.png")
            raise
        received = folder / (ORIGINAL+".capture.json")
        copy_atomic(capture, evidence / ORIGINAL)
        copy_atomic(received, evidence / received.name)
    return box
