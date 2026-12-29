"""Draft 2020-12 oracle. No remote document resolution or coercion."""

import json
from functools import lru_cache

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from referencing import Registry

DIALECT = "https://json-schema.org/draft/2020-12/schema"


class Unobservable(ValueError):
    """No reliable verdict for this contract."""


def strict_json(text: str):
    def unique(items):
        obj = dict(items)
        if len(items) != len(obj):
            raise ValueError("duplicate JSON key")
        return obj

    def invalid(token):
        raise ValueError(f"non-finite number {token}")

    value = json.loads(text, object_pairs_hook=unique, parse_constant=invalid)
    json.dumps(value, allow_nan=False)
    return value


def canonical(value) -> str:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def pointer(parts) -> str:
    return "".join("/" + str(k).replace("~", "~0").replace("/", "~1") for k in parts)


@lru_cache(maxsize=1024)
def _compile(raw: str):
    schema = json.loads(raw)
    if not isinstance(schema, (dict, bool)):
        raise Unobservable("expected a JSON Schema object or boolean")
    if isinstance(schema, dict) and str(schema.get("$schema", DIALECT)).rstrip("#") != DIALECT:
        raise Unobservable("unsupported $schema dialect")
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError as exc:
        raise Unobservable("invalid schema at " + pointer(exc.path)) from exc
    return Draft202012Validator(schema, registry=Registry())


def validator(schema):
    return _compile(canonical(schema))


def issues(schema, value) -> list[dict]:
    return evaluate(validator(schema), value)


def evaluate(compiled, value) -> list[dict]:
    try:
        errors = list(compiled.iter_errors(value))
    except Exception as exc:
        raise Unobservable("unresolved schema or unsupported validator operation") from exc
    result = []
    for err in errors:
        path = list(err.absolute_path)
        if err.validator == "required":
            missing = [k for k in err.validator_value if k not in err.instance]
            if missing:
                path.append(
                    next((k for k in missing if err.message.startswith(repr(k))), missing[0])
                )
        elif err.validator == "additionalProperties" and isinstance(err.instance, dict):
            extra = sorted(set(err.instance) - set(err.schema.get("properties", {})))
            if extra and not err.schema.get("patternProperties"):
                path.append(extra[0])
        result.append(
            dict(
                path=pointer(path),
                rule=err.validator,
                schema_path=pointer(err.absolute_schema_path),
                limit=err.validator_value,
            )
        )
    return sorted(result, key=canonical)
