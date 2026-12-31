"""Answer questions about the laptop, how to use it, and Zoey herself."""

import re
from datetime import datetime

from .. import laptop, log
from ..recorder import recorder
from ..registry import SKILLS, Step, skill
from .planner import schedule, todos
from .recording import say_length

ASK = r"(?:(?:tell me|check|see|let me know|do you know|find out) )"
OPENER = (
    r"(?:what|which|who|is|are|am|do (?!an? |it|that|this|not|the |you mind)|does|did|has|have (?:i|you|we)|how(?! about)"
    r"|why(?! don't you)|when(?! (?:i|the|my))|where|can i|should i)(?:(?<= )|\b)"
)
QUESTION = re.compile(rf"{ASK}+.+|{OPENER}.+", re.I)

TOPIC = (
    r"(?:wi-?fi|internet|ip address|bluetooth|headphones|headset|earphones|earbuds|brightness|volume|battery"
    r"|charging|plugged in|ram|graphics card|processor|windows version|version of windows|resolution"
    r"|refresh rate|dark mode|screen record(?:ings?|er)|my recordings?|recording (?:my |the )?screen|how (?:bright|loud)|(?:music|sound|audio|anything|something) playing"
    r"|(?:my|this|the|which|what) (?:laptop|computer|pc|network|memory|microphone|speakers?|sound|storage))"
)
# Questions that other skills, or a mix of steps, should handle.
OTHER = (
    r"(?:price|cost|buy|cheap\w*|best|latest|news|files?|documents?|notes?|folder|e?mails?|error|its|their"
    r"|(?:and|then)\b.*\b(?:turn|switch|stop|start|open|close|set|play|lock))"
)

HOW_TO = re.compile(rf"{ASK}*how (?:do|can|could|should|would|to)\b.+", re.I)

# All that a question may lead to. Everything else changes something.
LOOKUPS = {
    "answer_question", "battery", "storage", "check_performance", "tell_time", "tell_date", "weather", "news",
    "search_web", "summarise_page", "summarise_email", "summarise_file", "summarise_selection", "read_email",
    "read_notes", "read_calendar", "read_selection", "briefing", "list_open_apps", "list_schedule", "list_todos",
    "list_routines", "list_facts", "help_me", "describe_screen", "explain_screen", "explain_code", "find_file",
    "search_contents", "recent_files", "open_folder", "ask_document", "git_status", "translate_phrase",
    "translate_selection", "show_recording",
}

ABOUT_ZOEY = """Zoey is a voice assistant that runs on this laptop. The user holds Ctrl and Space to talk, and she hears them through the microphone.
Screenshots are saved in Pictures, Screenshots. Screen recordings are saved in Videos, Captures, without sound.
Documents, slides, spreadsheets and transcripts she makes are saved in Documents, Zoey.
She never reads or types passwords. A saved Wi-Fi password can be seen in Windows Settings, under Network and internet.
She can't install or uninstall apps, join a new Wi-Fi network, pair Bluetooth devices, edit photos or videos, make
phone calls, control other devices, recognise pictures without text, spend money or change most Windows settings.
If the user says "that's wrong", then the right steps, she learns them."""


def is_question(text):
    return bool(QUESTION.fullmatch(text))


def answer_instead(command, steps):
    """Swap a plan that would change something for an answer, when you only asked about it.

    "What's my battery, and turn on Wi-Fi" is both, so that plan is kept.
    """
    changes = [s for s in steps if s.skill not in LOOKUPS]
    if changes and (HOW_TO.fullmatch(command) or is_question(command) and len(changes) == len(steps)):
        return [Step("answer_question", {"question": command})]
    return steps


def recent_commands():
    for entry in log.entries.load()[-5:]:
        if entry["heard"]:
            did = ", ".join(s["skill"].replace("_", " ") for s in entry["steps"]) or "only talked"
            yield f'At {entry["at"][11:16]} the user said "{entry["heard"]}". Zoey did: {did}. Result: {entry["result"]}.'


def plans():
    entries = [f"{e['kind']} {e['text']} at {e['at'].replace('T', ' ')}" for e in schedule.load()]
    yield f"Timers, alarms and reminders: {'; '.join(entries[:10]) or 'none'}."
    yield f"The to-do list has {len(todos.load())} tasks."


@skill(
    "Laptop",
    rf"(?!.*\b{OTHER}\b)(?=.*\b{TOPIC}\b)(?P<question>(?:{ASK}+(?:(?:if|whether)\b|{OPENER})|{OPENER}).+)",
    r"(?P<question>what (?:else )?can you do (?:with|about|for|in|on|to) .+|what can(?:'t|not) you do.*)",
)
def answer_question(zoey, question):
    """Answer a question about this laptop now (Wi-Fi name, Bluetooth devices and their battery, sound, screen, open apps, recording), how to do something on it, or what Zoey can do or just did. Changes nothing."""
    zoey.ui.show("thinking")
    recording = f"yes, for {say_length(recorder.seconds)} so far" if recorder.running else "no"
    lines = [
        f"It is {datetime.now():%A %d %B %Y, %I:%M %p}.",
        *laptop.facts(),
        SKILLS["battery"].run(zoey).replace("The battery", "The laptop's own battery"), SKILLS["storage"].run(zoey),
        f"Is Zoey recording the screen now: {recording}.",
        *plans(), ABOUT_ZOEY, *recent_commands(),
    ]
    if re.search(r"\b(?:you|your|zoey|how (?:do|can) i|can i)\b", question, re.I):
        lines.append("Everything Zoey can do: " + " ".join(s.description for s in SKILLS.values()))
    return zoey.write(
        "You are Zoey, a friendly voice assistant on this Windows laptop. The material is what you know right now. "
        "Answer the user's question directly, in one or two short spoken sentences.\n"
        "- About this laptop or what happened: use only the material. If it isn't there, say you can't see that. Never guess.\n"
        "- About anything else, such as how something works, advice or general knowledge: answer normally, "
        "from your own knowledge.\n"
        "- About how to do something: give the steps for the user to do it in Windows. Only if the material says "
        "you can do it, say what to ask you instead.\n"
        "- About what you can do: name what fits from the material. If nothing does, say you can't do that yet.\n"
        "Speak naturally, and never mention the material.\n"
        f"Question: {question}",
        "\n".join(lines),
    )
