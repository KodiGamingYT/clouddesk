import os
import sys
import asyncio
import json
import platform
import subprocess
import threading
import time
import tkinter as tk
from tkinter import messagebox

# === CONFIG (overridden by clouddesk_config.json) ===
RELAY_WS_URL = os.environ.get("CLOUDDESK_WS", "wss://clouddesk-lbdv.onrender.com/ws/host")
CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "clouddesk_config.json")
DEFAULT_HOST_ID = os.environ.get("CLOUDDESK_ID", "1")
DEFAULT_HOST_NAME = os.environ.get("CLOUDDESK_NAME", platform.node() or "DefaultName")
DEFAULT_FPS = 15
SCALE = 1
STUN_SERVER = os.environ.get("STUN_SERVER", "stun:stun.l.google.com:19302")
TURN_URL = os.environ.get("TURN_URL", "turn:free.expressturn.com:3478")
TURN_USER = os.environ.get("TURN_USER", "000000002114159317")
TURN_PASS = os.environ.get("TURN_PASS", "MF4SPt7PRtp3VGFJimsYLppmqyc=")
# ======================================================


def hide_console():
    if sys.platform == "win32":
        try:
            import ctypes
            hwnd = ctypes.windll.kernel32.GetConsoleWindow()
            if hwnd:
                ctypes.windll.user32.ShowWindow(hwnd, 0)
        except Exception:
            pass


def load_or_ask_config():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            if cfg.get("account_token") and cfg.get("fps"):
                return cfg
        except Exception:
            pass

    result = {}
    root = tk.Tk()
    root.title("CloudDesk One-Time Configuration")
    root.configure(bg="#0f172a")
    root.resizable(False, False)
    root.attributes("-topmost", True)
    root.after(200, lambda: root.attributes("-topmost", False))

    frame = tk.Frame(root, bg="#0f172a", padx=30, pady=20)
    frame.pack(fill="both", expand=True)

    tk.Label(
        frame, text="Welcome to CloudDesk Configurator", bg="#0f172a", fg="#f8fafc",
        font=("Segoe UI", 14, "bold")
    ).pack(pady=(0, 4))
    tk.Label(
        frame, text="Please enter your token from Settings and choose FPS. This popup will only show once.", bg="#0f172a", fg="#94a3b8",
        font=("Segoe UI", 9)
    ).pack(pady=(0, 14))

    def make_field(label, default=""):
        tk.Label(
            frame, text=label, bg="#0f172a", fg="#cbd5e1",
            font=("Segoe UI", 9, "bold"), anchor="w"
        ).pack(fill="x", pady=(8, 2))
        ent = tk.Entry(
            frame, bg="#1e293b", fg="#f8fafc", insertbackground="#f8fafc",
            relief="flat", font=("Segoe UI", 10), width=36
        )
        ent.pack(fill="x", ipady=6)
        if default:
            ent.insert(0, str(default))
        return ent

    tok_ent = make_field("ACCOUNT_TOKEN", os.environ.get("CLOUDDESK_TOKEN", ""))
    id_ent = make_field("HOST_ID", DEFAULT_HOST_ID)
    name_ent = make_field("HOST_NAME (leave empty for PC name)", "")
    fps_ent = make_field("FPS (e.g. 15 or 30)", DEFAULT_FPS)

    def on_save():
        tok = tok_ent.get().strip()
        hid = id_ent.get().strip() or DEFAULT_HOST_ID
        hname = name_ent.get().strip() or platform.node() or DEFAULT_HOST_NAME
        try:
            fps = max(1, min(60, int(fps_ent.get().strip())))
        except ValueError:
            messagebox.showerror("Error", "FPS must be a number (e.g. 15 or 30).")
            return
        if not tok:
            messagebox.showerror("Error", "Enter ACCOUNT_TOKEN from CloudDesk -> Settings.")
            return
        cfg = {
            "account_token": tok,
            "host_id": hid,
            "host_name": hname,
            "fps": fps,
        }
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
        result.update(cfg)
        root.destroy()

    tk.Button(
        frame, text="Save & Start", command=on_save,
        bg="#0284c7", fg="#ffffff", activebackground="#0369a1",
        relief="flat", font=("Segoe UI", 10, "bold"), cursor="hand2"
    ).pack(fill="x", pady=(20, 4), ipady=8)

    root.bind("<Return>", lambda e: on_save())
    root.mainloop()
    if not result:
        sys.exit(0)
    return result


