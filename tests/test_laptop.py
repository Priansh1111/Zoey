"""Tests for answering questions about the laptop, and for recording the screen."""

import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from app import brain, laptop, recorder
from app.registry import SkillError
from app.skills import recording, web

from .helpers import ZoeyTest


class AnswerTest(ZoeyTest):
    def test_answers_from_real_facts(self):
        self.replace(laptop, "facts", lambda: ["The name of the Wi-Fi network in use is Home."])
        with patch.object(brain, "write", return_value="You're on Home.") as write:
            zoey = self.zoey()
            zoey.handle("which wifi am I connected to?")
        self.assertEqual(zoey.ui.said, ["You're on Home."])
        self.assertIn("in use is Home", write.call_args.args[1])

    def test_uses_the_connection_name_when_windows_hides_the_wifi(self):
        self.replace(laptop, "netsh", lambda *_: [])
        profile = SimpleNamespace(Name="Home", InterfaceAlias="Wi-Fi", IPv4Connectivity=4, IPv6Connectivity=0)
        self.replace(laptop, "query", lambda *_: [profile])
        self.assertIn("The name of the Wi-Fi network in use is Home.", list(laptop.wifi()))

    def test_one_broken_detail_does_not_hide_the_rest(self):
        def broken():
            raise OSError("no such thing")

        self.replace(laptop, "READERS", (broken, lambda: ["Fine."]))
        with patch("builtins.print"):
            self.assertEqual(laptop.facts(), ["The broken details can't be read right now.", "Fine."])

    def test_my_city_is_not_a_name(self):
        self.replace(web, "my_city", lambda _: "Pune")
        self.replace(web, "weather_report", lambda city: f"Sunny in {city}.")
        for text, reply in {"will it rain in my city today?": "Sunny in Pune.",
                            "will it rain in Mumbai today?": "Sunny in Mumbai."}.items():
            zoey = self.zoey()
            zoey.handle(text)
            self.assertEqual(zoey.ui.said, [reply])

    def test_any_browser_is_not_a_website(self):
        with patch.object(web.webbrowser, "open") as opened:
            web.go_to("any browser")
            web.go_to("youtube in any browser")
        self.assertEqual([c.args[0] for c in opened.call_args_list], ["https://google.com", "https://youtube.com"])


class RecordingTest(ZoeyTest):
    def setUp(self):
        super().setUp()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.replace(recorder, "FOLDER", Path(temp.name))
        self.replace(recording, "FOLDER", Path(temp.name))
        self.recorder = self.replace(recording, "recorder", recorder.ScreenRecorder())

    def test_never_claims_to_record_when_it_failed(self):
        with patch.object(self.recorder, "_record", side_effect=OSError("no screen")), patch("builtins.print"):
            with self.assertRaises(SkillError):
                recording.start_recording(self.zoey())
        self.assertFalse(self.recorder.running)

    def test_says_when_there_is_nothing_to_stop_or_show(self):
        for action in (recording.stop_recording, recording.show_recording):
            with self.assertRaises(SkillError):
                action(self.zoey())

    def test_says_lengths(self):
        self.assertEqual([recording.say_length(s) for s in (0, 1, 60, 125)],
                         ["0 seconds", "1 second", "1 minute", "2 minutes and 5 seconds"])
