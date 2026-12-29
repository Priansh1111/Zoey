"""Timers, alarms, reminders, scheduled commands, to-dos, notes and calendar."""

import re
import threading
from datetime import datetime, timedelta

from .. import knowledge
from ..config import Store
from ..matching import TENS, UNITS, best_name, number
from ..registry import SkillError, skill

schedule = Store("schedule", list)
todos = Store("todos", list)
notes = Store("notes", list)
events = Store("events", list)

DAYS = "monday tuesday wednesday thursday friday saturday sunday".split()
NUMBER = rf"(?:\d+|(?:{'|'.join(UNITS + TENS[2:])}|an?|half an?)(?:[ -](?:{'|'.join(UNITS[1:10])}))?)"
CLOCK = r"(?:\d{1,2}(?:[:.]\d{2})?(?: ?[ap]\.?m\.?)?|noon|midnight)"
DAY = rf"(?:today|tonight|tomorrow|(?:on |next |this )?(?:{'|'.join(DAYS)}))"
REPEAT = rf"every (?:day|morning|evening|night|weekday|week|{'|'.join(DAYS)})"
WHEN = (
    rf"(?:in {NUMBER} (?:second|minute|hour|day|week)s?(?: and {NUMBER} minutes?)?"
    rf"|(?:{REPEAT}|{DAY})(?:,? ?(?:at )?{CLOCK})?(?: in the (?:morning|afternoon|evening))?"
    rf"|at {CLOCK}(?: in the (?:morning|afternoon|evening))?(?: (?:{REPEAT}|{DAY}))?)"
)


def amount(text):
    text = text.strip().lower()
    if text.startswith("half"):
        return 0.5
    return 1 if text in ("a", "an") else number(text)


def parse_clock(text):
    """Return (hour, minute, whether morning or afternoon was clear)."""
    if "noon" in text and "after" not in text:
        return 12, 0, True
    if "midnight" in text:
        return 0, 0, True
    found = re.search(r"\b(\d{1,2})(?:[:.](\d{2}))?(?: ?([ap])\.?m\b)?", text)
    if not found:
        return None
    hour, minute = int(found.group(1)), int(found.group(2) or 0)
    if hour > 23 or minute > 59:
        return None
    half = found.group(3)
    if not half and re.search(r"evening|afternoon|night", text):
        half = "p"
    if not half and "morning" in text:
        half = "a"
    if half == "p" and hour < 12:
        hour += 12
    if half == "a" and hour == 12:
        hour = 0
    return hour, minute, bool(half) or hour > 12 or hour == 0


def parse_when(text, now=None):
    """Return (time, repeat) for words such as 'every friday at 5 pm', or None."""
    now = now or datetime.now()
    text = text.lower().replace("a.m.", "am").replace("p.m.", "pm").strip()
    spans = re.findall(rf"({NUMBER}) (second|minute|hour|day|week)s?", text)
    if spans and re.search(r"\bin\b|\bfor\b|from now", text) and not text.startswith("every"):
        total = timedelta()
        for count, unit in spans:
            total += timedelta(**{f"{unit}s": amount(count)})
        return now + total, None

    day = next((i for i, d in enumerate(DAYS) if d in text), None)
    repeat = None
    if text.startswith("every") or " every " in text:
        repeat = "weekday" if "weekday" in text else "weekly" if day is not None or "week" in text else "daily"
    # Spoken hours such as "at five" need to become digits first.
    for word in UNITS[1:13]:
        text = re.sub(rf"\bat {word}\b", f"at {UNITS.index(word)}", text)
    clock = parse_clock(text)
    if clock is None:
        if day is None and not repeat and not re.search("today|tonight|tomorrow", text):
            return None
        clock = (20, 0, True) if re.search("tonight|evening|night", text) else (9, 0, True)
    hour, minute, certain = clock
    when = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if "tomorrow" in text:
        when += timedelta(days=1)
    elif day is not None:
        when += timedelta(days=(day - when.weekday()) % 7)
    if not certain and hour < 12 and when <= now and when + timedelta(hours=12) > now:
        when += timedelta(hours=12)  # "At 5", said at 3 pm, means this afternoon.
    elif not certain and hour < 7:
        when += timedelta(hours=12)  # Nobody asks for "tomorrow at 5" meaning 5 am.
    if when <= now:
        when += timedelta(days=7 if day is not None else 1)
    while repeat == "weekday" and when.weekday() > 4:
        when += timedelta(days=1)
    return when, repeat