config = load_or_ask_config()
hide_console()

REQUIRED = [
    ("mss", "mss"),
    ("psutil", "psutil"),
    ("websockets", "websockets"),
    ("aiortc", "aiortc"),
    ("av", "av"),
    ("numpy", "numpy"),
]

def ensure_deps():
    missing = []
    for mod, pkg in REQUIRED:
        try:
            __import__(mod)
        except ImportError:
            missing.append(pkg)
    if missing:
        subprocess.check_call(
            [sys.executable, "-m", "pip", "install", "--upgrade", *missing],
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
    try:
        import pynput  # noqa: F401
    except ImportError:
        try:
            subprocess.check_call(
                [sys.executable, "-m", "pip", "install", "pynput"],
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            )
        except Exception:
            pass

ensure_deps()

import av
import mss
import numpy as np
import psutil
import websockets
from aiortc import (
    RTCConfiguration,
    RTCIceServer,
    RTCPeerConnection,
    RTCSessionDescription,
    VideoStreamTrack,
)

try:
    from pynput.keyboard import Controller as KeyCtrl, Key
    from pynput.mouse import Button, Controller as MouseCtrl
    MOUSE = MouseCtrl()
    KEYB = KeyCtrl()
    INPUT_OK = True
except Exception:
    MOUSE = None
    KEYB = None
    INPUT_OK = False


# === Windows cursor drawing via ctypes ===
if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32

    CURSOR_SHOWING = 0x00000001
    DI_NORMAL = 0x0003
    BI_RGB = 0
    DIB_RGB_COLORS = 0

    class POINT(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    class CURSORINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("flags", wintypes.DWORD),
            ("hCursor", wintypes.HANDLE),
            ("ptScreenPos", POINT),
        ]

    class ICONINFO(ctypes.Structure):
        _fields_ = [
            ("fIcon", wintypes.BOOL),
            ("xHotspot", wintypes.DWORD),
            ("yHotspot", wintypes.DWORD),
            ("hbmMask", wintypes.HBITMAP),
            ("hbmColor", wintypes.HBITMAP),
        ]

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD),
            ("biWidth", wintypes.LONG),
            ("biHeight", wintypes.LONG),
            ("biPlanes", wintypes.WORD),
            ("biBitCount", wintypes.WORD),
            ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD),
            ("biXPelsPerMeter", wintypes.LONG),
            ("biYPelsPerMeter", wintypes.LONG),
            ("biClrUsed", wintypes.DWORD),
            ("biClrImportant", wintypes.DWORD),
        ]

    class BITMAPINFO(ctypes.Structure):
        _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]

    def draw_win_cursor(bgra, mon_left, mon_top):
        try:
            ci = CURSORINFO()
            ci.cbSize = ctypes.sizeof(CURSORINFO)
            if not user32.GetCursorInfo(ctypes.byref(ci)):
                return bgra
            if not (ci.flags & CURSOR_SHOWING) or not ci.hCursor:
                return bgra

            ii = ICONINFO()
            if not user32.GetIconInfo(ci.hCursor, ctypes.byref(ii)):
                return bgra

            try:
                hx, hy = int(ii.xHotspot), int(ii.yHotspot)
            finally:
                if ii.hbmColor:
                    gdi32.DeleteObject(ii.hbmColor)
                if ii.hbmMask:
                    gdi32.DeleteObject(ii.hbmMask)

            h_frame, w_frame = bgra.shape[:2]
            cx = int(ci.ptScreenPos.x) - mon_left - hx
            cy = int(ci.ptScreenPos.y) - mon_top - hy

            if cx >= w_frame or cy >= h_frame or cx + 32 <= 0 or cy + 32 <= 0:
                return bgra

            size = 32
            hdc_screen = user32.GetDC(0)
            hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)

            bmi = BITMAPINFO()
            bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
            bmi.bmiHeader.biWidth = size
            bmi.bmiHeader.biHeight = -size
            bmi.bmiHeader.biPlanes = 1
            bmi.bmiHeader.biBitCount = 32
            bmi.bmiHeader.biCompression = BI_RGB

            bits = ctypes.c_void_p()
            hbm = gdi32.CreateDIBSection(hdc_mem, ctypes.byref(bmi), DIB_RGB_COLORS, ctypes.byref(bits), None, 0)
            if not hbm or not bits:
                gdi32.DeleteDC(hdc_mem)
                user32.ReleaseDC(0, hdc_screen)
                return bgra

            old_bm = gdi32.SelectObject(hdc_mem, hbm)
            try:
                ctypes.memset(bits, 0, size * size * 4)
                user32.DrawIconEx(hdc_mem, 0, 0, ci.hCursor, size, size, 0, 0, DI_NORMAL)
                buf = (ctypes.c_ubyte * (size * size * 4)).from_address(bits.value)
                cur_img = np.frombuffer(buf, dtype=np.uint8).reshape((size, size, 4))
            finally:
                gdi32.SelectObject(hdc_mem, old_bm)
                gdi32.DeleteObject(hbm)
                gdi32.DeleteDC(hdc_mem)
                user32.ReleaseDC(0, hdc_screen)

            x1 = max(0, cx)
            y1 = max(0, cy)
            x2 = min(w_frame, cx + size)
            y2 = min(h_frame, cy + size)
            sx1 = x1 - cx
            sy1 = y1 - cy
            sx2 = sx1 + (x2 - x1)
            sy2 = sy1 + (y2 - y1)

            if x2 <= x1 or y2 <= y1:
                return bgra

            patch = cur_img[sy1:sy2, sx1:sx2]
            alpha = patch[:, :, 3:4].astype(np.float32) / 255.0

            if alpha.max() == 0.0:
                mask = (patch[:, :, :3].max(axis=2, keepdims=True) > 0).astype(np.float32)
                if mask.max() == 0.0:
                    return bgra
                alpha = mask

            out = bgra.copy() if not bgra.flags.writeable else bgra
            dst = out[y1:y2, x1:x2, :3].astype(np.float32)
            src = patch[:, :, :3].astype(np.float32)
            out[y1:y2, x1:x2, :3] = (src * alpha + dst * (1.0 - alpha)).astype(np.uint8)
            return out
        except Exception:
            return bgra
