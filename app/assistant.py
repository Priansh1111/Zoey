"""Understand a command, work out the steps, run them, and learn from corrections."""

import json
import re
import threading

from . import brain, finder, knowledge, log
from .registry import SKILLS, Cancelled, SkillError, parse_commands, tidy
from .skills.questions import answer_instead, is_question

HISTORY_MESSAGES = 8

NUMBER_WORDS = {
    "1": 0, "one": 0, "first": 0,
    "2": 1, "two": 1, "second": 1,
    "3": 2, "three": 2, "third": 2,
}
# Common mishearings of the numbers, trusted only in very short answers.
NUMBER_SOUNDALIKES = {"won": 0, "to": 1, "too": 1, "tree": 2, "free": 2}

YES_WORDS = {
    "yes", "yeah", "yep", "yup", "ya", "yah", "sure", "correct", "right", "okay", "ok",
    "go", "do", "please", "confirm",
}
NO_WORDS = {"no", "nope", "nah", "not", "none", "neither", "wrong", "cancel", "dont", "stop", "never", "wait"}

STOP = re.compile(r"(?:stop|cancel|never ?mind|be quiet|shut up|forget it)(?: it| that)?", re.I)
WRONG = re.compile(
    r"(?:no[,.\s]+)?(?:(?:that's|that is|that was|it's|you're)\s+(?:wrong|not right|incorrect|"
    r"not what i (?:meant|wanted|asked(?: for)?|said))|wrong|you (?:did|got) (?:it|that) wrong)"
    r"(?:[,.\s]+(?P<steps>.+))?",
    re.I,
)
INSTEAD = re.compile(
    r"no(?:[,.]\s*|\s+(?=i ))(?:i (?:meant|said|wanted)(?: to| you to)?\s+)?(?P<steps>.+)", re.I
)
PRAISE = re.compile(
    r"(?:yes[,.\s]+)?(?:(?:that's|that was|that is)\s+(?:right|correct|perfect|it|good|great)|"
    r"good job|well done|perfect|correct|nice work|remember that)",
    re.I,
)


def answer_words(text):
    return re.findall(r"\w+", text.lower().replace("'", "").replace("’", ""))


def pick_number(text, count):
    heard = answer_words(text)
    if NO_WORDS & set(heard):
        return None
    numbers = {**NUMBER_WORDS, **NUMBER_SOUNDALIKES} if len(heard) <= 2 else NUMBER_WORDS
    for word in heard:
        index = numbers.get(word)
        if index is not None and index < count:
            return index
    return None


def is_yes(text):
    heard = set(answer_words(text))
    return bool(heard & YES_WORDS) and not heard & NO_WORDS


