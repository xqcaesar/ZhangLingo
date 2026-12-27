"""Launch ZhangLingo once in the system tray and optionally open its frameless app window."""

import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.request
import webbrowser

ROOT = Path(__file__).resolve().parent
ADDRESS = "http://127.0.0.1:17386/"


def running():
    try:
        with urllib.request.urlopen(ADDRESS + "api/status", timeout=0.6) as reply:
            return json.load(reply).get("service") == "zhanglingo"
    except Exception:
        return False


if not running():
    subprocess.Popen(
        [sys.executable, str(ROOT / "server.py")],
        cwd=ROOT,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )

if "--monitor" not in sys.argv:
    tab = ""
    for arg in sys.argv[1:]:
        if arg.startswith("--tab="):
            tab = arg.split("=", 1)[1].strip()
    target_url = ADDRESS + (f"#{tab}" if tab else "")
    for _ in range(50):
        if running():
            edge = (
                Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
                / "Microsoft/Edge/Application/msedge.exe"
            )
            if not edge.exists():
                edge = (
                    Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
                    / "Microsoft/Edge/Application/msedge.exe"
                )
            if edge.exists():
                subprocess.Popen([str(edge), "--app=" + target_url], creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                webbrowser.open(target_url)
            break
        time.sleep(0.2)
    else:
        ctypes.windll.user32.MessageBoxW(
            0,
            "ZhangLingo could not start. Please check port 17386 and data/service.log.",
            "ZhangLingo",
            16,
        )
