"""Evidence journals are append-only. Recompute scores without network or weights."""

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from ..core.schema import canonical
from ..freeze import TAG, digest, require_freeze
from ..tokens import TOKENIZER_SHA256, tokenizer
from .layers import measure
from .protocol import matrix_stats, schedule, trial
from .server import MODEL, SAMPLING, WEIGHTS_SHA256, connect
from .stats import SEED, N, repair_stats

FILES = {
    "layers": "layers.json",
    "matrix": "real_llama_matrix.json",
    "repair": "real_llm_repair.json",
}


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf8", newline="\n") as out:
        json.dump(data, out, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        out.write("\n")


def header(study):
    return dict(study=study, tag=TAG, freeze=digest(), seed=SEED, resamples=N)


def layers(folder, check):
    path = folder / FILES["layers"]
    data = {**header("layers"), **measure()}
    if check:
        if read(path) != data:
            raise ValueError("layer evidence differs")
    else:
        save(path, data)
    print(f"{len(data['rows'])} paths, 240 probes, 6 conditions, 2 directions")
    return data


def summarize(study, rows):
    return matrix_stats(rows) if study == "matrix" else repair_stats(rows)


def validate(study, data):
    if (
        any(data[k] != v for k, v in header(study).items())
        or data["tokenizer_sha256"] != TOKENIZER_SHA256
        or not data["sessions"]
    ):
        raise ValueError("archive provenance mismatch")
    expected = 0
    for run in data["sessions"]:
        alignment = run["alignment"]
        if (
            run["sha256"] != WEIGHTS_SHA256
            or run["model"] != MODEL
            or run["sampling"] != SAMPLING
            or not run["stopped"]
            or run["port"] <= 0
            or len(alignment) != 2
            or run["offset"] != expected
            or run["count"] < 1
            or not run["server_sha256"]
            or any(
                tokenizer().encode(a["text"], add_special_tokens=False).ids != a["ids"]
                for a in alignment
            )
        ):
            raise ValueError("backend mismatch or missing shutdown record")
        expected += run["count"]
    if expected != len(data["rows"]):
        raise ValueError("incomplete session ranges")
    for job, row in zip(schedule(study), data["rows"], strict=True):
        if trial(study, job, recorded=row["turns"]) != row:
            raise ValueError("raw responses and derived scores disagree")
    if data["summary"] != summarize(study, data["rows"]):
        raise ValueError("summary or paired intervals differ")
    return data


def check_llama(folder, study):
    return validate(study, read(folder / FILES[study]))


def perform(folder: Path, study: str, check=False, **options):
    path = folder / FILES[study]
    jobs = schedule(study)
    if check:
        data = check_llama(folder, study)
        print(f"{study}: {len(jobs)} first turns verified with all follow-ups")
        return data
    if path.exists():
        raise FileExistsError("Use --check or select an unused --output directory")
    commit = require_freeze()
    folder.mkdir(parents=True, exist_ok=True)
    journal = path.with_suffix(".jsonl.part")
    sessions = []
    rows = []
    if journal.exists():
        for line in journal.read_text(encoding="utf8").splitlines():
            item = json.loads(line)
            if "session" in item:
                sessions.append(item["session"])
            else:
                if trial(study, jobs[len(rows)], recorded=item["turns"]) != item:
                    raise ValueError("invalid journal")
                rows.append(item)
        if sum(s["count"] for s in sessions) != len(rows):
            raise ValueError(
                "abrupt stop without session metadata. Retain journal, choose a new output"
            )
    with journal.open("a", encoding="utf8", newline="\n") as out:

        def append(item):
            out.write(canonical(item) + "\n")
            out.flush()
            os.fsync(out.fileno())

        info = dict(started=timestamp(), offset=len(rows))
        if len(rows) < len(jobs):
            try:
                with connect(info, **options) as client:
                    print(study, info["device"], "port", info["port"], flush=True)
                    for job in jobs[len(rows) :]:
                        row = trial(study, job, client=client)
                        append(row)
                        rows.append(row)
                        if len(rows) % 10 == 0 or len(rows) == 1:
                            print(f"{study} {len(rows)}/{len(jobs)}", flush=True)
            finally:
                if len(rows) > info["offset"] and info.get("stopped"):
                    info.update(count=len(rows) - info["offset"], finished=timestamp())
                    sessions.append(info)
                    append({"session": info})
    data = dict(
        **header(study),
        commit=commit,
        tokenizer_sha256=TOKENIZER_SHA256,
        rows=rows,
        sessions=sessions,
        summary=summarize(study, rows),
    )
    validate(study, data)
    save(path, data)
    journal.unlink()
    print(f"saved {path} · {len(rows)} jobs", flush=True)
    return data
