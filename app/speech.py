"""Hearing and speaking: the microphone, Whisper, the voice, and the wake word."""

import ctypes
import queue
import re
import threading
import time
from ctypes import wintypes
from functools import lru_cache

import numpy
import sounddevice

from .config import SPEECH_MODEL
from .matching import similarity, words

SAMPLE_RATE = 16000
BLOCK = 512  # 32 ms of sound.

_model = None
_model_lock = threading.Lock()


def run_at_full_speed():
    """Stop Windows slowing Zoey down on battery, which made listening four times slower."""
    kernel32 = ctypes.windll.kernel32
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    state = (wintypes.ULONG * 3)(1, 1, 0)  # Version 1, execution speed, not throttled.
    process = wintypes.HANDLE(kernel32.GetCurrentProcess())
    kernel32.SetProcessInformation(process, 4, state, ctypes.sizeof(state))  # 4: power throttling.


def load_model():
    global _model
    with _model_lock:
        if _model is None:
            from faster_whisper import WhisperModel

            run_at_full_speed()
            _model = WhisperModel(SPEECH_MODEL, device="cpu", compute_type="int8")
    return _model


# Words Whisper should lean towards. Keep this a plain list: when it was given example
# commands and couldn't make out a recording, it sometimes repeated one of them instead.
COMMAND_WORDS = (
    "Zoey, Notepad, YouTube, brightness, volume, screenshot, folder, semester, timer, "
    "reminder, summarise, translate, laptop, lock"
)
UNSURE = -1.0  # Whisper's own confidence. Clear speech scores about -0.4.


def transcribe(audio, hints=None, commands=True):
    """Turn speech into text. Use commands=False for long recordings, such as lectures."""
    if len(audio) < SAMPLE_RATE // 4:
        return ""  # A quarter of a second is a slip of the finger, not a command.
    model = load_model()
    if commands:
        hints = hints or COMMAND_WORDS
    with _model_lock:
        segments, _ = model.transcribe(audio, language="en", vad_filter=True, hotwords=hints)
        segments = list(segments)
    text = " ".join(s.text.strip() for s in segments).strip()
    if commands and len(text.split()) > 3:
        # Better to ask again than to act on a guess. Short answers always score lower.
        if sum(s.avg_logprob for s in segments) / len(segments) < UNSURE:
            print(f"[speech] Too unclear to trust: {text}")
            return ""
    return text

def transcribe_file(path):
    import av

    resampler = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)
    parts = []
    with av.open(str(path)) as container:
        for frame in container.decode(audio=0):
            parts += [f.to_ndarray().flatten() for f in resampler.resample(frame)]
    if not parts:
        return ""
    return transcribe(numpy.concatenate(parts).astype("float32") / 32768, commands=False)


def loudness(block):
    """Return 0 to 1, roughly as loud as it sounds."""
    level = float(numpy.sqrt(numpy.mean(block**2)))
    return min(1.0, level * 9) ** 0.6