def need_when(text):
    found = parse_when(text)
    if not found:
        raise SkillError("I didn't catch the time. Try something like: tomorrow at 5 pm.")
    return found


def say_when(when):
    clock = f"{when.hour % 12 or 12}{f':{when.minute:02}' if when.minute else ''} {'AM' if when.hour < 12 else 'PM'}"
    days = (when.date() - datetime.now().date()).days
    day = {0: "today", 1: "tomorrow"}.get(days) or (f"{when:%A}" if days < 7 else f"{when:%B} {when.day}")
    return f"{day} at {clock}"


def add_schedule(kind, text, when, repeat=None):
    entry = {"kind": kind, "text": text, "at": when.isoformat(timespec="seconds"), "repeat": repeat}
    schedule.update(lambda items: items.append(entry))


def next_time(entry, now):
    when = datetime.fromisoformat(entry["at"])
    step = timedelta(days=7 if entry["repeat"] == "weekly" else 1)
    while when <= now or (entry["repeat"] == "weekday" and when.weekday() > 4):
        when += step
    return when.isoformat(timespec="seconds")


def take_due(now=None):
    """Remove and return whatever is due, moving repeating entries to their next time."""
    now = now or datetime.now()
    if not any(datetime.fromisoformat(e["at"]) <= now for e in schedule.load()):
        return []
    due = []

    def change(items):
        for entry in list(items):
            if datetime.fromisoformat(entry["at"]) <= now:
                due.append(dict(entry))
                if entry["repeat"]:
                    entry["at"] = next_time(entry, now)
                else:
                    items.remove(entry)

    schedule.update(change)
    return due


def run_scheduler(on_due, stopped):
    def loop():
        while not stopped.wait(1):
            for entry in take_due():
                on_due(entry)

    threading.Thread(target=loop, daemon=True, name="scheduler").start()


@skill("Planning", rf"(?:set |start )?(?:a |an )?(?:timer (?:for |of )?(?P<duration>{NUMBER} (?:second|minute|hour)s?(?: and {NUMBER} (?:second|minute)s?)?))", rf"(?:set |start )?(?:a |an )?(?P<duration>{NUMBER}[ -](?:second|minute|hour)s?) timer")
def set_timer(zoey, duration):
    """Start a countdown timer, such as 10 minutes."""
    length = duration.replace("-", " ")
    when, _ = need_when(f"in {length}")
    add_schedule("timer", f"Your {re.sub(r's\b', '', length)} timer is done.", when)
    return f"Timer set for {length}."


@skill("Planning", rf"(?:set |add )?(?:an |my )?alarm (?:for )?(?P<when>.+)", r"wake me(?: up)? (?P<when>.+)")
def set_alarm(zoey, when):
    """Set an alarm for a time. It can repeat, as in every weekday at 7 am."""
    at, repeat = need_when(when if re.search(r"\b(?:at|in|every)\b", when) else f"at {when}")
    add_schedule("alarm", "This is your alarm.", at, repeat)
    return f"Alarm set for {say_when(at)}{', repeating' if repeat else ''}."


@skill(
    "Planning",
    rf"remind me (?P<when>{WHEN}) (?:to |about |that )?(?P<text>.+)",
    rf"remind me (?:to |about |that )?(?P<text>.+?) (?P<when>{WHEN})",
    rf"set a reminder (?:to |for |about )?(?P<text>.+?) (?P<when>{WHEN})",
    whole=True,
)
def set_reminder(zoey, text, when):
    """Remind the user about something at a time, such as tomorrow at 5 pm."""
    at, repeat = need_when(when)
    add_schedule("reminder", text, at, repeat)
    return f"I'll remind you to {text}, {say_when(at)}{', and repeat it' if repeat else ''}."