else:
    def draw_win_cursor(bgra, mon_left, mon_top):
        return bgra


def get_ice_servers():
    servers = [RTCIceServer(urls=[STUN_SERVER])]
    if TURN_URL:
        servers.append(
            RTCIceServer(
                urls=[TURN_URL],
                username=TURN_USER or None,
                credential=TURN_PASS or None,
            )
        )
    return servers


def show_toast(title, message, duration_ms=4000, accent="#22c55e"):
    if sys.platform == "darwin":
        print(f"[{title}] {message}")
        return

    def _run():
        try:
            win = tk.Tk()
            win.overrideredirect(True)
            win.attributes("-topmost", True)
            win.configure(bg="#0f172a")
            w, h = 290, 68
            sw = win.winfo_screenwidth()
            x = sw - w - 18
            y = 18
            win.geometry(f"{w}x{h}+{x}+{y}")

            bar = tk.Frame(win, bg=accent, width=5)
            bar.pack(side="left", fill="y")

            body = tk.Frame(win, bg="#0f172a", padx=12, pady=10)
            body.pack(side="left", fill="both", expand=True)

            tk.Label(body, text=title, bg="#0f172a", fg="#f8fafc", font=("Segoe UI", 10, "bold"), anchor="w").pack(fill="x")
            tk.Label(body, text=message, bg="#0f172a", fg="#94a3b8", font=("Segoe UI", 9), anchor="w").pack(fill="x", pady=(2, 0))

            win.after(duration_ms, win.destroy)
            win.mainloop()
        except Exception:
            pass

    threading.Thread(target=_run, daemon=True).start()


def get_sct():
    return mss.MSS() if hasattr(mss, "MSS") else mss.mss()


