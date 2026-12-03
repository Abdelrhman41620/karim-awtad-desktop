"""The local model offer — Ollama plus a 3B-class model, installed only on a yes.

Karim works offline on a small local model. Nothing here downloads on its own:
`status()` is a fast read, and `install()` runs only after the user answers the
one-line offer in the HUD. Windows is the shipped target; other systems just get
an honest "not supported here" instead of a half-install.

The model is Qwen2.5 3B (~1.9 GB): it fits a 16 GB laptop with no GPU and answers
a few tokens per second on CPU — fine for chat and commands, not for essays.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

OLLAMA_URL = "http://127.0.0.1:11434"
MODEL = "qwen2.5:3b"
MODEL_LABEL = "Qwen2.5 3B"
SETUP_URL = "https://ollama.com/download/OllamaSetup.exe"
_INSTALL_TIMEOUT_S = 900          # the installer itself
_PULL_TIMEOUT_S = 3600            # a slow line pulling ~1.9 GB
_SERVER_WAIT_S = 180


# ── Reads (fast, never raise) ───────────────────────────────────────────────────
def _api(path: str, timeout: float = 2.0):
    """GET one Ollama API path as JSON, or None when the server isn't answering."""
    try:
        with urllib.request.urlopen(OLLAMA_URL + path, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", "replace") or "{}")
    except Exception:  # noqa: BLE001 — a missing server is the normal first-run case
        return None


def ollama_exe() -> str:
    """Where Ollama's launcher lives, or "" when it isn't installed."""
    found = shutil.which("ollama")
    if found:
        return found
    local = os.environ.get("LOCALAPPDATA") or ""
    for candidate in (
        Path(local) / "Programs" / "Ollama" / "ollama.exe",
        Path(local) / "Programs" / "Ollama" / "ollama app.exe",
    ):
        try:
            if candidate.exists():
                return str(candidate)
        except Exception:  # noqa: BLE001
            pass
    return ""


def model_names() -> "list[str]":
    tags = _api("/api/tags") or {}
    out = []
    for row in tags.get("models") or []:
        name = str((row or {}).get("name") or (row or {}).get("model") or "")
        if name:
            out.append(name)
    return out


def _matches(name: str, wanted: str = MODEL) -> bool:
    """`wanted` matches a tag when it is the same model, with or without a longer
    tag suffix (`qwen2.5:3b` matches `qwen2.5:3b-instruct-q4_K_M`, not `qwen2.5:7b`)."""
    if not name:
        return False
    if name == wanted:
        return True
    base, _, tag = wanted.partition(":")
    other_base, _, other_tag = name.partition(":")
    if other_base != base:
        return False
    if not tag:
        return True
    return other_tag == tag or other_tag.startswith(tag + "-")


def model_present(names=None) -> bool:
    return any(_matches(n) for n in (names if names is not None else model_names()))


def status() -> dict:
    """Everything the HUD needs to word the offer in one line. Never raises."""
    exe = ollama_exe()
    tags = _api("/api/tags") if exe else None
    running = tags is not None
    names = [str((r or {}).get("name") or "") for r in (tags or {}).get("models") or []]
    return {
        "installed": bool(exe),
        "running": running,
        "server": OLLAMA_URL,
        "model": MODEL,
        "model_label": MODEL_LABEL,
        "model_present": model_present(names),
        "ready": bool(running and model_present(names)),
        "supported": os.name == "nt",
    }


# ── Install (only ever after the user says yes) ─────────────────────────────────
def _download(url: str, dest: Path, progress) -> "tuple[bool, str]":
    """Stream the installer to disk, reporting percent. Returns (ok, error)."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Karim-setup"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            last_pct = -5
            with dest.open("wb") as fh:
                while True:
                    chunk = resp.read(262144)
                    if not chunk:
                        break
                    fh.write(chunk)
                    done += len(chunk)
                    if total:
                        pct = int(done * 100 / total)
                        if pct >= last_pct + 5:
                            last_pct = pct
                            progress("downloading", percent=pct, bytes=done, total=total)
        if not dest.exists() or dest.stat().st_size < 1_000_000:
            return False, "the installer download came back too small"
        return True, ""
    except Exception as exc:  # noqa: BLE001
        return False, f"could not download Ollama: {exc}"


def _run_installer(exe: Path) -> "tuple[bool, str]":
    """Ollama ships an Inno Setup installer: silent, no restart, no prompts."""
    try:
        proc = subprocess.run(
            [str(exe), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-"],
            timeout=_INSTALL_TIMEOUT_S,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception as exc:  # noqa: BLE001
        return False, f"the Ollama installer did not finish: {exc}"
    if proc.returncode not in (0, 3010):        # 3010 = installed, reboot wanted
        return False, f"the Ollama installer stopped with code {proc.returncode}"
    return True, ""


def _start_server() -> None:
    """Bring the background server up when the installer left it stopped."""
    exe = ollama_exe()
    if not exe:
        return
    try:
        subprocess.Popen(
            [exe, "serve"] if exe.lower().endswith("ollama.exe") else [exe],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
            | getattr(subprocess, "DETACHED_PROCESS", 0),
        )
    except Exception:  # noqa: BLE001 — the installer usually starts it already
        pass


def _wait_for_server(seconds: int = _SERVER_WAIT_S) -> bool:
    deadline = time.time() + seconds
    while time.time() < deadline:
        if _api("/api/tags", timeout=3.0) is not None:
            return True
        _start_server()
        time.sleep(3)
    return False


def _pull(progress) -> "tuple[bool, str]":
    """Pull the model, streaming Ollama's own progress lines."""
    body = json.dumps({"name": MODEL, "stream": True}).encode()
    req = urllib.request.Request(
        OLLAMA_URL + "/api/pull", data=body, method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=_PULL_TIMEOUT_S) as resp:
            last_pct = -5
            for raw in resp:
                line = raw.decode("utf-8", "replace").strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except Exception:  # noqa: BLE001
                    continue
                if row.get("error"):
                    return False, str(row["error"])[:200]
                total = int(row.get("total") or 0)
                done = int(row.get("completed") or 0)
                if total:
                    pct = int(done * 100 / total)
                    if pct >= last_pct + 5:
                        last_pct = pct
                        progress("pulling", percent=pct, bytes=done, total=total,
                                 detail=str(row.get("status") or ""))
                elif row.get("status"):
                    progress("pulling", percent=-1, detail=str(row["status"]))
        return True, ""
    except Exception as exc:  # noqa: BLE001
        return False, f"could not pull {MODEL}: {exc}"


def _install_blocking(progress) -> "tuple[bool, str]":
    """Download, install, start, pull. Blocking — runs in an executor."""
    if os.name != "nt":
        return False, "the local model installer is Windows-only"

    if not ollama_exe():
        progress("downloading", percent=0, detail="starting the download")
        tmp = Path(tempfile.gettempdir()) / "OllamaSetup.exe"
        ok, err = _download(SETUP_URL, tmp, progress)
        if not ok:
            return False, err
        progress("installing", detail="installing Ollama")
        ok, err = _run_installer(tmp)
        try:
            tmp.unlink()
        except Exception:  # noqa: BLE001
            pass
        if not ok:
            return False, err

    progress("starting", detail="starting the local server")
    if not _wait_for_server():
        return False, "Ollama installed but its server did not answer on 127.0.0.1:11434"

    if not model_present():
        progress("pulling", percent=0, detail=f"downloading {MODEL_LABEL}")
        ok, err = _pull(progress)
        if not ok:
            return False, err

    # Point offline mode at it, so "offline" means this model and nothing else.
    try:
        from llm import groq_bridge
        groq_bridge.set_ollama_url(OLLAMA_URL)
        groq_bridge.set_offline_model(f"ollama:{MODEL}")
    except Exception as exc:  # noqa: BLE001 — the model still works from discovery
        print(f"[Local model] could not save the offline model setting: {exc}", flush=True)
    return True, ""


async def install(emit) -> None:
    """Run the install the user just agreed to, streaming `local_model` events."""
    import asyncio

    loop = asyncio.get_running_loop()

    def progress(stage: str, **kw) -> None:
        payload = {"stage": stage, "model": MODEL, "model_label": MODEL_LABEL, **kw}
        try:
            asyncio.run_coroutine_threadsafe(emit("local_model", payload), loop)
        except Exception:  # noqa: BLE001 — a closed loop at shutdown
            pass

    await emit("local_model", {"stage": "start", "model": MODEL, "model_label": MODEL_LABEL})
    print(f"[Local model] installing Ollama + {MODEL}", flush=True)
    try:
        ok, err = await loop.run_in_executor(None, _install_blocking, progress)
    except Exception as exc:  # noqa: BLE001
        ok, err = False, str(exc)
    if ok:
        print(f"[Local model] ready: {MODEL}", flush=True)
        await emit("local_model", {"stage": "done", "model": MODEL,
                                   "model_label": MODEL_LABEL, "ready": True})
    else:
        print(f"[Local model] failed: {err}", flush=True)
        await emit("local_model", {"stage": "error", "model": MODEL,
                                   "model_label": MODEL_LABEL, "error": str(err)[:300]})


async def offer(emit) -> None:
    """Say whether the local model is missing, so the HUD can ask once, in one line.

    Sends nothing when it is already ready — a machine with the model installed
    never sees the offer.
    """
    import asyncio

    try:
        st = await asyncio.get_running_loop().run_in_executor(None, status)
    except Exception:  # noqa: BLE001
        return
    if st.get("ready"):
        return
    await emit("local_model", {"stage": "offer", **st})
