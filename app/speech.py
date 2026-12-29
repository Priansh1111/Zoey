"""Hearing and speaking: the microphone, Whisper, the voice, and the wake word."""

import queue
import re
import threading

import numpy
import sounddevice

from .config import SPEECH_MODEL
from .matching import similarity, words

SAMPLE_RATE = 16000
BLOCK = 512  # 32 ms of sound.

_model = None
_model_lock = threading.Lock()


def load_model():
    global _model
    with _model_lock:
        if _model is None:
            from faster_whisper import WhisperModel

            _model = WhisperModel(SPEECH_MODEL, device="cpu", compute_type="int8")
    return _model


def transcribe(audio, hints=None):
    if len(audio) < SAMPLE_RATE // 4:
        return ""  # A quarter of a second is a slip of the finger, not a command.
    model = load_model()
    with _model_lock:
        segments, _ = model.transcribe(audio, language="en", vad_filter=True, hotwords=hints)
        return " ".join(s.text.strip() for s in segments).strip()


def transcribe_file(path):
    import av

    resampler = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)
    parts = []
    with av.open(str(path)) as container:
        for frame in container.decode(audio=0):
            parts += [f.to_ndarray().flatten() for f in resampler.resample(frame)]
    if not parts:
        return ""
    return transcribe(numpy.concatenate(parts).astype("float32") / 32768)


def loudness(block):
    """Return 0 to 1, roughly as loud as it sounds."""
    level = float(numpy.sqrt(numpy.mean(block**2)))
    return min(1.0, level * 9) ** 0.6


class Recorder:
    """Records only while you hold the keys, so the microphone is off otherwise."""

    def __init__(self, on_level):
        self.on_level = on_level
        self.stream = None
        self.blocks = []

    def start(self):
        self.blocks = []

        def receive(data, *_):
            self.blocks.append(data[:, 0].copy())
            self.on_level(loudness(data))

        self.stream = sounddevice.InputStream(
            samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=BLOCK, callback=receive
        )
        self.stream.start()

    def stop(self):
        if self.stream:
            self.stream.stop()
            self.stream.close()
            self.stream = None
        return numpy.concatenate(self.blocks) if self.blocks else numpy.zeros(0, "float32")


class Voice:
    """Speaks with the Windows voice, on its own thread so it can be interrupted."""

    def __init__(self):
        self.lines = queue.Queue()
        self.interrupted = threading.Event()
        threading.Thread(target=self._run, daemon=True, name="voice").start()

    def _run(self):
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        speaker = win32com.client.Dispatch("SAPI.SpVoice")
        voices = speaker.GetVoices()
        for index in range(voices.Count):
            if "Zira" in voices.Item(index).GetDescription():
                speaker.Voice = voices.Item(index)
        speaker.Rate = 1
        while True:
            text, done = self.lines.get()
            if not self.interrupted.is_set():
                speaker.Speak(text, 1 | 16)  # In the background, and never read as markup.
                while not speaker.WaitUntilDone(50):
                    if self.interrupted.is_set():
                        speaker.Speak("", 1 | 2)  # Drops whatever is left to say.
                        break
            done.set()

    def say(self, text):
        """Speak, and return when finished or interrupted."""
        self.interrupted.clear()
        done = threading.Event()
        self.lines.put((text, done))
        done.wait()

    def stop(self):
        self.interrupted.set()


NAME_SOUNDS = ("zoey", "zoe", "zoie", "zoeey", "joey", "zowie", "chloe", "soey")


def after_wake_word(text):
    """Return what follows "hey Zoey", "" for the name alone, or None if it wasn't said."""
    found = re.match(r"\W*(?:hey|hay|hi|okay|ok|a)\W+(\w+)\W*(.*)", text, re.IGNORECASE | re.DOTALL)
    if not found:
        return None
    name = (words(found.group(1)) or [""])[0]
    if name in NAME_SOUNDS or similarity(name, "zoey")[1] >= 0.75:
        return found.group(2).strip()
    return None


class WakeListener:
    """Listens for "Hey Zoey". Everything is processed on this laptop and then dropped."""

    def __init__(self, on_speech, on_level, is_busy):
        self.on_speech = on_speech
        self.on_level = on_level
        self.is_busy = is_busy
        self.running = threading.Event()

    def start(self):
        if not self.running.is_set():
            self.running.set()
            threading.Thread(target=self._run, daemon=True, name="wake word").start()

    def stop(self):
        self.running.clear()

    def _run(self):
        blocks = queue.Queue()
        noise, speech, quiet = 0.01, [], 0
        recent = []  # A little sound from before the speech, so the first word isn't cut.
        with sounddevice.InputStream(
            samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=BLOCK,
            callback=lambda data, *_: blocks.put(data[:, 0].copy()),
        ):
            while self.running.is_set():
                try:
                    block = blocks.get(timeout=0.5)
                except queue.Empty:
                    continue
                if self.is_busy():  # Zoey shouldn't answer her own voice.
                    speech, recent, quiet = [], [], 0
                    continue
                level = float(numpy.sqrt(numpy.mean(block**2)))
                loud = level > max(0.008, noise * 3)
                if not speech:
                    recent = [*recent[-12:], block]
                    if loud:
                        speech = recent
                        recent = []
                    else:
                        noise = 0.95 * noise + 0.05 * level
                    continue
                speech.append(block)
                self.on_level(loudness(block))
                quiet = 0 if loud else quiet + 1
                if quiet > 25 or len(speech) > 15 * SAMPLE_RATE / BLOCK:  # 0.8 s of silence.
                    audio, speech, quiet = numpy.concatenate(speech), [], 0
                    self.on_level(0)
                    if len(audio) > SAMPLE_RATE * 1.2:
                        self.on_speech(audio)
