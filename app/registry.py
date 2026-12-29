"""The list of things Zoey can do, and the phrases that trigger them directly.

A skill is a function that takes `zoey` plus text arguments and returns what to
say. Its docstring tells the language model when to use it. Optional phrases let
common commands run at once, without asking the model.
"""

import inspect
import re
from dataclasses import dataclass, field


class SkillError(Exception):
    """Something went wrong that Zoey should explain out loud."""


class Cancelled(Exception):
    """The user said no, or told Zoey to stop."""


@dataclass(frozen=True)
class Skill:
    name: str
    group: str
    description: str
    run: object
    params: tuple
    required: tuple
    asks_first: bool
    whole: bool
    phrases: tuple = field(default=())


SKILLS = {}


def skill(group, *phrases, asks_first=False, whole=False):
    """Register a function. Named groups in each phrase become its arguments.

    With whole=True a phrase is tried on the full sentence before it is split into
    separate commands, as in "every friday at 5 pm, back up my notes and lock it".
    """

    def register(function):
        parameters = list(inspect.signature(function).parameters.values())[1:]
        SKILLS[function.__name__] = Skill(
            name=function.__name__,
            group=group,
            description=inspect.getdoc(function).split("\n\n")[0].replace("\n", " "),
            run=function,
            params=tuple(p.name for p in parameters),
            required=tuple(p.name for p in parameters if p.default is p.empty),
            asks_first=asks_first,
            whole=whole,
            phrases=tuple(re.compile(p, re.IGNORECASE) for p in phrases),
        )
        return function

    return register


@dataclass
class Step:
    skill: str
    args: dict

    def describe(self):
        details = ", ".join(str(v) for v in self.args.values() if v)
        name = self.skill.replace("_", " ")
        return f"{name}: {details}" if details else name


LEAD_IN = re.compile(
    r"^(?:(?:hey|hi|okay|ok|please|zoey|zoe|zoie|joey|can you|could you|would you|will you"
    r"|i want you to|i need you to|i'd like you to|just|now)\b[\s,.!]*)+",
    re.IGNORECASE,
)
LEAD_OUT = re.compile(r"[\s,]*\b(?:please|for me|zoey|thanks|thank you)$", re.IGNORECASE)


def tidy(text):
    """Strip greetings, politeness and the final full stop from a command."""
    text = text.strip().strip(".!? ")
    shorter = LEAD_OUT.sub("", LEAD_IN.sub("", text)).strip(" .,!?")
    return shorter or text  # "Hey Zoey" on its own is still worth answering.


def match_phrase(text, whole_only=False):
    """Return the step for a single command that matches a known phrase."""
    for item in SKILLS.values():
        for phrase in item.phrases if item.whole or not whole_only else ():
            found = phrase.fullmatch(text)
            if found:
                args = {k: v.strip() for k, v in found.groupdict().items() if v}
                return Step(item.name, args)
    return None


JOINER = re.compile(
    r"(\s*,?\s+and then\s+|\s*,?\s+then\s+|\s*[.,;]\s+(?:and\s+)?|\s+and\s+|\s+after that\s+)",
    re.IGNORECASE,
)


def parse_commands(text):
    """Turn 'open edge and then mute' into steps, or None if any part is unclear."""
    whole = match_phrase(tidy(text), whole_only=True)
    if whole:
        return [whole]
    pieces = JOINER.split(tidy(text))  # Commands at even places, joiners at odd ones.

    def parse(start):
        if start >= len(pieces):
            return []
        for end in range(start + 1, len(pieces) + 1, 2):
            step = match_phrase(tidy("".join(pieces[start:end])))
            if step:
                rest = parse(end + 1)
                if rest is not None:
                    return [step, *rest]
        return None

    return parse(0) if len(pieces) < 24 else None