def clean(audio, rate):
    """Turn raw microphone sound into 16 kHz speech without the rumble below a voice."""
    audio = audio - audio.mean()
    size = round(len(audio) * SAMPLE_RATE / rate)
    spectrum = numpy.fft.rfft(audio)
    pitch = numpy.fft.rfftfreq(len(audio), 1 / rate)
    spectrum *= numpy.clip((pitch - 60) / 40, 0, 1)
    return (numpy.fft.irfft(spectrum[: size // 2 + 1], size) * size / len(audio)).astype("float32")


def boost(audio):
    """Bring quiet speech up to a normal volume."""
    peak = float(numpy.percentile(numpy.abs(audio), 99.9)) if len(audio) else 0
    return audio * min(40, 0.6 / peak) if peak > SILENT else audio


@lru_cache(maxsize=1)
def allow_sound_on_any_thread():
    """Set up COM once for the whole app. Without it, Windows only lets some threads use the microphone."""
    ctypes.windll.ole32.CoIncrementMTAUsage(ctypes.byref(ctypes.c_void_p()))


def open_microphone(on_sound, raw=True):
    """Open the microphone, paused. Returns the stream.

    Laptop sound drivers "improve" the microphone for calls, and can filter out quiet or
    accented speech along with the noise. Raw mode gives Whisper what the microphone heard.
    """
    allow_sound_on_any_thread()
    settings = {"dtype": "float32", "callback": lambda data, *_: on_sound(data.mean(axis=1))}
    if raw:
        try:
            wasapi = next(a for a in sounddevice.query_hostapis() if "WASAPI" in a["name"])
            device = sounddevice.query_devices(wasapi["default_input_device"])
            options = sounddevice.WasapiSettings()
            options._streaminfo.streamOption = 1  # Raw. sounddevice has no public name for it.
            rate = int(device["default_samplerate"])
            return sounddevice.InputStream(
                device=wasapi["default_input_device"], samplerate=rate, blocksize=rate * BLOCK // SAMPLE_RATE,
                channels=min(2, device["max_input_channels"]), extra_settings=options, **settings,
            )
        except (StopIteration, AttributeError, sounddevice.PortAudioError) as error:
            print(f"[microphone] Raw mode isn't available, using the normal one: {error}")
    return sounddevice.InputStream(samplerate=SAMPLE_RATE, blocksize=BLOCK, channels=1, **settings)


class Recorder:
    """Records only while you hold the keys.

    The microphone is set up once and then paused. Setting it up on every press took almost
    half a second, which cut off the first word.
    """

    TAIL = 0.3  # Seconds to keep recording after release, so the last word isn't cut off.

    def __init__(self, on_level, raw=True):
        self.on_level = on_level
        self.raw = raw
        self.stream = None
        self.blocks = []
        self.hearing = threading.Event()
        self.problem = None
        self.lock = threading.Lock()

    def _receive(self, sound):
        self.blocks.append(sound)
        self.hearing.set()
        self.on_level(loudness(sound - sound.mean()))

    def warm_up(self):
        """Do the slow first start now, so the next command isn't cut off."""
        with self.lock:
            if not self.stream:
                self.stream = open_microphone(self._receive, self.raw)
                self.stream.start()
                self.hearing.wait(1)
                self.stream.stop()

    def start(self):
        """Start recording. Returns once sound is really arriving."""
        with self.lock:
            self.blocks = []
            self.hearing.clear()
            try:
                self.stream = self.stream or open_microphone(self._receive, self.raw)
                self.stream.start()
            except sounddevice.PortAudioError:  # Often a headset that was unplugged.
                self._close()
                self.stream = open_microphone(self._receive, self.raw)
                self.stream.start()
        self.hearing.wait(1)

    def stop(self, tail=TAIL):
        """Stop, and return clean speech. `problem` then says what was wrong with it, if anything."""
        with self.lock:
            if not self.stream:
                return numpy.zeros(0, "float32")
            if tail:
                time.sleep(tail)
            self.stream.stop()
            if not self.blocks:
                self.problem = "silent"
                self._close()  # Look for the microphone again next time.
                return numpy.zeros(0, "float32")
            sound = numpy.concatenate(self.blocks)
            audio = clean(sound, self.stream.samplerate)
            self.problem = find_problem(sound, audio)
            if self.problem == "silent" and len(audio) > SAMPLE_RATE:
                self._close()
                # Reopening is slow, so do it now rather than when you next press the keys.
                threading.Thread(target=self.warm_up).start()
            return boost(audio)

    def _close(self):
        if self.stream:
            self.stream.close(ignore_errors=True)
            self.stream = None


SILENT, QUIET = 0.0005, 0.01  # Peak levels, where 1 is the loudest possible.


def find_problem(sound, audio):
    """Return "silent", "quiet", "loud" or None for a recording."""
    peak = float(numpy.percentile(numpy.abs(audio), 99.9))
    if peak <= SILENT:
        return "silent"
    if peak < QUIET:
        return "quiet"
    return "loud" if float((numpy.abs(sound) > 0.98).mean()) > 0.01 else None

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
        with open_microphone(blocks.put) as stream:
            while self.running.is_set():
                try:
                    block = blocks.get(timeout=0.5)
                except queue.Empty:
                    continue
                if self.is_busy():  # Zoey shouldn't answer her own voice.
                    speech, recent, quiet = [], [], 0
                    continue
                level = float(numpy.std(block))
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
                self.on_level(loudness(block - block.mean()))
                quiet = 0 if loud else quiet + 1
                if quiet > 25 or len(speech) > 15 * SAMPLE_RATE / BLOCK:  # 0.8 s of silence.
                    if quiet <= 25:  # It never went quiet, so this is the room and not a person.
                        noise = level
                    audio, speech, quiet = numpy.concatenate(speech), [], 0
                    self.on_level(0)
                    if len(audio) > stream.samplerate * 1.2:
                        self.on_speech(boost(clean(audio, stream.samplerate)))
