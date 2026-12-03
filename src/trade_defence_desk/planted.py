"""
The planted-error test (A-07): lanes B and C write wrong values into correct model answers,
and the verifier is counted on how many it catches (docs/examples/03, "The planted-error
test"). The rules for writing plants are in data/evaluation/planted/README.md.

    tdd eval planted --show 32026R2393    the model's answer, field by field, to plant into
    tdd eval planted --check              check the plant files only, without running the verifier
    tdd eval planted                      run the verifier on every plant and count

A plant counts as caught when the combined system flags something for a person that it
does not flag on the clean answer.
"""

from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import ValidationError

from trade_defence_desk import extract
from trade_defence_desk.acts import NotOnPracticeList, open_act
from trade_defence_desk.combine import combine
from trade_defence_desk.contracts.lane_a import ActSection
from trade_defence_desk.contracts.lane_b import Contract
from trade_defence_desk.normalise import normalise

PLANTED = Path("data/evaluation/planted")
STEP = re.compile(r"([a-z_]+)((?:\[\d+\])*)")


class PlantError(Exception):
    pass


class Plant(Contract):
    """
    One wrong value, written into one field of one recorded model answer.
    """

    id: str
    by: Literal["lane_b", "lane_c"]
    celex: str
    field: str  # where, like "duty_rows[0].rate_text" or "origins[0].value"
    was: str | bool | None = None  # the correct value now in the answer
    now: str | bool | None = None  # the wrong value
    remove: bool = False  # take the field out instead, like a whole duty row
    expect_caught: bool  # your honest guess
    why: str = ""


def steps(field: str) -> list[str | int]:
    """
    'duty_rows[1].names[0]' becomes ['duty_rows', 1, 'names', 0].
    """
    out: list[str | int] = []
    for part in field.split("."):
        match = STEP.fullmatch(part)
        if not match:
            raise PlantError(f"cannot read the field {field!r}")
        out.append(match.group(1))
        out += [int(i) for i in re.findall(r"\d+", match.group(2))]
    return out


def _parent(reading: dict, field: str) -> tuple[Any, str | int]:
    path = steps(field)
    node: Any = reading
    for step in path[:-1]:
        try:
            node = node[step]
        except (KeyError, IndexError, TypeError) as e:
            raise PlantError(f"the answer has no field {field!r}") from e
    return node, path[-1]


def fields(node: Any, prefix: str = "") -> list[tuple[str, Any]]:
    """
    Every value of an answer with its field path, for choosing where to plant.
    """
    if isinstance(node, dict):
        return [
            p for key, value in node.items() for p in fields(value, f"{prefix}.{key}".strip("."))
        ]
    if isinstance(node, list):
        return [p for i, value in enumerate(node) for p in fields(value, f"{prefix}[{i}]")]
    return [(prefix, node)]


def apply(answer: dict, plant: Plant) -> dict:
    """
    A copy of the answer with the plant in it. Refuses if 'was' is not what the answer says.
    """
    planted = copy.deepcopy(answer)
    parent, last = _parent(planted["reading"], plant.field)
    try:
        current = parent[last]
    except (KeyError, IndexError, TypeError) as e:
        raise PlantError(f"{plant.id}: the answer has no field {plant.field!r}") from e
    if not plant.remove and str(current) != str(plant.was):
        raise PlantError(
            f"{plant.id}: {plant.field} is {current!r} in the answer, not {plant.was!r}"
        )
    if plant.remove:
        del parent[last]
    else:
        parent[last] = plant.now
    return planted


def load(folder: Path) -> tuple[list[Plant], list[str]]:
    """
    Every plant file under the folder, and the problems with the ones that do not load.
    """
    plants, problems = [], []
    for path in sorted(folder.rglob("*.yaml")):
        try:
            plants.append(Plant(**yaml.safe_load(path.read_text(encoding="utf-8"))))
        except (yaml.YAMLError, ValidationError, TypeError) as e:
            problems.append(f"{path}: {str(e).splitlines()[0]}")
    ids = [p.id for p in plants]
    problems += [f"the id {i} is used twice" for i in sorted({i for i in ids if ids.count(i) > 1})]
    return plants, problems


def recorded(celex: str, cache: Path) -> tuple[bytes, list[ActSection], dict]:
    """
    The act and the model's recorded answer for it. Plants go into recorded answers only.
    """
    raw = open_act(celex)
    sections = normalise(raw, celex)
    answer = extract.cached(celex, sections, cache)
    if answer is None:
        raise PlantError(f"no recorded model answer for {celex}: run tdd model read {celex}")
    return raw, sections, answer


def flags(celex: str, raw: bytes, sections: list[ActSection], answer: dict) -> set[str]:
    """
    What the combined system sends to a person for this answer, check by check.
    """
    try:
        model = extract.to_extraction(answer)
    except (ValidationError, ValueError) as e:
        return {f"the answer no longer fits its shape: {str(e).splitlines()[0]}"}
    outcome = combine(celex, raw, sections, model)
    return {f"{c.field_path}: {c.detail}" for c in outcome.checks if c.amber}


def caught_by(plant: Plant, cache: Path) -> set[str]:
    """
    The new flags the plant causes. Empty means the verifier missed it.
    """
    raw, sections, answer = recorded(plant.celex, cache)
    return flags(plant.celex, raw, sections, apply(answer, plant)) - flags(
        plant.celex, raw, sections, answer
    )


def show(celex: str, cache: Path = extract.CACHE) -> int:
    try:
        _, _, answer = recorded(celex, cache)
    except (NotOnPracticeList, PlantError) as e:
        print(f"{celex}: {e}")
        return 1
    for path, value in fields(answer["reading"]):
        print(f"{path} = {value!r}")
    return 0


def run(folder: Path = PLANTED, check_only: bool = False, cache: Path = extract.CACHE) -> int:
    plants, problems = load(folder)
    for plant in plants:
        try:
            apply(recorded(plant.celex, cache)[2], plant)
        except (NotOnPracticeList, PlantError) as e:
            problems.append(f"{plant.id}: {e}" if isinstance(e, NotOnPracticeList) else str(e))
    if problems or not plants:
        print("\n".join(problems) or f"no plant files in {folder}")
        return 1
    if check_only:
        print(f"{len(plants)} plant files are fine.")
        return 0

    results = {plant.id: caught_by(plant, cache) for plant in plants}
    for plant in plants:
        new = results[plant.id]
        guess = "as expected" if bool(new) == plant.expect_caught else "NOT as expected"
        print(
            f"{plant.id} ({plant.by}, {plant.celex}, {plant.field}): "
            f"{'caught' if new else 'missed'}, {guess}"
        )
        if new:
            print(f"    {sorted(new)[0]}")
    for lane in ("lane_b", "lane_c"):
        own = [p for p in plants if p.by == lane]
        print(f"{lane}: {sum(bool(results[p.id]) for p in own)} of {len(own)} caught")
    print(f"Caught {sum(map(bool, results.values()))} of {len(plants)} planted errors.")
    return 0
