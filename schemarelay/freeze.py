"""Hash source, probes and protocol independently of line endings and branch name."""

import hashlib
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TAG = "v1-relay-freeze"


def manifest():
    files = [ROOT / k for k in ("tokens.py", "freeze.py", "proxy.py", "qwen-tokenizer.json.gz")]
    files.extend(
        p
        for d in ("corpus", "core", "eval")
        for p in (ROOT / d).rglob("*")
        if p.suffix in (".py", ".json")
    )
    return {
        p.relative_to(ROOT).as_posix(): hashlib.sha256(
            p.read_bytes() if p.suffix == ".gz" else p.read_bytes().replace(b"\r\n", b"\n")
        ).hexdigest()
        for p in sorted(files)
    }


def digest():
    expected = json.loads((ROOT / "freeze.json").read_text(encoding="utf8"))
    if manifest() != expected:
        raise ValueError("frozen corpus or protocol files changed")
    return hashlib.sha256(json.dumps(expected, sort_keys=True).encode()).hexdigest()


def require_freeze():
    digest()
    cmd = ["git", "-C", str(ROOT.parent)]
    path = "schemarelay/freeze.json"
    frozen = subprocess.check_output([*cmd, "show", f"{TAG}:{path}"])
    protocol = subprocess.check_output([*cmd, "show", f"{TAG}:docs/PROTOCOL.md"])
    if json.loads(frozen) != manifest() or protocol != (
        ROOT.parent / "docs/PROTOCOL.md"
    ).read_bytes().replace(b"\r\n", b"\n"):
        raise ValueError("refusing inference without the original protocol and tag")
    return subprocess.check_output([*cmd, "rev-parse", TAG + "^{commit}"], text=True).strip()
