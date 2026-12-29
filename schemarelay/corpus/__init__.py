"""Frozen inputs. The repair targets never enter the prompt builder."""

from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, TypeAdapter

from ..core.schema import canonical, issues

HERE = Path(__file__).parent


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Probe(Record):
    value: Any
    valid: bool


class Contract(Record):
    id: str
    family: str
    tool: str
    contract: dict
    probes: list[Probe]


class Call(Record):
    id: str
    case_id: str
    prompt: str
    expected: dict


@lru_cache(maxsize=1)
def contracts() -> dict[str, Contract]:
    rows = TypeAdapter(list[Contract]).validate_json((HERE / "contracts.json").read_bytes())
    families = Counter(row.family for row in rows)
    result = {row.id: row for row in rows}
    if len(result) != 60 or sorted(families.values()) != [10] * 6:
        raise ValueError("expected 6 families of 10 unique contracts")
    for row in rows:
        if (
            [p.valid for p in row.probes] != [True, True, False, False]
            or len({canonical(p.value) for p in row.probes}) != 4
            or any(p.valid == bool(issues(row.contract, p.value)) for p in row.probes)
        ):
            raise ValueError("invalid probes for " + row.id)
    return result


@lru_cache(maxsize=1)
def calls() -> dict[str, Call]:
    rows = TypeAdapter(list[Call]).validate_json((HERE / "calls.json").read_bytes())
    result = {row.id: row for row in rows}
    if len(result) != 30 or len({r.case_id for r in rows}) != 30:
        raise ValueError("expected 30 independent calls")
    for row in rows:
        if issues(contracts()[row.case_id].contract, row.expected):
            raise ValueError("invalid semantic target " + row.id)
    return result
