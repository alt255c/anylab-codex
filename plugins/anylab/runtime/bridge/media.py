"""Target-window capture for AnyLogic IDE and its Chromium animation windows."""
import ctypes as c
import hashlib
from ctypes import wintypes as w
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import time
import uuid


user = c.WinDLL("user32", use_last_error=True)
gdi = c.WinDLL("gdi32", use_last_error=True)
kernel = c.WinDLL("kernel32", use_last_error=True)


def bind(lib, name, result, *args):
    f = getattr(lib, name)
    f.argtypes = args
    f.restype = result
    return f


handle = w.HANDLE
ptr = c.c_void_p
get_dc = bind(user, "GetWindowDC", handle, w.HWND)
release_dc = bind(user, "ReleaseDC", c.c_int, w.HWND, handle)
mem_dc = bind(gdi, "CreateCompatibleDC", handle, handle)
bitmap = bind(gdi, "CreateCompatibleBitmap", handle, handle, c.c_int, c.c_int)
select = bind(gdi, "SelectObject", handle, handle, handle)
delete = bind(gdi, "DeleteObject", w.BOOL, handle)
delete_dc = bind(gdi, "DeleteDC", w.BOOL, handle)
dib = bind(gdi, "GetDIBits", c.c_int, handle, handle, w.UINT, w.UINT, ptr, ptr, w.UINT)
render = bind(user, "PrintWindow", w.BOOL, w.HWND, handle, w.UINT)
get_pid = bind(user, "GetWindowThreadProcessId", w.DWORD, w.HWND, c.POINTER(w.DWORD))
open_process = bind(kernel, "OpenProcess", handle, w.DWORD, w.BOOL, w.DWORD)
close = bind(kernel, "CloseHandle", w.BOOL, handle)
query_path = bind(kernel, "QueryFullProcessImageNameW", w.BOOL, handle, w.DWORD, w.LPWSTR, c.POINTER(w.DWORD))
get_rect = bind(user, "GetWindowRect", w.BOOL, w.HWND, c.POINTER(w.RECT))
get_client = bind(user, "GetClientRect", w.BOOL, w.HWND, c.POINTER(w.RECT))
client_screen = bind(user, "ClientToScreen", w.BOOL, w.HWND, c.POINTER(w.POINT))


def process_path(pid):
    h = open_process(0x1000, False, pid)
    if not h:
        return None
    try:
        buf = c.create_unicode_buffer(32768)
        size = w.DWORD(len(buf))
        if query_path(h, 0, buf, c.byref(size)):
            return Path(buf.value)
    finally:
        close(h)


def windows(home):
    found = []
    enum_fn = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)

    @enum_fn
    def visit(hwnd, data):
        n = user.GetWindowTextLengthW(hwnd)
        if n <= 0 or not user.IsWindowVisible(hwnd):
            return True
        pid = w.DWORD()
        get_pid(hwnd, c.byref(pid))
        exe = process_path(pid.value)
        if exe is None or not exe.is_relative_to(home):
            return True
        title = c.create_unicode_buffer(n + 1)
        user.GetWindowTextW(hwnd, title, n + 1)
        found.append(dict(hwnd=hwnd, pid=pid.value, title=title.value, executable=exe.name))
        return True

    user.EnumWindows(visit, 0)
    return found


def maximize_editor(hwnd):
    show=bind(user,"ShowWindowAsync",w.BOOL,w.HWND,c.c_int)
    if not user.IsZoomed(hwnd):
        show(hwnd,3)
        time.sleep(1)


