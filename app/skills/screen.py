"""Read the screen, and click things on it by name."""

import re
import tempfile
from pathlib import Path

from .. import windows
from ..matching import compare, pick, words
from ..registry import SkillError, skill

MONEY = re.compile(r"\b(?:pay|buy|purchase|checkout|check out|place order|transfer|donate|bid|trade)\b", re.I)
RISKY = re.compile(
    r"\b(?:delete|remove|send|submit|post|publish|confirm|accept|agree|allow|install|uninstall|"
    r"sign out|log out|reset|format|erase|unsubscribe|yes|ok)\b", re.I,
)


def read_screen():
    with tempfile.TemporaryDirectory() as folder:
        image = Path(folder) / "screen.png"
        windows.screenshot(image)
        return windows.read_image(image)


def screen_text():
    lines = [" ".join(w["text"] for w in line) for line in read_screen()]
    if not lines:
        raise SkillError("I can't read any text on the screen.")
    return "\n".join(lines)


@skill("Screen", r"what(?:'s| is) on (?:my|the) screen", r"(?:read|describe) (?:my|the) screen", r"look at (?:my|the) screen")
def describe_screen(zoey):
    """Say what is on the screen."""
    return zoey.write(
        "This text was read from a computer screen. Say in two short spoken sentences what "
        "the user is looking at.", screen_text()[:9000],
    )


@skill("Screen", r"(?:what does (?:this|the) (?:error|message|popup) (?:mean|say)|help me with (?:this|the) error) on (?:my|the) screen")
def explain_screen(zoey, question="What does the error or message mean, and what should I do?"):
    """Answer a question about what is on the screen, such as an error message."""
    return zoey.write(
        f"This text was read from a computer screen. Answer in three short spoken sentences: {question}",
        screen_text()[:9000],
    )


def find_on_screen(label, lines):
    """Return the centre of the words that best match the label."""
    wanted = words(label)
    options = []
    for line in lines:
        for start in range(len(line)):
            for end in range(start + 1, min(len(line), start + len(wanted) + 1) + 1):
                run = line[start:end]
                name = words(" ".join(w["text"] for w in run))
                sound, spelled = compare(wanted, name)
                # Prefer exactly these words over a longer run that contains them.
                penalty = 0.06 * abs(len(name) - len(wanted))
                options.append((sound - penalty, spelled - penalty, tuple(
                    (w["x"], w["y"], w["w"], w["h"]) for w in run
                )))
    matches, sure = pick(options)
    if not matches or not sure:
        return None
    boxes = matches[0]
    left, right = boxes[0][0], boxes[-1][0] + boxes[-1][2]
    return (left + right) / 2, boxes[0][1] + boxes[0][3] / 2


@skill("Screen", r"(?:click|press|tap|select|choose)(?: on)? (?:the )?(?P<label>.+?)(?: button| link| tab| menu| option)?", asks_first=True)
def click_on(zoey, label):
    """Click a button, link or menu on the screen by its text."""
    if MONEY.search(label):
        raise SkillError("I don't press anything that spends money. Please do that yourself.")
    windows.focus_app()
    spot = find_on_screen(label, read_screen())
    if not spot:
        raise SkillError(f"I can't see {label} on the screen.")
    if RISKY.search(label):
        zoey.confirm(f"Click {label}?")
        windows.focus_app()
    windows.click(*spot)
    return f"Clicked {label}."
