"""Bounded synthesis for ad-hoc contracts. A caller can always supply --probes."""

import itertools
import re

from .schema import Unobservable, canonical, issues, validator


def examples(spec, depth=0):
    if depth > 6 or not isinstance(spec, dict):
        return [None]
    for name in ("const", "enum", "examples", "default"):
        if name in spec:
            return spec[name] if name in ("enum", "examples") else [spec[name]]
    for key in ("anyOf", "oneOf", "allOf"):
        if key in spec:
            return [x for item in spec[key] for x in examples(item, depth + 1)][:40]
    kind = spec.get("type", "object" if "properties" in spec else "string")
    if isinstance(kind, list):
        return [x for t in kind for x in examples({**spec, "type": t}, depth + 1)]
    if kind == "object":
        fields = spec.get("properties", {})
        keys = list(fields)
        choices = [examples(v, depth + 1)[:4] for v in fields.values()]
        return [dict(zip(keys, vs)) for vs in itertools.islice(itertools.product(*choices), 32)]
    if kind == "array":
        item = examples(spec.get("items", {}), depth + 1)[0]
        return [[item] * n for n in (min(1024, spec.get("minItems", 1)), 0, 2, 3)]
    if kind == "boolean":
        return [True, False]
    if kind == "null":
        return [None]
    if kind in ("integer", "number"):
        return [
            spec.get("minimum", 0),
            spec.get("exclusiveMinimum", 0) + 1,
            spec.get("maximum", 10),
            1,
            2,
            -1,
            spec.get("multipleOf", 1),
        ]
    pattern = spec.get("pattern", "")
    lengths = [spec.get("minLength", 1), spec.get("maxLength", 4), 2, 3, 4, 5, 0]
    raw = [lit * n for n in lengths if 0 <= n <= 1024 for lit in ("a", "A", "1")]
    return [s for s in raw if re.search(pattern, s)] or [""]


def generate(schema):
    validator(schema)
    values = examples(schema)
    valids = [v for v in values if not issues(schema, v)]
    if valids:
        base = valids[0]
        if isinstance(base, dict):
            values.extend([{}, {**base, "__extra__": True}])
            for key, field in schema.get("properties", {}).items():
                variants = examples(field) + [
                    None,
                    True,
                    0,
                    -1,
                    "",
                    "123",
                    "ABCDE",
                    "abcde",
                    [],
                    {},
                ]
                if isinstance(field, dict) and 0 <= field.get("maxLength", 99999) < 1024:
                    variants.append("a" * (field["maxLength"] + 1))
                values.append({k: v for k, v in base.items() if k != key})
                values.extend({**base, key: v} for v in variants)
    values.extend([None, {}, [], 42, "invalid"])
    unique = {canonical(v): v for v in values}
    ok, bad = [], []
    for item in unique.values():
        (bad if issues(schema, item) else ok).append(item)
    if not ok or not bad:
        raise Unobservable("bounded search could not produce both classes; pass --probes")
    return ok[:8] + bad[:64]
