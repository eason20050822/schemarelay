"""Verify the original v1 manifest, including the archived verifier's own bytes."""

import hashlib
import json
import subprocess

from . import freeze_v1 as v1

ROOT, TAG = v1.ROOT, v1.TAG


def manifest():
    entries = v1.manifest()
    # Only the new data file is outside v1's scope. The new entrypoint is pinned by v2.
    entries.pop("corpus/hard_calls_v2.json", None)
    original = (ROOT / "freeze_v1.py").read_bytes().replace(b"\r\n", b"\n")
    entries["freeze.py"] = hashlib.sha256(original).hexdigest()
    return entries


def digest():
    entries = manifest()
    if entries != json.loads((ROOT / "freeze.json").read_bytes()):
        raise ValueError("v1 contract or protocol drift")
    return hashlib.sha256(json.dumps(entries, sort_keys=True).encode()).hexdigest()


def require_freeze():
    digest()
    git = ["git", "-C", str(ROOT.parent)]
    for rel in ("schemarelay/freeze.json", "docs/PROTOCOL.md"):
        expected = subprocess.check_output([*git, "show", f"{TAG}:{rel}"])
        if expected != (ROOT.parent / rel).read_bytes().replace(b"\r\n", b"\n"):
            raise ValueError("v1 tag mismatch")
    return subprocess.check_output([*git, "rev-parse", TAG + "^{commit}"], text=True).strip()
