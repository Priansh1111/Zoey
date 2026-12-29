"""Zoey's knowledge base: routines you taught or corrected, and facts about you.

A routine links what you said to the steps that worked. Words from the command
that turn up in a step become blanks, so teaching "email the report to Rahul"
also covers "email the report to Priya".
"""

import re

from .config import Store
from .matching import similarity, words
from .registry import SKILLS, Step

routines = Store("routines", list)
facts = Store("facts", list)
settings = Store("settings", dict)


def normal(text):
    return " ".join(words(text))


def make_pattern(command, steps):
    """Return (pattern, steps) with shared words replaced by blanks like {1}."""
    pattern = normal(command)
    values = {normal(str(v)) for s in steps for v in s.args.values()}
    blanks = {}
    for value in sorted(values - {""}, key=len, reverse=True):
        candidate = re.sub(rf"\b{re.escape(value)}\b", f"{{{len(blanks) + 1}}}", pattern, count=1)
        # Leave at least two fixed words, or the pattern would match almost anything.
        fixed = re.sub(r"\{\d+\}", "", candidate).split()
        if candidate != pattern and len(fixed) >= 2:
            blanks[value] = f"{{{len(blanks) + 1}}}"
            pattern = candidate
    saved = [
        {"skill": s.skill, "args": {k: blanks.get(normal(str(v)), v) for k, v in s.args.items()}}
        for s in steps
    ]
    return pattern, saved


def learn(command, steps):
    """Save the steps for a command, replacing anything learned for it before."""
    pattern, saved = make_pattern(command, steps)
    entry = {"command": command, "pattern": pattern, "steps": saved, "worked": 0, "failed": 0}

    def change(items):
        items[:] = [r for r in items if r["pattern"] != pattern and normal(r["command"]) != normal(command)]
        items.append(entry)

    routines.update(change)
    return entry


def fill(routine, values):
    def replace(value):
        return re.sub(r"\{(\d+)\}", lambda m: values.get(m.group(1), m.group()), str(value))

    return [
        Step(s["skill"], {k: replace(v) for k, v in s["args"].items()}) for s in routine["steps"]
    ]


def recall(text):
    """Return (routine, steps) for a command you taught, or (None, None)."""
    heard = normal(text)
    known = [r for r in routines.load() if all(s["skill"] in SKILLS for s in r["steps"])]
    for routine in known:
        if heard == normal(routine["command"]):
            values = match_pattern(routine["pattern"], heard) or {}
            return routine, fill(routine, values)
    for routine in known:
        values = match_pattern(routine["pattern"], heard)
        if values is not None:
            return routine, fill(routine, values)
    return None, None


def match_pattern(pattern, heard):
    expression = re.sub(r"\\\{(\d+)\\\}", r"(?P<b\1>.+)", re.escape(pattern))
    found = re.fullmatch(expression, heard)
    return {k[1:]: v for k, v in found.groupdict().items()} if found else None


def sounds_like_routine(text):
    """Return a taught routine that sounds like the command, to check with the user."""
    heard = normal(text).replace(" ", "")
    best = max(
        (r for r in routines.load() if "{" not in r["pattern"]),
        key=lambda r: similarity(heard, r["pattern"].replace(" ", ""))[0],
        default=None,
    )
    if best and similarity(heard, best["pattern"].replace(" ", ""))[0] >= 0.85:
        return best
    return None


def record_result(routine, worked):
    """Keep score, so you can see which routines are reliable."""

    def change(items):
        for item in items:
            if item["pattern"] == routine["pattern"]:
                item["worked" if worked else "failed"] += 1

    routines.update(change)


def forget(command):
    def change(items):
        before = len(items)
        items[:] = [r for r in items if normal(command) not in (normal(r["command"]), r["pattern"])]
        return len(items) < before

    return routines.update(change)
