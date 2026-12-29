"""Own one local llama.cpp process and retire only that process."""

from __future__ import annotations

import hashlib
import os
import secrets
import shutil
import signal
import socket
import subprocess
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx

from ..tokens import tokenizer

MODEL = "qwen2.5-coder-7b-instruct-q4_k_m"
WEIGHTS_SHA256 = "509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c"
HOST = "127.0.0.1"
SAMPLING = {"temperature": 0, "seed": 0, "max_tokens": 96, "stream": False}
_EXE = "llama-server.exe" if os.name == "nt" else "llama-server"


def _digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(4 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _locate(path: Path | None, env: str, filename: str) -> Path:
    explicit = path or os.environ.get(env)
    if explicit:
        return Path(explicit).expanduser().resolve(strict=True)
    roots = (Path.cwd(), Path(__file__).resolve().parents[2])
    for root in roots:
        for folder in (root / ".local", root / ".local/hop", root.parent / ".local/hop"):
            for sub in ("", "models", "llama"):
                candidate = folder / sub / filename
                if candidate.is_file():
                    return candidate.resolve()
    if filename == _EXE and (binary := shutil.which(_EXE)):
        return Path(binary).resolve()
    raise FileNotFoundError(f"{filename} missing, set {env}")


def _wait(client: httpx.Client, process: subprocess.Popen) -> None:
    deadline = time.monotonic() + 150
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"llama-server exited during startup ({process.returncode})")
        try:
            if client.get("/health", timeout=3).is_success:
                return
        except httpx.TransportError:
            pass
        time.sleep(0.25)
    raise TimeoutError("llama-server not ready after 150 s")


def _stop(process: subprocess.Popen) -> str:
    if process.poll() is not None:
        return "already exited"
    event = signal.CTRL_BREAK_EVENT if os.name == "nt" else signal.SIGINT
    try:
        process.send_signal(event)
        process.wait(timeout=20)
        return event.name
    except (OSError, subprocess.TimeoutExpired):
        if process.poll() is None:
            process.terminate()
        try:
            process.wait(timeout=10)
            return "terminate"
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=10)
            return "kill"


@contextmanager
def _owned(
    binary: Path, path: Path, device: str, info: dict
) -> Iterator[tuple[str, str, subprocess.Popen]]:
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.upper().startswith(("LLAMA_", "HF_", "OPENAI_", "GGML_", "LLM_", "SCHEMARELAY_"))
    }
    startup = None
    flags = 0
    if os.name == "nt":
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = subprocess.SW_HIDE
        flags = subprocess.CREATE_NEW_PROCESS_GROUP

    def probe(option: str) -> list[str]:
        probe = subprocess.run(
            [str(binary), option],
            env=env,
            startupinfo=startup,
            check=True,
            capture_output=True,
            timeout=30,
        )
        return (probe.stdout + probe.stderr).decode("utf-8", "replace").splitlines()

    version = next((s for s in probe("--version") if s.startswith("version:")), "unknown")
    label = "CPU"
    if device != "none":
        label = next(
            (
                s.strip().split(" (")[0]
                for s in probe("--list-devices")
                if s.strip().startswith(device + ":")
            ),
            "",
        )
        if not label:
            raise ValueError("Device unavailable, use --device none for CPU")
    settings = [
        "--offline",
        "--no-ui",
        "--no-slots",
        "--no-agent",
        "--parallel",
        "1",
        "--ctx-size",
        "8192",
        "--seed",
        "0",
        "--flash-attn",
        "on",
        "--cache-ram",
        "0",
        "--no-cache-prompt",
        "--threads",
        "4",
        "--device",
        device,
        "--gpu-layers",
        "0" if device == "none" else str(info["gpu_layers"]),
    ]
    info.update(
        backend="llama.cpp",
        version=version,
        server_sha256=_digest(binary),
        device=label,
        settings=settings,
    )
    with tempfile.TemporaryDirectory(prefix="schemarelay-") as tmp:
        key = secrets.token_urlsafe(32)
        secret = Path(tmp) / "key"
        secret.write_text(key + "\n", encoding="ascii")
        with socket.socket() as sock:
            sock.bind((HOST, 0))
            port = sock.getsockname()[1]
        command = [
            str(binary),
            "-m",
            path.name,
            "--alias",
            info["model"],
            "--host",
            HOST,
            "--port",
            str(port),
            "--api-key-file",
            str(secret),
            *settings,
        ]
        process = subprocess.Popen(
            command,
            cwd=path.parent,
            stdin=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            env=env,
            startupinfo=startup,
            creationflags=flags,
            start_new_session=os.name != "nt",
        )
        try:
            info["port"] = port
            yield f"http://{HOST}:{port}", key, process
        finally:
            info["shutdown"] = _stop(process)
            info["exit_code"] = process.returncode
            with socket.socket() as sock:
                sock.settimeout(1)
                info["stopped"] = process.poll() is not None and sock.connect_ex((HOST, port)) != 0
            if not info["stopped"]:
                raise RuntimeError("llama-server process or listening socket still active")


def free_memory():
    if not shutil.which("nvidia-smi"):
        return None
    try:
        text = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
            text=True,
            timeout=8,
        )
        return int(text.splitlines()[0])
    except (ValueError, IndexError, subprocess.SubprocessError, OSError):
        return None


def plan(device, info):
    if device == "none":
        info["gpu_layers"] = 0
        return device
    available = free_memory()
    for _ in range(24):
        if available is None or available >= 6000:
            break
        print(f"GPU headroom {available} MiB; waiting for other workloads", flush=True)
        time.sleep(5)
        available = free_memory()
    info["free_mib_before"] = available
    info["gpu_layers"] = (
        99 if available is None or available >= 6000 else min(24, max(0, (available - 1700) // 180))
    )
    return device if info["gpu_layers"] else "none"


@contextmanager
def connect(info, weights=None, server=None, device="Vulkan0"):
    path = _locate(weights, "SCHEMARELAY_GGUF", MODEL + ".gguf")
    binary = _locate(server, "SCHEMARELAY_SERVER", _EXE)
    if _digest(path) != WEIGHTS_SHA256:
        raise ValueError("wrong GGUF SHA-256")
    info.update(
        model=MODEL, sha256=WEIGHTS_SHA256, bytes=path.stat().st_size, sampling=SAMPLING.copy()
    )
    device = plan(device, info)
    start = time.perf_counter()
    with _owned(binary, path, device, info) as (url, key, child):
        with httpx.Client(
            base_url=url,
            trust_env=False,
            timeout=180,
            follow_redirects=False,
            headers={"Authorization": "Bearer " + key},
        ) as client:
            _wait(client, child)
            if MODEL not in {
                m["id"] for m in client.get("/v1/models").raise_for_status().json()["data"]
            }:
                raise ValueError("server model mismatch")
            info["startup_ms"] = round(1000 * (time.perf_counter() - start), 3)
            aligned = []
            for text in ('{"code":"abcde"}', "边界 🎯 / tool_42"):
                expected = tokenizer().encode(text, add_special_tokens=False).ids
                tokens = (
                    client.post("/tokenize", json={"content": text, "add_special": False})
                    .raise_for_status()
                    .json()["tokens"]
                )
                if tokens != expected:
                    raise ValueError("server tokenizer mismatch")
                aligned.append({"text": text, "ids": tokens})
            info["alignment"] = aligned
            yield client
