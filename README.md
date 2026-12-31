# CloudDesk

A lightweight, browser-based remote desktop powered by **WebRTC P2P**, **FastAPI**, and **Python** (`aiortc`, `mss`, `pynput`). It works across different networks (NAT traversal via STUN + TURN), renders the real Windows cursor onto the video stream, and supports relative mouse mode (**Pointer Lock**) for 3D games such as Roblox.

## Key Features
* **WebRTC P2P + TURN fallback** — low-latency video streaming (STUN) with reliable traversal across routers and NATs (ExpressTURN / self-hosted `coturn`).
* **Remote Cursor Rendering (Windows `ctypes`)** — draws the actual Windows cursor onto each BGRA frame before sending it over WebRTC.
* **Game Mouse (Pointer Lock)** — relative mouse movement mode (`move_rel` / `down_rel` / `up_rel`) for rotating the camera in 3D games.
* **HUD System Shortcuts** — one-click buttons for shortcuts commonly intercepted by the OS or browser: `Esc`, `Ctrl+Alt+Del`, `Ctrl+Shift+Esc`, `Win+L`, and `Paste text`.
* **Fullscreen Keyboard Lock** — `navigator.keyboard.lock()` forwards shortcuts like `Ctrl+S` directly to the remote PC (in Chromium-based browsers).
* **Authentication & Host Management** — account login/registration, unique `ACCOUNT_TOKEN`, editable PC names, and optional per-PC passwords.
* **Direct Agent Download** — the `/api/download/host` endpoint serves `clouddesk_host.py` directly from the server.

## Requirements
* **Server (`server.py`):** Python 3.10+, `fastapi`, `uvicorn`, `websockets`
* **Host (`clouddesk_host.py`):** **Python 3.12 specifically** (do **not** use older or newer versions—some native dependencies such as `aiortc` / `av` / `numpy` require 3.12 compatibility). On first launch, the script automatically installs `mss`, `psutil`, `websockets`, `aiortc`, `av`, `numpy`, and `pynput`.

## Quick Start

### 1. Run the Server (`server.py`)
```bash
pip install fastapi uvicorn websockets
uvicorn server:app --host 0.0.0.0 --port 8000
```
*(When deploying to platforms like Render, configure the environment variables below and place `clouddesk_host.py` in the same directory as `server.py` so the download button works.)*

### 2. Environment Variables (Server & Host)
| Variable | Description | Example |
| :--- | :--- | :--- |
| `STUN_SERVER` | STUN server URL | `stun:stun.l.google.com:19302` |
| `TURN_URL` | TURN server URL (must include `turn:` or `turns:`) | `turn:free.expressturn.com:3478` |
| `TURN_USER` | TURN username | `000000002114159317` |
| `TURN_PASS` | TURN password / credential | `your_turn_password` |
| `DB_API_URL` | Account database backend URL | `https://...` |
| `DB_API_SECRET` | Database API secret key | `your_secret` |
| `CLOUDDESK_WS` | (Host only) Relay WebSocket URL | `wss://clouddesk-lbdv.onrender.com/ws/host` |

### 3. Run the Host Agent (`clouddesk_host.py`)
1. Open the CloudDesk web dashboard, sign in, and copy your **Agent token** from **Settings → General**.
2. Download `clouddesk_host.py` and run it using **Python 3.12**:
   ```bash
   python3.12 clouddesk_host.py
   ```
   *(On Windows, you can also run `py -3.12 clouddesk_host.py`.)*
3. On first run, a one-time setup popup saves your configuration to `clouddesk_config.json` (token, PC ID, display name, and target FPS).

## 3D Games Mode (Roblox / Pointer Lock)
1. Once connected, click the **`Game Mouse`** button in the top-left HUD.
2. Your browser cursor will lock, and mouse movement will send relative deltas (`movementX`, `movementY`).
3. To release the local browser cursor, press your physical **`Esc`** key (this does not disconnect CloudDesk or open the in-game menu).
4. To send `Escape` to the remote PC (e.g., to open the Roblox menu), click the **`Esc`** button in the HUD.

## Troubleshooting
* **`404` when downloading `clouddesk_host.py`:** ensure `clouddesk_host.py` is located in the same folder as `server.py` on the server and perform a hard refresh (`Ctrl + F5`).
* **`ICE failed, add a TURN server`:** TURN is missing or misconfigured on either the server or the host. Confirm both use matching credentials and that `TURN_URL` starts with `turn:`.
* **`unsupported scheme`:** add the `turn:` prefix before the TURN server address (e.g., `turn:free.expressturn.com:3478`).
* **Remote cursor not visible:** make sure you are running the latest `clouddesk_host.py` on Windows with **Python 3.12** (cursor rendering uses `ctypes` `GetCursorInfo` + `DrawIconEx`).

## License
**Proprietary — All Rights Reserved.** Only **Konrad Durau (CodyTheLilDev)** and authorized members of the **CloudDesk Team** are permitted to use, modify, or distribute this software. See the [`LICENSE`](LICENSE) file for full details.
