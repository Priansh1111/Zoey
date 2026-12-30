"""Tests for the private log of what Zoey heard and did."""

from types import SimpleNamespace
from unittest.mock import Mock, patch

from app import brain, log
from app.__main__ import Desk
from app.registry import SKILLS, SkillError, Step, skill

from .helpers import ZoeyTest


@skill("Test", r"ring (?P<what>.+)")
def ring(zoey, what):
    """Test skill."""
    if what == "nothing":
        raise SkillError("There's nothing to ring.")
    if what == "mum":
        zoey.ask("What's her number?")
    if what == "everyone":
        zoey.confirm("Ring everyone?")
    return "Secret reply."


# Keep the test skill out of the way of the other test files.
RING = SKILLS.pop("ring")


class LogTest(ZoeyTest):
    def setUp(self):
        super().setUp()
        patcher = patch.dict(SKILLS, {"ring": RING})
        patcher.start()
        self.addCleanup(patcher.stop)

    def last(self):
        return log.entries.load()[-1]

    def test_records_what_was_heard_and_done(self):
        self.zoey().handle("Hey Zoey, ring the bell.", "voice")
        entry = self.last()
        self.assertEqual((entry["heard"], entry["how"]), ("Hey Zoey, ring the bell.", "voice"))
        self.assertEqual(entry["steps"], [{"skill": "ring", "args": {"what": "the bell"}}])
        self.assertEqual((entry["matched_by"], entry["result"]), ("phrase", "done"))

    def test_records_failures_and_refusals(self):
        self.zoey().handle("ring nothing")
        self.assertEqual(self.last()["result"], "failed: There's nothing to ring.")
        self.zoey("yet").handle("ring everyone")
        self.assertEqual((self.last()["result"], self.last()["answers"]), ("cancelled", ["yet"]))

    def test_records_a_crash(self):
        with patch.object(brain, "plan", side_effect=ConnectionError):
            with self.assertRaises(ConnectionError):
                self.zoey().handle("do something odd")
        self.assertEqual(self.last()["result"], "crashed: ConnectionError")

    def test_records_chat_and_refused_plans(self):
        with patch.object(brain, "plan", return_value=("chat", [], "Hello!")):
            self.zoey().handle("how are you")
        self.assertEqual((self.last()["matched_by"], self.last()["result"]), ("model", "just talked"))
        steps = [Step("ring", {"what": "one"}), Step("ring", {"what": "two"})]
        with patch.object(brain, "plan", return_value=("do", steps, "")):
            self.zoey("no").handle("prepare everything")
        self.assertEqual((len(self.last()["steps"]), self.last()["result"]), (2, "cancelled"))

    def test_correction_marks_the_original_command(self):
        zoey = self.zoey("ring the gong", "yes")
        zoey.handle("Ring the bell, please.")
        zoey.handle("That's wrong.")
        first, second = log.entries.load()
        self.assertEqual(first["feedback"], "wrong")
        self.assertEqual(first["wanted"], [{"skill": "ring", "args": {"what": "the gong"}}])
        self.assertEqual(second["matched_by"], "correction")

    def test_abandoned_correction_still_counts_as_wrong(self):
        zoey = self.zoey("never mind")
        zoey.handle("ring the bell")
        zoey.handle("that's wrong")
        first = log.entries.load()[0]
        self.assertEqual((first["feedback"], "wanted" in first), ("wrong", False))

    def test_praise_marks_the_command_right(self):
        zoey = self.zoey()
        zoey.handle("ring the bell")
        zoey.handle("well done")
        self.assertEqual(log.entries.load()[0]["feedback"], "right")

    def test_leaves_out_replies_and_open_answers(self):
        self.zoey("555 0199").handle("ring mum")
        saved = log.entries.path.read_text(encoding="utf-8")
        self.assertNotIn("0199", saved)
        self.assertNotIn("Secret", saved)

    def test_keeps_only_the_newest(self):
        with patch.object(log, "LIMIT", 3):
            for number in range(5):
                self.zoey().handle(f"ring {number}")
        self.assertEqual([e["heard"] for e in log.entries.load()], ["ring 2", "ring 3", "ring 4"])

    def test_a_locked_log_never_stops_a_command(self):
        zoey = self.zoey()
        with patch.object(log.entries, "save", side_effect=PermissionError("in use")), patch("builtins.print"):
            zoey.handle("ring the bell")
        self.assertEqual(zoey.ui.said, ["Secret reply."])

    def test_notes_speech_that_was_not_caught(self):
        desk = SimpleNamespace(speech=SimpleNamespace(SAMPLE_RATE=100), show=Mock(), waiting_for_answer=False)
        with patch("builtins.print"):
            Desk.take(desk, [0] * 10, "")  # Just a tap of the keys.
            self.assertEqual(log.entries.load(), [])
            Desk.take(desk, [0] * 100, "")
            Desk.take(desk, [0] * 100, "", "quiet")
        results = [e["result"] for e in log.entries.load()]
        self.assertEqual(results, ["not heard: unclear", "not heard: quiet"])

    def test_knows_voice_from_typing(self):
        for audio, how in (([0], "voice"), (None, "typed")):
            Desk.work(SimpleNamespace(audio=audio, zoey=self.zoey()), "ring the bell")
            self.assertEqual(self.last()["how"], how)