def detect_gpu():
    s = platform.system()
    try:
        if s == "Darwin":
            out = subprocess.check_output(["system_profiler", "SPDisplaysDataType"], text=True, stderr=subprocess.DEVNULL)
            for line in out.splitlines():
                if "Chipset Model:" in line:
                    return line.split(":", 1)[1].strip()
        elif s == "Windows":
            out = subprocess.check_output(
                ["wmic", "path", "win32_VideoController", "get", "name"],
                text=True,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            names = [l.strip() for l in out.splitlines() if l.strip() and l.strip().lower() != "name"]
            if names:
                return ", ".join(names)
    except Exception:
        pass
    return "Unknown GPU"


def collect_stats(cfg):
    ram_gb = round(psutil.virtual_memory().total / (1024 ** 3), 1)
    cpu_name = platform.processor() or f"{psutil.cpu_count(logical=True)} cores"
    return {
        "type": "register",
        "account_token": cfg["account_token"],
        "id": str(cfg["host_id"]),
        "name": cfg.get("host_name") or platform.node() or DEFAULT_HOST_NAME,
        "os": f"{platform.system()} {platform.release()}",
        "cpu": f"{cpu_name} ({psutil.cpu_count(logical=True)}T)",
        "ram": f"{ram_gb} GB",
        "gpu": detect_gpu(),
    }


def map_key(k):
    sp = {
        "Enter": Key.enter, "Backspace": Key.backspace, "Tab": Key.tab,
        "Escape": Key.esc, " ": Key.space, "Spacebar": Key.space,
        "ArrowUp": Key.up, "ArrowDown": Key.down, "ArrowLeft": Key.left,
        "ArrowRight": Key.right, "Shift": Key.shift, "Control": Key.ctrl,
        "Alt": Key.alt, "Meta": Key.cmd, "OS": Key.cmd,
    }
    return sp[k] if k in sp else (k if len(k) == 1 else None)


def apply_input(ev, mon):
    if not INPUT_OK:
        return
    kind = ev.get("kind")
    w, h, left, top = mon["width"], mon["height"], mon["left"], mon["top"]
    if kind == "move_rel":
        dx = int(ev.get("dx", 0))
        dy = int(ev.get("dy", 0))
        if dx or dy:
            try:
                MOUSE.move(dx, dy)
            except Exception:
                pass
    elif kind == "down_rel":
        btn = Button.right if ev.get("button") == "right" else Button.left
        try:
            MOUSE.press(btn)
        except Exception:
            pass
    elif kind == "up_rel":
        btn = Button.right if ev.get("button") == "right" else Button.left
        try:
            MOUSE.release(btn)
        except Exception:
            pass
    elif kind in ("move", "down", "up"):
        x = left + max(0.0, min(1.0, float(ev.get("x", 0.0)))) * w
        y = top + max(0.0, min(1.0, float(ev.get("y", 0.0)))) * h
        MOUSE.position = (x, y)
        btn = Button.right if ev.get("button") == "right" else Button.left
        if kind == "down":
            MOUSE.press(btn)
        elif kind == "up":
            MOUSE.release(btn)
    elif kind == "scroll":
        dx = int(ev.get("dx", 0))
        dy = int(ev.get("dy", 0))
        if dx or dy:
            try:
                MOUSE.scroll(dx, dy)
            except Exception:
                pass
    elif kind == "key_down":
        k = map_key(str(ev.get("key", "")))
        if k is not None:
            try:
                KEYB.press(k)
            except Exception:
                pass
    elif kind == "key_up":
        k = map_key(str(ev.get("key", "")))
        if k is not None:
            try:
                KEYB.release(k)
            except Exception:
                pass
    elif kind == "type_text":
        txt = str(ev.get("text", ""))
        if txt:
            try:
                KEYB.type(txt)
            except Exception:
                pass
    elif kind == "cad":
        try:
            with KEYB.pressed(Key.ctrl):
                with KEYB.pressed(Key.alt):
                    KEYB.press(Key.delete)
                    KEYB.release(Key.delete)
        except Exception:
            pass
    elif kind == "cse":
        try:
            with KEYB.pressed(Key.ctrl):
                with KEYB.pressed(Key.shift):
                    KEYB.press(Key.esc)
                    KEYB.release(Key.esc)
        except Exception:
            pass
    elif kind == "win_l":
        if sys.platform == "win32":
            try:
                ctypes.windll.user32.LockWorkStation()
            except Exception:
                pass
        else:
            try:
                with KEYB.pressed(Key.cmd):
                    KEYB.press("l")
                    KEYB.release("l")
            except Exception:
                pass


class ScreenTrack(VideoStreamTrack):
    def __init__(self, fps):
        super().__init__()
        self.sct = get_sct()
        self.mon = self.sct.monitors[1] if len(self.sct.monitors) > 1 else self.sct.monitors[0]
        self.interval = 1.0 / max(1, fps)
        self.last_t = 0.0
        self.idx_cache = {}

    async def recv(self):
        now = time.monotonic()
        wait = self.interval - (now - self.last_t)
        if wait > 0:
            await asyncio.sleep(wait)
        self.last_t = time.monotonic()
        pts, time_base = await self.next_timestamp()
        raw = await asyncio.to_thread(self.sct.grab, self.mon)
        arr = np.frombuffer(raw.bgra, dtype=np.uint8).reshape((raw.height, raw.width, 4))
        arr = draw_win_cursor(arr, self.mon["left"], self.mon["top"])
        if SCALE > 1:
            if isinstance(SCALE, int) or float(SCALE).is_integer():
                st = int(SCALE)
                bgra = arr[::st, ::st, :]
                h, w = bgra.shape[0] & ~1, bgra.shape[1] & ~1
                bgra = np.ascontiguousarray(bgra[:h, :w, :])
            else:
                nh = max(2, int(raw.height / SCALE) & ~1)
                nw = max(2, int(raw.width / SCALE) & ~1)
                key = (raw.height, raw.width, nh, nw)
                if key not in self.idx_cache:
                    self.idx_cache[key] = (
                        np.linspace(0, raw.height - 1, nh, dtype=np.int32),
                        np.linspace(0, raw.width - 1, nw, dtype=np.int32),
                    )
                iy, ix = self.idx_cache[key]
                bgra = np.ascontiguousarray(arr[iy[:, None], ix[None, :], :])
        else:
            h, w = raw.height & ~1, raw.width & ~1
            bgra = arr if (h == raw.height and w == raw.width) else np.ascontiguousarray(arr[:h, :w, :])
        frame = av.VideoFrame.from_ndarray(bgra, format="bgra")
        frame.pts = pts
        frame.time_base = time_base
        return frame


async def run_agent(cfg):
    stats = collect_stats(cfg)
    pcs = {}
    fps = int(cfg.get("fps", DEFAULT_FPS))
    while True:
        try:
            async with websockets.connect(
                RELAY_WS_URL, max_size=8 * 1024 * 1024, ping_interval=30, ping_timeout=60
            ) as ws:
                await ws.send(json.dumps(stats))
                show_toast("CloudDesk Online", f"{stats['name']} ({fps} FPS)", accent="#38bdf8")
                async for raw in ws:
                    msg = json.loads(raw)
                    if msg.get("type") == "error":
                        show_toast("CloudDesk Error", str(msg.get("message")), accent="#ef4444")
                        return
                    if msg.get("type") == "offer":
                        vid = msg["viewer_id"]
                        viewer_name = msg.get("username", "User")
                        if vid in pcs:
                            try:
                                await pcs[vid].close()
                            except Exception:
                                pass
                        pc = RTCPeerConnection(RTCConfiguration(iceServers=get_ice_servers()))
                        pcs[vid] = pc
                        track = ScreenTrack(fps)
                        pc.addTrack(track)

                        @pc.on("datachannel")
                        def on_dc(ch):
                            @ch.on("message")
                            def on_msg(data):
                                try:
                                    apply_input(json.loads(data), track.mon)
                                except Exception:
                                    pass

                        @pc.on("connectionstatechange")
                        async def on_state():
                            if pc.connectionState == "connected":
                                show_toast("CloudDesk", f"{viewer_name} connected", accent="#22c55e")
                            elif pc.connectionState in ("failed", "closed", "disconnected"):
                                if vid in pcs:
                                    pcs.pop(vid, None)
                                    show_toast("CloudDesk", f"{viewer_name} disconnected", accent="#f59e0b")
                                try:
                                    await pc.close()
                                except Exception:
                                    pass

                        await pc.setRemoteDescription(RTCSessionDescription(sdp=msg["sdp"], type=msg["sdp_type"]))
                        ans = await pc.createAnswer()
                        await pc.setLocalDescription(ans)
                        await ws.send(json.dumps({
                            "type": "answer",
                            "viewer_id": vid,
                            "sdp": pc.localDescription.sdp,
                            "sdp_type": pc.localDescription.type,
                        }))
        except Exception:
            await asyncio.sleep(2)


if __name__ == "__main__":
    asyncio.run(run_agent(config))