@skill("Planning", rf"(?P<when>{REPEAT}(?:,? (?:at )?{CLOCK})?),? (?P<command>.+)", whole=True)
def schedule_command(zoey, when, command):
    """Run a whole Zoey command later or repeatedly, such as every friday at 5 pm."""
    at, repeat = need_when(when)
    add_schedule("command", command, at, repeat)
    return f"Okay. I'll {command}, starting {say_when(at)}."


@skill("Planning", r"(?:what(?:'s| is| are)|list|show(?: me)?|do i have any) (?:my )?(?:reminders?|alarms?|timers?|schedule|scheduled (?:commands|jobs))(?: set)?")
def list_schedule(zoey):
    """List timers, alarms, reminders and scheduled commands."""
    items = sorted(schedule.load(), key=lambda e: e["at"])
    if not items:
        return "Nothing is scheduled."
    described = [
        f"{e['kind'] if e['kind'] != 'reminder' else ''} {e['text'] if e['kind'] in ('reminder', 'command') else ''}, "
        f"{say_when(datetime.fromisoformat(e['at']))}".strip() for e in items[:6]
    ]
    return "You have " + ". ".join(" ".join(d.split()).replace(" ,", ",") for d in described) + "."


@skill("Planning", r"(?:cancel|delete|remove|turn off|stop) (?:the |my |all (?:the |my )?)?(?:(?P<text>.+?) )?(?P<kind>reminder|alarm|timer|scheduled command)s?")
def cancel_scheduled(zoey, kind, text=""):
    """Cancel a timer, alarm, reminder or scheduled command."""
    kind = {"scheduled command": "command"}.get(kind.lower(), kind.lower())
    matching = [e for e in schedule.load() if e["kind"] == kind]
    if not matching:
        return f"You have no {kind} set."
    if text:
        name = best_name(text, [e["text"] for e in matching])
        matching = [e for e in matching if e["text"] == name]
        if not matching:
            raise SkillError(f"I couldn't find a {kind} about {text}.")
    if len(matching) > 1:
        zoey.confirm(f"Cancel all {len(matching)} of them?")
    schedule.update(lambda items: [items.remove(e) for e in matching if e in items])
    return f"Cancelled {len(matching)} {kind}{'s' if len(matching) > 1 else ''}."


@skill(
    "Planning",
    r"add (?P<task>.+?) to (?:my |the )?(?:to-?do|to do|task|shopping)(?: list)?",
    r"(?:add|create|make) (?:a )?(?:new )?(?:task|to-?do|to do)(?: to| called)? (?P<task>.+)",
)
def add_todo(zoey, task):
    """Add a task to the to-do list."""
    todos.update(lambda items: items.append(task))
    return f"Added {task}."


@skill("Planning", r"(?:what(?:'s| is| are)|read|show(?: me)?|list) (?:on )?(?:my |the )?(?:to-?dos?|to do|tasks?|shopping)(?: list)?")
def list_todos(zoey):
    """Read the to-do list."""
    items = todos.load()
    return f"You have {len(items)} to do: {', '.join(items)}." if items else "Your to-do list is empty."


@skill(
    "Planning",
    r"(?:mark|tick)(?: off)? (?P<task>.+?)(?: (?:as )?(?:done|complete|finished|off))?",
    r"(?:remove|delete) (?P<task>.+?) from (?:my |the )?(?:to-?do|to do|task|shopping)(?: list)?",
    r"i(?:'ve| have)? (?:finished|completed|done) (?P<task>.+)",
)
def finish_todo(zoey, task):
    """Mark a task on the to-do list as done."""
    name = best_name(task, todos.load())
    if not name:
        raise SkillError(f"{task} isn't on your list.")
    todos.update(lambda items: items.remove(name))
    return f"Ticked off {name}."


@skill("Planning", r"(?:take|make|add|write) (?:a )?note[:,]?(?: (?:that|to|saying|of))? (?P<text>.+)", r"note (?:down )?(?:that )?(?P<text>.+)")
def add_note(zoey, text):
    """Save a note."""
    notes.update(lambda items: items.append({"text": text, "at": f"{datetime.now():%Y-%m-%d %H:%M}"}))
    return "Noted."


