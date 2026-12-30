"""A private log of what Zoey heard and did, so her mistakes can be found and fixed.

It stays in the data folder. Her replies are left out, because they can quote your emails
and web pages. So are your answers to open questions, such as someone's phone number.
"""

from datetime import datetime

from .config import Store
from .registry import tidy

LIMIT = 1000  # The oldest entries make way for new ones.

entries = Store("log", list)


def start(heard, how):
    """Return a new entry, to be filled in while the command runs."""
    return {
        "at": datetime.now().isoformat(" ", "seconds"), "how": how, "heard": heard,
        "matched_by": "", "steps": [], "answers": [], "result": "",
    }


def as_data(steps):
    return [{"skill": s.skill, "args": dict(s.args)} for s in steps]


def change(edit):
    """Update the log. A problem with it should never stop a command."""
    try:
        entries.update(edit)
    except (OSError, TypeError, ValueError) as error:
        print(f"[log] {error}")


def add(entry):
    def edit(items):
        items.append(entry)
        del items[:-LIMIT]

    change(edit)


def add_unheard(problem):
    """Note that you spoke but no words were caught."""
    add({**start("", "voice"), "result": f"not heard: {problem}"})


def feedback(command, verdict, steps=()):
    """Mark the latest use of a command as right or wrong, with the steps you wanted."""

    def edit(items):
        for item in reversed(items):
            if tidy(item["heard"]) == command:
                item["feedback"] = verdict
                if steps:
                    item["wanted"] = as_data(steps)
                return

    change(edit)
