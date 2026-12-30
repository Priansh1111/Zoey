"""Tests for cleaning up microphone sound. No microphone needed."""

import ctypes
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy

from app import speech
from app.voice_check import mistakes, plain

RATE = 48000


def tone(pitch, level, seconds=1.0):
    return level * numpy.sin(2 * numpy.pi * pitch * numpy.arange(int(RATE * seconds)) / RATE)


def strength(audio, pitch):
    spectrum = numpy.abs(numpy.fft.rfft(audio)) * 2 / len(audio)
    return spectrum[round(pitch * len(audio) / speech.SAMPLE_RATE)]


class CleaningTests(unittest.TestCase):
    def test_keeps_the_voice_and_drops_the_rumble(self):
        audio = speech.clean(tone(30, 0.5) + tone(1000, 0.1) + 0.2, RATE)
        self.assertEqual(len(audio), speech.SAMPLE_RATE)
        self.assertAlmostEqual(strength(audio, 1000), 0.1, places=3)
        self.assertLess(strength(audio, 30), 0.001)

    def test_works_at_other_microphone_rates(self):
        sound = 0.1 * numpy.sin(2 * numpy.pi * 440 * numpy.arange(44100) / 44100)
        audio = speech.clean(sound, 44100)
        self.assertEqual(len(audio), speech.SAMPLE_RATE)
        self.assertAlmostEqual(strength(audio, 440), 0.1, places=3)

    def test_boosts_quiet_speech_but_not_silence(self):
        self.assertAlmostEqual(numpy.abs(speech.boost(tone(500, 0.03))).max(), 0.6, places=1)
        silence = tone(500, 0.0001)
        self.assertIs(speech.boost(silence), silence)
        self.assertEqual(len(speech.boost(numpy.zeros(0, "float32"))), 0)

    def test_names_the_microphone_problem(self):
        for level, problem in ((0.0001, "silent"), (0.005, "quiet"), (0.1, None), (3, "loud")):
            sound = numpy.clip(tone(500, level), -1, 1)
            self.assertEqual(speech.find_problem(sound, speech.clean(sound, RATE)), problem)


class MicrophoneTests(unittest.TestCase):
    def test_can_be_started_from_any_thread(self):
        with patch.object(speech.sounddevice, "InputStream"):
            speech.open_microphone(None, raw=False)
        results = []

        def check():
            kind, detail = ctypes.c_int(), ctypes.c_int()
            results.append(ctypes.windll.ole32.CoGetApartmentType(ctypes.byref(kind), ctypes.byref(detail)))

        thread = threading.Thread(target=check)
        thread.start()
        thread.join()
        self.assertEqual(results, [0])  # Anything else means Windows sound isn't set up there.


class TranscribingTests(unittest.TestCase):
    def hear(self, text, confidence, **options):
        segment = SimpleNamespace(text=text, avg_logprob=confidence)
        self.model = Mock(transcribe=Mock(return_value=([segment], None)))
        with patch.object(speech, "load_model", return_value=self.model), patch("builtins.print"):
            return speech.transcribe(numpy.zeros(speech.SAMPLE_RATE, "float32"), **options)

    def test_asks_again_instead_of_guessing(self):
        self.assertEqual(self.hear("move this window left", -0.4), "move this window left")
        self.assertEqual(self.hear("fields and then go right", -1.2), "")
        self.assertEqual(self.hear("yes", -1.2), "yes")

    def test_long_recordings_get_no_command_hints(self):
        self.assertEqual(self.hear("the lecture was unclear", -1.2, commands=False), "the lecture was unclear")
        self.assertIsNone(self.model.transcribe.call_args.kwargs["hotwords"])


class ScoringTests(unittest.TestCase):
    def test_counts_wrong_words(self):
        same = mistakes(plain("Set the volume to forty percent."), plain("set the volume to 40%"))
        self.assertEqual(same, 0)
        self.assertEqual(mistakes(plain("open my notes"), plain("open the notes please")), 2)
        self.assertEqual(mistakes(plain("open my notes"), []), 3)


if __name__ == "__main__":
    unittest.main()