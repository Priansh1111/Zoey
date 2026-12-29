"""Draft text, and work on whatever text is selected."""

from .. import windows
from ..registry import SkillError, skill

SELECTED = r"(?:this|that|it|the selection|the selected text|this text|the text)"


def selected():
    text = windows.get_selection().strip()
    if not text:
        raise SkillError("Select some text first, then ask me again.")
    return text[:14000]


@skill("Writing", r"(?:write|draft|compose)(?: me)? (?P<request>(?:an? |some |the )?(?!email|note|file).+)")
def draft_text(zoey, request):
    """Write something new, such as a paragraph or message, and type it into the app in use."""
    text = zoey.write(f"Write {request}. Plain text only.")
    windows.focus_app()
    windows.type_text(text)
    return "I've written it."


@skill("Writing", rf"summari[sz]e {SELECTED}", r"what does this (?:text )?(?:say|mean)")
def summarise_selection(zoey):
    """Summarise the selected text out loud."""
    return zoey.write("Summarise this in two or three short spoken sentences.", selected())


@skill("Writing", rf"(?:read|say) {SELECTED}(?: (?:out loud|aloud|out|to me))?")
def read_selection(zoey):
    """Read the selected text out loud."""
    return selected()[:3000]


@skill(
    "Writing",
    rf"(?:rewrite|rephrase|make|fix|correct|improve) {SELECTED}(?: (?:to be |to sound |so it's |in a )?(?P<style>.+))?",
    r"(?:fix|correct) (?:the |my )?(?P<style>grammar|spelling)",
)
def rewrite_selection(zoey, style="clearer, with correct grammar"):
    """Rewrite the selected text in a style, such as shorter, friendlier or formal."""
    text = zoey.write(f"Rewrite this text so it is {style}. Keep the meaning and the language.", selected())
    windows.type_text(text)
    return "I've rewritten it. Undo brings the old text back."


@skill("Writing", rf"translate {SELECTED} (?:to|into) (?P<language>\w+)")
def translate_selection(zoey, language):
    """Translate the selected text and put it on the clipboard."""
    text = zoey.write(f"Translate this into {language}.", selected())
    windows.set_clipboard(text)
    return f"{text[:300]} It's on your clipboard."


@skill("Writing", r"(?:how do you say|translate) (?P<text>.+) (?:in|to|into) (?P<language>\w+)")
def translate_phrase(zoey, text, language):
    """Translate a spoken phrase into another language."""
    return zoey.write(f"Translate into {language}. Give only the translation.", text)