def editor_actions(hwnd, pid, actions):
    """Send input to the editor's own controls, even when it is in the background."""
    if not isinstance(actions,list) or len(actions)>12:
        raise ValueError("Допустимо до 12 действий за снимок")
    owner=w.DWORD()
    get_pid(hwnd,c.byref(owner))
    if owner.value!=pid:
        raise ValueError("Окно не принадлежит выбранной модели")
    child_at=bind(user,"ChildWindowFromPointEx",w.HWND,w.HWND,w.POINT,w.UINT)
    to_client=bind(user,"ScreenToClient",w.BOOL,w.HWND,c.POINTER(w.POINT))
    post=bind(user,"PostMessageW",w.BOOL,w.HWND,w.UINT,w.WPARAM,w.LPARAM)
    maximize_editor(hwnd)
    rect,origin=w.RECT(),w.POINT()
    if not (get_client(hwnd,c.byref(rect)) and client_screen(hwnd,c.byref(origin))):
        raise OSError("Не удалось прочитать размеры редактора")
    keys={"Escape":0x1b,"Home":0x24,"End":0x23,"Up":0x26,"Down":0x28,"Left":0x25,
          "Right":0x27,"PageUp":0x21,"PageDown":0x22,"Enter":0x0d,"Tab":0x09}
    target=hwnd

    def send(window,message,param=0,position=0):
        get_pid(window,c.byref(owner))
        if owner.value!=pid or not post(window,message,param,position):
            raise RuntimeError("Не удалось отправить действие в окно редактора")

    def packed(x,y):
        return (x&0xffff)|((y&0xffff)<<16)

    for action in actions:
        kind=action.get("kind")
        if kind=="key" and action.get("key") in keys:
            code=keys[action["key"]]
            send(target,0x100,code,1)
            send(target,0x101,code,0xc0000001)
        elif kind in {"click","double_click","scroll"}:
            x,y=action.get("x"),action.get("y")
            if (type(x) is not int or type(y) is not int or not
                    (0<=x<rect.right and 0<=y<rect.bottom)):
                raise ValueError("Координаты должны быть внутри редактора")
            screen_x,screen_y=origin.x+x,origin.y+y
            target=hwnd
            while True:
                point=w.POINT(screen_x,screen_y)
                if not to_client(target,c.byref(point)):
                    raise RuntimeError("Не удалось найти элемент редактора")
                child=child_at(target,point,0x7)
                if not child or child==target:
                    break
                target=child
            if kind=="scroll":
                steps=action.get("steps",0)
                if type(steps) is not int or not -12<=steps<=12:
                    raise ValueError("Прокрутка должна быть в пределах ±12 делений")
                flags=8 if action.get("ctrl") is True else 0
                send(target,0x20a,packed(flags,steps*120),packed(screen_x,screen_y))
            else:
                position=packed(point.x,point.y)
                send(target,0x201,1,position)
                send(target,0x202,0,position)
                if kind=="double_click":
                    send(target,0x203,1,position)
                    send(target,0x202,0,position)
        else:
            raise ValueError("Допустимы click, double_click, scroll и перечисленные клавиши редактора")
        time.sleep(.25)
    time.sleep(.4)


def frame(hwnd, pid):
    # PW_RENDERFULLCONTENT includes Chromium's composited client surface.
    owner = w.DWORD()
    get_pid(hwnd, c.byref(owner))
    if owner.value != pid:
        raise ValueError("Восстановите окно AnyLogic и проверьте HWND.")
    if user.IsIconic(hwnd):
        # IDE launches or a desktop focus change can minimize the animation.
        # Restore only the already verified target HWND, never a different app.
        restore=bind(user,"ShowWindowAsync",w.BOOL,w.HWND,c.c_int)
        restore(hwnd,9)
        time.sleep(.3)
        if user.IsIconic(hwnd):
            raise ValueError("Не удалось восстановить выбранное окно AnyLogic.")
    rect, client, origin = w.RECT(), w.RECT(), w.POINT()
    if not (get_rect(hwnd, c.byref(rect)) and get_client(hwnd, c.byref(client))
            and client_screen(hwnd, c.byref(origin))):
        raise OSError("Не удалось прочитать границы окна.")
    width, height = rect.right - rect.left, rect.bottom - rect.top
    if width <= 0 or height <= 0 or width * height > 32_000_000:
        raise ValueError("Размер окна не подходит для записи.")
    dc = get_dc(hwnd)
    if not dc:
        raise OSError("GetWindowDC")
    mem = bmp = old = None
    try:
        mem = mem_dc(dc)
        bmp = bitmap(dc, width, height)
        if not (mem and bmp):
            raise OSError("CreateCompatibleBitmap")
        old = select(mem, bmp)
        rendered = False
        for attempt in range(3):
            if render(hwnd, mem, 2):
                rendered = True
                break
            time.sleep(.05)
        if not rendered:
            raise OSError("Windows не смогла отрисовать окно.")
        select(mem, old)
        old = None
        header = c.create_string_buffer(struct.pack("<IiiHHIIiiII", 40, width, -height, 1, 32, 0, 0, 0, 0, 0, 0))
        pixels = c.create_string_buffer(width * height * 4)
        if dib(mem, bmp, 0, height, pixels, header, 0) != height:
            raise OSError("GetDIBits")
    finally:
        if old:
            select(mem, old)
        if bmp:
            delete(bmp)
        if mem:
            delete_dc(mem)
        release_dc(hwnd, dc)
    from PIL import Image
    image = Image.frombytes("RGB", (width, height), pixels.raw, "raw", "BGRX")
    x, y = origin.x - rect.left, origin.y - rect.top
    return image.crop((x, y, x + client.right, y + client.bottom))


