"""Replay identical values at each boundary, including after a rejection."""

from dataclasses import dataclass

from ..proxy import Fixture, discover, rpc, tool
from .schema import Unobservable, evaluate, validator

PATHS = {
    "request": ("source", "proxy", "client", "decoder", "server"),
    "response": ("source", "proxy", "client"),
}
PRESETS = ("healthy", "equivalent", "strip", "tighten", "stale", "skip")
STATES = ("CORRECT_ACCEPT", "CORRECT_REJECT", "FALSE_ACCEPT", "FALSE_REJECT", "UNCHECKED")
BAD = {"FALSE_ACCEPT", "FALSE_REJECT", "UNCHECKED"}


def state(valid, accepted):
    if accepted is None:
        return "UNCHECKED"
    return ("CORRECT_" if accepted == valid else "FALSE_") + ("ACCEPT" if accepted else "REJECT")


@dataclass
class Stage:
    name: str
    declared: dict | None
    mode: str = "replay"
    cached: object = None

    def check(self, value, valid):
        if self.declared is None or self.mode == "skipped":
            return dict(
                status="UNCHECKED",
                errors=[],
                reason="missing" if self.declared is None else "skipped",
            )
        try:
            errors = evaluate(self.cached or validator(self.declared), value)
        except Unobservable as exc:
            return dict(status="UNCHECKED", errors=[], reason=str(exc))
        return dict(status=state(valid, not errors), errors=errors)

    def describe(self):
        desc = dict(name=self.name, declared=self.declared, mode=self.mode)
        if self.cached is not None:
            desc["effective"] = self.cached.schema
        return desc


def build(source, direction, preset, observed):
    if direction not in PATHS or preset not in (*PRESETS, "pattern-first", "stdio"):
        raise ValueError("unknown direction or proxy")
    key = "inputSchema" if direction == "request" else "outputSchema"
    spec = source.get(key)
    if spec is None:
        raise Unobservable(f"source has no {key}")
    validator(spec)
    f = Fixture(source, preset, direction)
    after = observed if observed is not None else discover(f.handle, source["name"])
    mirrored = after.get(key)
    loss = []
    if mirrored is None:
        loss.append(key)
    if direction == "response" and "annotations" in source and "annotations" not in after:
        loss.append("annotations")
    stages = [Stage("source", spec, "oracle"), Stage("proxy", mirrored, "listed")]
    if mirrored is not None and not isinstance(mirrored, dict):
        raise Unobservable("MCP tool schema must be an object")
    adapted = mirrored
    if preset == "tighten" and mirrored is not None:
        adapted = {**mirrored, "maxProperties": 0}
    client = Stage("client", adapted)
    if preset == "stale":
        if not adapted or not adapted.get("$id"):
            raise ValueError("stale preset requires a schema with $id")
        # Actual dictionary lookup using the old, less restrictive registration.
        prior = {"$id": adapted["$id"], "type": "object"}
        cache = {prior["$id"]: validator(prior)}
        client.cached = cache.setdefault(adapted["$id"], validator(adapted))
        client.mode = "id-cache"
    stages.append(client)
    if direction == "request":
        grammar = adapted
        if preset == "pattern-first" and grammar:
            grammar = {
                **grammar,
                "properties": {
                    k: {a: b for a, b in v.items() if a not in ("minLength", "maxLength")}
                    if isinstance(v, dict) and "pattern" in v
                    else v
                    for k, v in grammar.get("properties", {}).items()
                },
            }
        stages.extend(
            (
                Stage("decoder", grammar, "injected" if preset == "pattern-first" else "shadow"),
                Stage("server", spec),
            )
        )
    elif preset == "pattern-first":
        raise ValueError("no decoder on response path")
    if preset == "skip":
        stages[-1].mode = "skipped"
    return stages, loss, f


def trace(
    schema,
    values,
    direction="request",
    preset="healthy",
    *,
    name="relay",
    observed=None,
    source=None,
    backend=None,
):
    """External MCP discovery never invokes tools/call. Fixture payloads use actual echo RPC."""
    source = source if source is not None else tool(schema, name)
    stages, loss, fixture = build(source, direction, preset, observed)
    if backend and direction != "request":
        raise ValueError("--backend is only available on the request path")
    if backend:
        stages[3].mode = "llama.cpp"
    rows = []
    for i, value in enumerate(values):
        if direction == "response" and observed is None:
            msg = rpc("tools/call", {"name": source["name"], "arguments": value}, 100 + i)
            value = fixture.handle(msg)["result"]["structuredContent"]
        errors = evaluate(validator(stages[0].declared), value)
        valid = not errors
        checks = []
        for stage in stages:
            if stage.mode == "llama.cpp" and stage.declared is not None:
                checks.append(backend(stage.declared, value, valid))
            else:
                checks.append(stage.check(value, valid))
        failed = next(
            (
                i
                for i, c in enumerate(checks)
                if c["status"] in ("FALSE_ACCEPT", "FALSE_REJECT")
                or c.get("reason") in ("missing", "skipped")
            ),
            None,
        )
        if loss:
            failed = 1
        first = stages[failed].name if failed is not None else None
        symptoms = errors or (checks[failed]["errors"] if failed is not None else [])
        path = symptoms[0]["path"] if symptoms else ("/" + loss[0] if loss else "")
        rows.append(dict(value=value, valid=valid, checks=checks, first=first, path=path))
    if not rows:
        raise ValueError("empty probe set")
    first = next((s.name for s in stages if any(r["first"] == s.name for r in rows)), None)
    return dict(
        direction=direction,
        preset=preset,
        tool=source["name"],
        first=first,
        loss=loss,
        layers=[s.describe() for s in stages],
        probes=rows,
    )


def blocked(result):
    if result["loss"]:
        return True
    return any(
        c["status"] in ("FALSE_ACCEPT", "FALSE_REJECT") or c.get("reason") in ("missing", "skipped")
        for row in result["probes"]
        for c in row["checks"]
    )
