import unittest
from datetime import datetime

from app import skills  # noqa: F401
from app.matching import number
from app.registry import SKILLS, Step, parse_commands
from app.skills.planner import next_time, parse_when
from app.skills.questions import LOOKUPS, answer_instead
from app.speech import after_wake_word

COMMANDS = {
    "Hey Zoey, open Notepad and then type hello world": [
        ("open_anything", {"name": "Notepad"}), ("type_text", {"text": "hello world"})],
    "set the volume to 40 percent": [("set_volume", {"level": "40"})],
    "Can you turn it up please?": [("volume_up", {})],
    "open edge and search for salt and pepper recipes": [
        ("open_anything", {"name": "edge"}), ("search_web", {"query": "salt and pepper recipes"})],
    "play rock and roll": [("play_video", {"query": "rock and roll"})],
    "pause the music": [("play_pause", {})],
    "snap edge to the left": [("snap", {"name": "edge", "side": "left"})],
    "delete my budget file": [("delete_file", {"name": "budget file"})],
    "delete the milk reminder": [("cancel_scheduled", {"text": "milk", "kind": "reminder"})],
    "rename budget to budget 2027": [("rename_file", {"file": "budget", "name": "budget 2027"})],
    "create a folder called college on the desktop": [
        ("create_folder", {"name": "college", "location": "desktop"})],
    "remind me to call mum tomorrow at 5 pm": [
        ("set_reminder", {"text": "call mum", "when": "tomorrow at 5 pm"})],
    "remind me in 10 minutes to check the oven": [
        ("set_reminder", {"text": "check the oven", "when": "in 10 minutes"})],
    "set a timer for ten minutes": [("set_timer", {"duration": "ten minutes"})],
    "start a 5 minute timer": [("set_timer", {"duration": "5 minute"})],
    "every friday at 5 pm, zip my project folder and lock the laptop": [
        ("schedule_command", {"when": "every friday at 5 pm",
                              "command": "zip my project folder and lock the laptop"})],
    "when I say study mode, open notepad and then set the volume to 20": [
        ("teach_routine", {"command": "study mode", "steps": "open notepad and then set the volume to 20"})],
    "email Rahul saying I'll be late": [("send_email", {"to": "Rahul", "message": "I'll be late"})],
    "commit my changes with message fix login": [("git_commit", {"message": "fix login"})],
    "turn off bluetooth": [("bluetooth", {"state": "off"})],
    "turn off the laptop": [("shut_down", {})],
    "select all and copy it": [("shortcut", {"action": "select all"}), ("shortcut", {"action": "copy"})],
    "summarize this page": [("summarise_page", {})],
    "summarize my physics notes": [("summarise_file", {"file": "physics notes"})],
    "summarize this": [("summarise_selection", {})],
}
# These need the language model, so no phrase may grab them.
FOR_THE_MODEL = (
    "what is the capital of France", "who are you", "open edge and fly to the moon",
    "what is photosynthesis", "tell me a joke", "I'm feeling tired today",
)


class ParsingTest(unittest.TestCase):
    def test_commands(self):
        for text, expected in COMMANDS.items():
            with self.subTest(text):
                steps = parse_commands(text) or []
                self.assertEqual([(s.skill, s.args) for s in steps], expected)

    def test_leaves_the_rest_to_the_model(self):
        for text in FOR_THE_MODEL:
            with self.subTest(text):
                self.assertIsNone(parse_commands(text))

    def test_every_phrase_fills_the_required_arguments(self):
        for item in SKILLS.values():
            for phrase in item.phrases:
                with self.subTest(item.name):
                    self.assertLessEqual(set(phrase.groupindex), set(item.params))
                    self.assertLessEqual(set(item.required), set(phrase.groupindex))

    def test_numbers(self):
        for text, expected in {"40": 40, "thirty five": 35, "a hundred": 100, "half": 50, "banana": None}.items():
            with self.subTest(text):
                self.assertEqual(number(text), expected)