class Zoey:
    """`ui` provides say(text), listen(), listen_again() and show(event, **details)."""

    def __init__(self, ui):
        self.ui = ui
        self.history = []
        self.last = None  # (what you said, the steps taken, the routine used)
        self.ran = []
        self.entry = log.start("", "")
        self.stop_requested = threading.Event()

    # --- Talking to the user, used by the skills ---

    def say(self, text):
        self.ui.say(text)

    def ask(self, question):
        self.say(question)
        answer = self.ui.listen()
        if self.stop_requested.is_set() or not answer or STOP.fullmatch(tidy(answer)):
            raise Cancelled
        return answer.strip()

    def confirm(self, question):
        """Go on only after a clear yes."""
        self.say(question)
        if self.stop_requested.is_set() or not self.hear_yes():
            raise Cancelled

    def hear_yes(self):
        answer = self.ui.listen()
        self.entry["answers"].append(answer)
        return is_yes(answer)

    def write(self, instruction, material="", schema=None):
        return brain.write(instruction, material, schema)

    def pick_file(self, query, any_type=False):
        """Find one file from a description, asking when it isn't clear."""
        types = finder.KNOWN if any_type else finder.OPENABLE
        matches, sure = finder.find_files(query, types=types)
        if not sure:
            # Hints can make Whisper hear a file name that wasn't said, so these
            # matches still need a yes from the user.
            again = tidy(self.ui.listen_again())
            if again:
                steps = parse_commands(again)
                name = next((a for s in steps or [] for a in s.args.values()), again)
                matches = finder.find_files(name, types=types)[0] or matches
        if not matches:
            raise SkillError(f"I couldn't find a file matching {query}.")

        path = matches[0]
        if len(matches) > 1:
            options = ". ".join(
                f"{i}: {p.name}, in {p.parent.name}" for i, p in enumerate(matches, 1)
            )
            intro = "I found a few" if sure else f"I heard {query}. Did you mean one of these"
            index = pick_number(self.ask(f"{intro}. {options}. Which number?"), len(matches))
            if index is None:
                raise Cancelled
            path = matches[index]
        elif not sure:
            self.confirm(f"I heard {query}. Did you mean {path.name}?")
        if not sure:
            finder.learn_correction(query, path)
        return path

    # --- Handling a command ---

    def handle(self, text, how="typed"):
        """Do what was asked and say how it went."""
        self.stop_requested.clear()
        command = tidy(text)
        if not command or STOP.fullmatch(command):
            return
        self.ran = []
        self.entry = log.start(text, how)
        try:
            reply = self.respond(command)
            self.entry["result"] = self.entry["result"] or "done"
        except Cancelled:
            reply = "Okay, I'll leave it."
            self.entry["result"] = "cancelled"
        except SkillError as error:
            reply = str(error)
            self.entry["result"] = f"failed: {reply[:200]}"
        except Exception as error:
            self.entry["result"] = f"crashed: {type(error).__name__}"
            raise
        finally:
            log.add(self.entry)
        self.say(reply)
        # Replies can quote web pages and emails, so the planner only sees which steps
        # ran. Otherwise a hostile page could slip commands into the next plan.
        if self.ran:
            reply = "Done: " + ", ".join(s.skill for s in self.ran)
        self.history += [
            {"role": "user", "content": command},
            # The model plans in JSON, so its past replies must look like that too.
            {"role": "assistant", "content": json.dumps({"kind": "chat", "steps": [], "reply": reply})},
        ]
        self.history = self.history[-HISTORY_MESSAGES:]

    def respond(self, command):
        if self.last:
            wrong = WRONG.fullmatch(command) or INSTEAD.fullmatch(command)
            if wrong:
                return self.correct(wrong.group("steps"))
            if PRAISE.fullmatch(command):
                return self.praise()

        # What you taught comes first, so a correction always wins.
        routine, steps = knowledge.recall(command)
        matched_by = "routine"
        if not routine:
            steps = parse_commands(command)
            matched_by = "phrase"
        if not steps:
            similar = knowledge.sounds_like_routine(command)
            if similar:
                self.say(f"Did you mean {similar['command']}?")
                if self.hear_yes():
                    routine, steps = similar, knowledge.fill(similar, {})
                    matched_by = "similar routine"
        planned = False
        if not steps:
            self.ui.show("thinking")
            matched_by = self.entry["matched_by"] = "model"
            kind, steps, reply = brain.plan(command, self.history, knowledge.facts.load())
            if kind != "do":
                self.entry["result"] = "couldn't do it" if kind == "cannot" else "just talked"
                self.last = (command, [], None) if kind == "cannot" else None
                if kind == "cannot":
                    return f"{reply} You can teach me by saying: that's wrong, then the steps."
                if sum(name in reply for name in SKILLS if "_" in name) > 2:
                    return SKILLS["help_me"].run(self)  # Never read out internal names.
                return reply or "Sorry, could you say that again?"
            planned = True
            steps = answer_instead(command, steps)
            self.entry["steps"] = log.as_data(steps)
            if len(steps) > 1:
                self.last = (command, steps, None)
                self.confirm(f"Here's my plan. {self.list_steps(steps)} Shall I go ahead?")

        self.last = (command, steps, routine)
        self.entry.update(matched_by=matched_by, steps=log.as_data(steps))
        try:
            reply = self.run(steps)
        except SkillError:
            if routine:
                knowledge.record_result(routine, worked=False)
            raise
        if routine:
            knowledge.record_result(routine, worked=True)
        elif planned and len(steps) > 1 and not is_question(command):
            knowledge.learn(command, steps)
            reply += " I'll remember how to do that."
        return reply

    def list_steps(self, steps):
        return " ".join(f"{i}: {s.describe()}." for i, s in enumerate(steps, 1))

    def run(self, steps):
        results = []
        for index, step in enumerate(steps, 1):
            if self.stop_requested.is_set():
                raise Cancelled
            self.ui.show("step", text=step.describe(), index=index, total=len(steps))
            try:
                self.ran.append(step)
                results.append(SKILLS[step.skill].run(self, **step.args) or "Done.")
            except SkillError as error:
                if len(steps) == 1:
                    raise
                raise SkillError(
                    f"I got stuck on step {index}, {step.describe()}. {error}"
                ) from None
            except Cancelled:
                raise
            except Exception as error:  # A bug in one skill shouldn't end the session.
                print(f"[{step.skill}] {type(error).__name__}: {error}")
                raise SkillError(f"Something went wrong with {step.describe()}.") from error
        return " ".join(results) if len(results) < 3 else f"All {len(results)} steps are done."

    # --- Learning ---

    def understand_steps(self, text):
        """Turn described steps into real ones, or explain that it can't."""
        steps = parse_commands(text)
        if not steps:
            self.ui.show("thinking")
            kind, steps, _ = brain.plan(text, (), knowledge.facts.load())
            if kind != "do":
                raise SkillError("I couldn't turn that into steps I know. Try simpler ones.")
        return steps

    def correct(self, described=None):
        """Learn the right steps for the last command, then run them."""
        command, _, routine = self.last
        self.entry["matched_by"] = "correction"
        log.feedback(command, "wrong")
        if routine:
            knowledge.record_result(routine, worked=False)
        if not described:
            described = self.ask(
                f"Sorry about that. What are the right steps for: {command}? "
                "Say them in order, with then between them."
            )
        reply = self.teach(command, described, run=True)
        log.feedback(command, "wrong", self.last[1])
        return reply

    def teach(self, command, described, run=False):
        steps = self.understand_steps(described)
        question = "Shall I do that now, and remember it?" if run else "Shall I remember that?"
        self.confirm(f"So for {command}: {self.list_steps(steps)} {question}")
        if run:
            self.last = (command, steps, None)
            reply = self.run(steps)  # Only steps that worked are worth remembering.
        else:
            reply = ""
        self.last = (command, steps, knowledge.learn(command, steps))
        return f"{reply} Got it. Next time, just say: {command}.".strip()

    def praise(self):
        command, steps, routine = self.last
        self.entry["matched_by"] = "praise"
        log.feedback(command, "right")
        if routine:
            knowledge.record_result(routine, worked=True)
        elif steps:
            self.last = (command, steps, knowledge.learn(command, steps))
        return "Great, I'll remember that."