def find_encoder():
    exe = os.environ.get("ANYLAB_FFMPEG") or shutil.which("ffmpeg")
    if exe:
        return str(exe) if Path(exe).is_file() else None
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except (ImportError, RuntimeError):
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
        for root in (base / "Python", base / "Programs/Python"):
            files = sorted(root.glob("*/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg*.exe"))
            if files:
                return str(files[-1])
    return None


def encoder():
    exe = find_encoder()
    if not exe:
        raise ValueError("Установите imageio-ffmpeg или задайте ANYLAB_FFMPEG")
    return exe


def record(hwnd, pid, first, path, seconds, fps, profile="window", marker=None, finish=None):
    from PIL import Image, ImageOps

    canvas = {"hd": (1920, 1080), "light": (1120, 630)}.get(profile, first.size)
    width, height = canvas

    def fit(frame):
        return ImageOps.pad(frame, canvas, method=Image.Resampling.BILINEAR, color="white") if frame.size != canvas else frame

    cmd = [encoder(), "-hide_banner", "-loglevel", "error", "-n", "-f", "rawvideo",
           "-pixel_format", "rgb24", "-video_size", f"{width}x{height}", "-framerate", str(fps),
           "-i", "pipe:0", "-an", "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", "-c:v", "libx264",
           "-pix_fmt", "yuv420p", "-preset", "ultrafast", "-threads", "1" if profile == "light" else "2",
           "-crf", "16" if profile == "hd" else "21" if profile == "light" else "19",
           "-movflags", "+faststart", str(path)]
    process = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        if marker:
            marker.touch(exist_ok=False)
        start = time.monotonic()
        current = fit(first).tobytes()
        index=0
        while index < seconds * fps:
            if finish and finish.is_file():
                break
            time.sleep(max(0.0, start + index / fps - time.monotonic()))
            fresh=current
            if index:
                fresh=fit(frame(hwnd,pid)).tobytes()
            due=min(seconds*fps-1,max(index,int((time.monotonic()-start)*fps)))
            for _ in range(index,due):
                process.stdin.write(current)
            process.stdin.write(fresh)
            current=fresh
            index=due+1
        process.stdin.close()
        if process.wait(timeout=30):
            raise RuntimeError("FFmpeg завершился с ошибкой.")
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()


def record_graphics(hwnd, path, seconds, fps, marker, finish=None):
    """Use the window compositor when this FFmpeg ships Windows Graphics Capture."""
    program=encoder()
    filters=subprocess.run([program,"-hide_banner","-filters"],capture_output=True,check=True,timeout=10).stdout
    if b"gfxcapture" not in filters:
        return False
    source=f"gfxcapture=hwnd={hwnd}:capture_cursor=0:max_framerate={fps},hwdownload,format=bgra"
    # The first encoded frame is acknowledged before the start marker is issued.
    duration=seconds+1 if marker and not finish else seconds
    command=[program,"-hide_banner","-loglevel","error","-n","-stats_period","0.20","-progress","pipe:1",
             "-f","lavfi","-i",source,"-t",str(duration),"-an","-vf",
             "scale=1920:1080:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=bicubic,"
             "pad=1920:1080:(ow-iw)/2:(oh-ih)/2:white,format=yuv420p,setsar=1",
             "-c:v","libx264","-preset","superfast","-threads","3","-crf","16","-r",str(fps),
             "-fps_mode","cfr","-movflags","+faststart",str(path)]
    process=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    import threading
    started=threading.Event()
    elapsed=0

    def monitor():
        nonlocal elapsed
        for line in process.stdout:
            key, _, value=line.strip().partition(b"=")
            if key==b"frame" and value.isdigit() and int(value)>0:
                started.set()
            if key==b"out_time_us" and value.isdigit():
                elapsed=int(value)

    reader=threading.Thread(target=monitor,daemon=True)
    reader.start()
    try:
        if not started.wait(6):
            return False
        if marker:
            marker.touch(exist_ok=False)
        start=time.monotonic()
        reached_final=False
        if finish:
            deadline=start+seconds+5
            while process.poll() is None and time.monotonic()<deadline:
                if finish.is_file():
                    reached_final=True
                    time.sleep(.35)
                    try:
                        process.stdin.write(b"q\n")
                        process.stdin.flush()
                    except BrokenPipeError:
                        pass
                    break
                time.sleep(.1)
        if process.wait(timeout=15 if finish else seconds+30):
            raise RuntimeError("Ошибка захвата окна после начала записи")
        reader.join(timeout=1)
        expected=min(seconds,time.monotonic()-start) if reached_final else seconds
        if elapsed < (expected-2)*1_000_000:
            raise RuntimeError(f"Записано {elapsed/1_000_000:.1f} из {expected:.1f} с. Окно AnyLogic закрылось или захват прервался.")
        return True
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        reader.join(timeout=1)
        try:
            process.stdin.close()
        except BrokenPipeError:
            pass
        process.stdout.close()
        if not started.is_set():
            path.unlink(missing_ok=True)