class QuestionTest(unittest.TestCase):
    """Asking about a setting must never change it."""

    def skills(self, text):
        return [step.skill for step in parse_commands(text) or []]

    def test_questions_about_the_laptop_are_answered(self):
        for text in (
            "can you tell me which Wi-Fi am I currently connected to?", "Is my wifi on?",
            "Can you check if the screen recording is still on?", "Do screen recordings have sound?",
            "Which bluetooth device is connected?", "How bright is my screen right now?",
            "What laptop is this?", "What is bluetooth?", "what can you do with my files?",
        ):
            self.assertEqual(self.skills(text), ["answer_question"], text)

    def test_other_questions_and_commands_go_elsewhere(self):
        for text, wanted in {
            "turn on wifi": ["wifi"], "what's my battery level": ["battery"],
            "why is my laptop slow": ["check_performance"], "find files that mention bluetooth": ["search_contents"],
            "what's the price of a new laptop": [], "is bluetooth on, and if it is, turn it off": [],
            "how many hours should I sleep": [],
        }.items():
            self.assertEqual(self.skills(text), wanted, text)

    def test_a_plan_cannot_answer_a_question_by_changing_something(self):
        on = [Step("wifi", {"state": "on"})]
        for text in ("which network am I using", "tell me if the internet works", "do recordings have sound"):
            self.assertEqual([s.skill for s in answer_instead(text, on)], ["answer_question"], text)
        delete = [Step("list_open_apps", {}), Step("delete_file", {"name": "app"})]
        self.assertEqual(answer_instead("how do I uninstall an app", delete)[0].skill, "answer_question")
        look = [Step("search_web", {"query": "uninstall an app"})]
        self.assertEqual(answer_instead("how do I uninstall an app", look), look)
        for text in ("get me online", "do a screen recording", "when I'm home turn on the wifi",
                     "if the wifi is off turn it on", "do you mind turning on wifi"):
            self.assertEqual(answer_instead(text, on), on, text)
        mixed = [Step("battery", {}), *on]
        self.assertEqual(answer_instead("what's my battery and turn on wifi", mixed), mixed)

    def test_lookups_are_real_skills(self):
        self.assertLessEqual(LOOKUPS, set(SKILLS))

    def test_real_commands_that_went_wrong(self):
        for text, wanted in {
            "Hey Zoey, can you lower the brightness of my laptop?": ("brightness_down", {}),
            "increase brightness to 30%": ("set_brightness", {"level": "30%"}),
            "turn the volume up to 50": ("set_volume", {"level": "50"}),
            "turn the volume up by 20": ("volume_up", {"amount": "20"}),
            "Hi Zoey, can you turn on screen recording?": ("start_recording", {}),
            "Ok Zoey, you can turn off screen recording": ("stop_recording", {}),
            "record my screen for 30 seconds": ("start_recording", {"duration": "30 seconds"}),
            "So when I say study mode, I want you to open Notepad": (
                "teach_routine", {"command": "study mode", "steps": "open Notepad"}),
        }.items():
            [step] = parse_commands(text) or [None]
            self.assertEqual((step.skill, step.args), wanted, text)


class TimeTest(unittest.TestCase):
    NOW = datetime(2026, 12, 29, 15, 0)  # A Tuesday.

    def test_times(self):
        for text, expected in {
            "in 10 minutes": ((2026, 12, 29, 15, 10), None),
            "in half an hour": ((2026, 12, 29, 15, 30), None),
            "in an hour and 5 minutes": ((2026, 12, 29, 16, 5), None),
            "20 minutes from now": ((2026, 12, 29, 15, 20), None),
            "at 5": ((2026, 12, 29, 17, 0), None),
            "at 9": ((2026, 12, 29, 21, 0), None),
            "at 7 am": ((2026, 12, 30, 7, 0), None),
            "tomorrow at 5 p.m.": ((2026, 12, 30, 17, 0), None),
            "tomorrow at 5": ((2026, 12, 30, 17, 0), None),
            "tomorrow at 9:30": ((2026, 12, 30, 9, 30), None),
            "on friday at 3 pm": ((2027, 1, 1, 15, 0), None),
            "every day at 8 am": ((2026, 12, 30, 8, 0), "daily"),
            "every friday at 5 pm": ((2027, 1, 1, 17, 0), "weekly"),
            "every weekday at 7 am": ((2026, 12, 30, 7, 0), "weekday"),
            "tonight": ((2026, 12, 29, 20, 0), None),
        }.items():
            with self.subTest(text):
                self.assertEqual(parse_when(text, self.NOW), (datetime(*expected[0]), expected[1]))

    def test_nonsense_is_not_a_time(self):
        for text in ("banana", "soon", "at 99"):
            with self.subTest(text):
                self.assertIsNone(parse_when(text, self.NOW))

    def test_repeats_skip_missed_days(self):
        entry = {"at": "2026-12-25T07:00:00", "repeat": "weekday"}
        self.assertEqual(next_time(entry, datetime(2027, 1, 1, 8, 0)), "2027-01-04T07:00:00")


class WakeWordTest(unittest.TestCase):
    def test_wake_word(self):
        for text, expected in {
            "Hey Zoey, what's the time?": "what's the time?",
            "Hey Zoe.": "",
            "Hey, Joey, open Notepad": "open Notepad",
            "Hey everyone, let's start": None,
            "I told Zoey about it": None,
            "": None,
        }.items():
            with self.subTest(text):
                self.assertEqual(after_wake_word(text), expected)


class MisheardTests(unittest.TestCase):
    """Lines a real voice check got wrong."""

    def skills(self, text):
        return [step.skill for step in parse_commands(text) or []]

    def test_still_runs_the_right_command(self):
        for heard, wanted in (
            ("Take the screenshot", ["take_screenshot"]),
            ("a screenshot.", ["take_screenshot"]),
            ("Set the timer for 15 minutes.", ["set_timer"]),
            ("Submarize this page.", ["summarise_page"]),
            ("Turn the brightest down", ["brightness_down"]),
            ("Watch the weather in Mumbai", ["weather"]),
            ("Close the browser and log the laptop.", ["close_app", "lock"]),
        ):
            self.assertEqual(self.skills(heard), wanted, heard)

    def test_leaves_names_and_chat_alone(self):
        [step] = parse_commands("create a folder called log files")
        self.assertEqual(step.args["name"], "log files")
        for text in ("tell me a joke", "my timer is broken", "what is a lock", "log in to github",
                     "clause five of the contract", "fly to the moon"):
            self.assertEqual(self.skills(text), [], text)
