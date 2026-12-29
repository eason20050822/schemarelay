"""Study v2 runner. All inference requires a matching annotated tag and fixed binaries."""

import hashlib
import json
import os
import subprocess
from pathlib import Path

from ..core.schema import canonical
from ..corpus import contracts
from ..eval import server
from ..eval.archive import read, save, timestamp
from ..freeze import ROOT, digest, require_freeze
from ..tokens import TOKENIZER_SHA256, tokenizer
from . import hard, native, prefix

TAG = "v2-relay-freeze"
FILES = {"prefix": "v2_prefix_reachability.json", "hard": "v2_hard_repair.json"}
BASE = {
    "layers.json": "278378d875149c288b8ec6ed792ca1532add51db7adc07a76ab31fd5e2e14954",
    "real_llama_matrix.json": "c9a9bf6a3481c94e38131c038f80c2df0ca711fc2821c09f624f5b05c3e146ef",
    "real_llm_repair.json": "c33833bf1791323cdbf5aa4def7c568ad27b6ed69bc09f5fc863cce1c6fb8f96",
}
SERVER = "92b90e0cb66455502177d22ca9857c287c92a93a3e2755f0289796087297d7b8"
VERSION = "version: 1.2.0-dev (build 13731, commit 3c13a6e30)"
V1 = "2688446c081e9c33164d55236ebb8f50d684483d"


def manifest():
    for name, sha in BASE.items():
        if server._digest(ROOT.parent / "benchmarks" / name) != sha:
            raise ValueError("v1 archive changed: " + name)
    files = [
        *sorted((ROOT / "study").glob("*.py")),
        ROOT / "corpus/hard_calls_v2.json",
        ROOT / "freeze.py",
        ROOT.parent / "docs/PROTOCOL_V2.md",
    ]
    return {
        p.relative_to(ROOT.parent).as_posix(): hashlib.sha256(
            p.read_bytes().replace(b"\r\n", b"\n")
        ).hexdigest()
        for p in files
    }


def freeze():
    git = ["git", "-C", str(ROOT.parent)]
    if (
        require_freeze() != V1
        or subprocess.check_output([*git, "cat-file", "-t", TAG]).strip() != b"tag"
    ):
        raise ValueError("missing frozen studies")
    for path, sha in manifest().items():
        original = subprocess.check_output([*git, "show", f"{TAG}:{path}"])
        if hashlib.sha256(original).hexdigest() != sha:
            raise ValueError("changed v2 protocol: " + path)
    return subprocess.check_output([*git, "rev-parse", TAG + "^{commit}"], text=True).strip()


def header(study):
    return dict(
        study=study,
        tag=TAG,
        manifest=manifest(),
        v1_archives=BASE,
        v1_freeze=digest(),
        tokenizer_sha256=TOKENIZER_SHA256,
    )


def verify(data, study):
    session = data["session"]
    if (
        any(data[k] != v for k, v in header(study).items())
        or len(data["commit"]) != 40
        or session["version"] != VERSION
        or session["server_sha256"] != SERVER
        or session["sha256"] != server.WEIGHTS_SHA256
        or session["model"] != server.MODEL
        or session["sampling"] != server.SAMPLING
        or session["exit_code"] != 0
        or session["stopped"] is not True
        or not 0 < session["port"] <= 65535
        or len(session["alignment"]) != 2
        or any(
            tokenizer().encode(p["text"], add_special_tokens=False).ids != p["ids"]
            for p in session["alignment"]
        )
    ):
        raise ValueError("invalid protocol or session")
    if study == "hard":
        ids = set()
        for job, row in zip(hard.schedule(), data["rows"], strict=True):
            if canonical(hard.trial(job, recorded=row["turns"])) != canonical(row):
                raise ValueError("hard trial changed")
            for t in row["turns"]:
                if t["status"] == 200:
                    identifier = t["response"]["id"]
                    if not identifier or identifier in ids:
                        raise ValueError("missing or repeated completion ID")
                    ids.add(identifier)
        if data["summary"] != hard.summarize(data["rows"]):
            raise ValueError("hard statistics drift")
    else:
        results = prefix.evaluate(data["compilations"], data["masks"])
        if any(data[k] != v for k, v in results.items()):
            raise ValueError("prefix evidence drift")
    fingerprint = hashlib.sha256(
        canonical({k: v for k, v in data.items() if k != "sha256"}).encode()
    ).hexdigest()
    if data["sha256"] != fingerprint:
        raise ValueError("corrupt v2 archive")
    return data


def check(folder, study):
    return verify(read(folder / FILES[study]), study)


def perform(folder: Path, study, weights=None, binary=None, device="Vulkan0"):
    path = folder / FILES[study]
    if path.exists():
        raise FileExistsError("refuse to overwrite a study, specify --output or use --check")
    commit = freeze()
    weights = server._locate(weights, "SCHEMARELAY_GGUF", server.MODEL + ".gguf")
    binary = server._locate(binary, "SCHEMARELAY_SERVER", server._EXE)
    if server._digest(binary) != SERVER:
        raise ValueError("unexpected llama-server binary")
    native.verify(binary.parent)
    jobs = hard.schedule() if study == "hard" else list(contracts().values())
    session = dict(started=timestamp())
    data = dict(**header(study), commit=commit, session=session)
    rows = []
    folder.mkdir(parents=True, exist_ok=True)
    journal = path.with_suffix(".jsonl.part")
    with journal.open("x", encoding="utf8", newline="\n") as out:

        def append(item):
            out.write(json.dumps(item, ensure_ascii=False, allow_nan=False) + "\n")
            out.flush()
            os.fsync(out.fileno())

        try:
            with server.connect(session, weights, binary, device) as client:
                if session["version"] != VERSION:
                    raise ValueError("wrong backend version")
                print(study, session["device"], "port", session["port"], flush=True)
                for job in jobs:
                    row = (
                        hard.trial(job, client=client)
                        if study == "hard"
                        else prefix.compile_one(client, job)
                    )
                    rows.append(row)
                    append(row)
                    if len(rows) % 10 == 0 or len(rows) == 1:
                        print(f"{study} {len(rows)}/{len(jobs)}", flush=True)
        finally:
            session["finished"] = timestamp()
            append({"session": session})
    if study == "hard":
        data.update(rows=rows, summary=hard.summarize(rows))
    else:
        masks = prefix.measure(rows, binary, weights)
        data.update(compilations=rows, masks=masks, **prefix.evaluate(rows, masks))
    data["sha256"] = hashlib.sha256(canonical(data).encode()).hexdigest()
    verify(data, study)
    save(path, data)
    check(folder, study)
    journal.unlink()
    return data


def run(args):
    for study in FILES if args.study == "all" else [args.study]:
        if args.check:
            data = check(args.output, study)
        else:
            data = perform(args.output, study, args.weights, args.server, args.device)
        print(f"{study}: {len(data['rows'])} records verified · {data['commit'][:10]}", flush=True)
    return 0