def command(args, home):
    try:
        user.SetProcessDpiAwarenessContext(c.c_void_p(-4))
    except AttributeError:
        user.SetProcessDPIAware()
    rows = windows(home)
    if args.cmd == "windows":
        print(json.dumps(rows, ensure_ascii=False))
        return 0
    window = next((r for r in rows if r["hwnd"] == args.window), None)
    if not window:
        raise ValueError("HWND отсутствует в выводе windows для выбранной установки AnyLogic.")
    out = Path(args.out).resolve()
    suffix = ".mp4" if args.cmd == "record" else ".png"
    if out.suffix.lower() != suffix or out.exists():
        raise ValueError("Укажите новый файл с расширением " + suffix)
    out.parent.mkdir(exist_ok=True, parents=True)
    temp = out.with_name("." + uuid.uuid4().hex + suffix)
    try:
        profile = getattr(args, "profile", "window")
        if args.cmd == "record" and profile == "hd":
            show = bind(user, "ShowWindowAsync", w.BOOL, w.HWND, c.c_int)
            show(args.window, 3)
            time.sleep(.5)
        backend=None
        if args.cmd == "record":
            finish=args.finish_marker
            limit=2500 if finish else 900
            if not (1 <= args.seconds <= limit and 1 <= args.fps <= 60):
                raise ValueError(f"Допустимая длительность 1..{limit} секунд, частота 1..60 кадров/с.")
            marker=args.start_marker
            if marker and marker.exists():
                raise ValueError("Маркер записи уже существует")
            if profile=="hd" and os.environ.get("ANYLAB_GRAPHICS_CAPTURE")!="0":
                if record_graphics(args.window,temp,args.seconds,args.fps,marker,finish):
                    backend="windows-graphics-capture"
        if backend:
            dimensions=(1920,1080)
        else:
            shot = frame(args.window, window["pid"])
            if shot.width < 4 or shot.height < 4 or all(lo == hi for lo, hi in shot.getextrema()):
                raise ValueError("Windows вернула пустой кадр. Восстановите окно и дождитесь анимации.")
            dimensions=shot.size
        if args.cmd == "record":
            if not backend:
                record(args.window, window["pid"], shot, temp, args.seconds, args.fps, profile,marker,finish)
                backend="print-window"
        else:
            shot.save(temp, "PNG")
        temp.rename(out)
        if args.cmd == "capture":
            out.with_name(out.name + ".capture.json").write_text(json.dumps({
                "kind": "anylogic-window-capture", "file": str(out),
                "sha256": hashlib.sha256(out.read_bytes()).hexdigest(),
                "window": window, "dimensions": shot.size,
            }, ensure_ascii=False, indent=2), encoding="utf8")
    finally:
        temp.unlink(missing_ok=True)
    result=dict(file=str(out), window=window, dimensions=dimensions)
    if backend:
        result["backend"]=backend
    print(json.dumps(result, ensure_ascii=False))
    return 0