@skill("Planning", r"(?:read|show|what are|list)(?: me)? (?:my |the )?(?:latest |last |recent )?notes?(?: about (?P<topic>.+))?")
def read_notes(zoey, topic=""):
    """Read recent notes, or notes about a topic."""
    items = [n["text"] for n in notes.load() if topic.lower() in n["text"].lower()]
    return "Your notes say: " + ". ".join(items[-5:]) + "." if items else "I found no notes."


@skill(
    "Planning",
    rf"(?:add|schedule|create|put|book) (?:a |an |the )?(?:(?:calendar )?event )?(?P<title>.+?) (?:(?:to|on|in) (?:my |the )?calendar )?(?P<when>{WHEN})(?: (?:to|on|in) (?:my |the )?calendar)?",
    whole=True,
)
def add_event(zoey, title, when):
    """Add an event to Zoey's calendar, with a reminder 10 minutes before."""
    at, repeat = need_when(when)
    if repeat:
        add_schedule("reminder", title, at, repeat)
        return f"Added {title}, starting {say_when(at)}, and it repeats."
    events.update(lambda items: items.append({"title": title, "at": at.isoformat(timespec="minutes")}))
    early = at - timedelta(minutes=10)
    if early > datetime.now():
        add_schedule("reminder", f"get ready for {title} in 10 minutes", early)
    return f"Added {title}, {say_when(at)}."


def upcoming(days=7, only=None):
    now = datetime.now()
    found = []
    for event in sorted(events.load(), key=lambda e: e["at"]):
        at = datetime.fromisoformat(event["at"])
        if now <= at <= now + timedelta(days=days) and (only is None or at.date() == only):
            found.append((event["title"], at))
    return found


@skill("Planning", r"what(?:'s| is| do i have)(?: on)?(?: (?:my|the) (?:calendar|agenda|day))?(?: (?:for|on|like))? ?(?P<day>today|tomorrow|this week)?", r"(?:show|read)(?: me)? my (?:calendar|agenda)(?: for (?P<day>today|tomorrow|this week))?")
def read_calendar(zoey, day="this week"):
    """Say what is on the calendar today, tomorrow or this week."""
    offset = {"today": 0, "tomorrow": 1}.get(day.lower())
    only = datetime.now().date() + timedelta(days=offset) if offset is not None else None
    found = upcoming(only=only)
    if not found:
        return f"Your calendar is clear {day.lower()}."
    return "You have " + ", ".join(f"{title} {say_when(at)}" for title, at in found) + "."


@skill("Planning", r"(?:cancel|delete|remove) (?:the |my )?(?:event )?(?P<title>.+?) (?:from|on|in) (?:my |the )?calendar", r"(?:cancel|delete|remove) (?:the |my )?event (?P<title>.+)")
def remove_event(zoey, title):
    """Remove an event from the calendar."""
    name = best_name(title, [e["title"] for e in events.load()])
    if not name:
        raise SkillError(f"I couldn't find {title} on your calendar.")
    zoey.confirm(f"Remove {name} from your calendar?")
    events.update(lambda items: items.remove(next(e for e in items if e["title"] == name)))
    return f"Removed {name}."


@skill("Planning", r"(?:good morning|(?:give me |what(?:'s| is) )?my (?:morning )?briefing|(?:brief me|start my day))")
def briefing(zoey):
    """Give a briefing: date, weather, calendar, tasks and headlines."""
    from .web import as_sentence, headlines, weather_report

    now = datetime.now()
    parts = [f"It's {now:%A, %B} {now.day}."]
    city = knowledge.settings.load().get("city")
    try:
        if city:
            parts.append(weather_report(city))
    except SkillError:
        parts.append("I couldn't get the weather.")
    today = upcoming(only=now.date())
    parts.append(
        "Today you have " + ", ".join(f"{t} {say_when(at)}" for t, at in today) + "."
        if today else "Your calendar is clear today."
    )
    if todos.load():
        parts.append(f"On your list: {', '.join(todos.load()[:5])}.")
    try:
        parts.append("In the news: " + " ".join(as_sentence(t) for t in headlines(count=3)))
    except SkillError:
        pass
    return " ".join(parts)
