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
DEFAULT_HOST_ID = os.environ.get("CLOUDDESK_ID", "big")
DEFAULT_HOST_NAME = os.environ.get("CLOUDDESK_NAME", platform.node() or "DefaultName")
DEFAULT_FPS = 15
SCALE = 1
STUN_SERVER = "stun:stun.l.google.com:19302"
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
        "ArrowRight": Key.right, "Shift": Key.shift, "Control": Key.ctrl, "Alt": Key.alt,
    }
    return sp[k] if k in sp else (k if len(k) == 1 else None)


def apply_input(ev, mon):
    if not INPUT_OK:
        return
    kind = ev.get("kind")
    w, h, left, top = mon["width"], mon["height"], mon["left"], mon["top"]
    if kind in ("move", "down", "up"):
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
                        pc = RTCPeerConnection(RTCConfiguration(iceServers=[RTCIceServer(urls=[STUN_SERVER])]))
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
