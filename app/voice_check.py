"""Check how well Zoey hears you: python -m app.voice_check

You read 15 commands. The recordings stay in data/voice_check on this laptop, where you
can delete them at any time.
"""

import json
import re
import sys
import threading
import time
import wave

import numpy

from . import config, speech
from .__main__ import MIC_ADVICE
from .hotkey import HoldToTalk
from .matching import number

FOLDER = config.DATA / "voice_check"
WAYS = {"normal": False, "raw": True}  # Both ways of using the microphone, recorded together.
SENTENCES = (
    "Hey Zoey, what time is it?",
    "Open my chemistry assignment.",
    "Open Notepad and then type hello.",
    "Set the volume to forty percent.",
    "What's the weather in Mumbai?",
    "Remind me to call Rahul tomorrow at five.",
    "Search for physics videos on YouTube.",
    "Take a screenshot.",
    "Create a folder called Semester Five.",
    "Turn the brightness down.",
    "Move this window to the left.",
    "Summarise this page.",
    "Quiz me on my biology notes.",
    "Set a timer for fifteen minutes.",
    "Close the browser and lock the laptop.",
)


def plain(text):
    """Split into words, so that "40%" and "forty percent" count as the same."""
    text = text.lower().replace("%", " percent ").replace("'", "")
    found = [str(number(w) if number(w) is not None else w) for w in re.findall(r"\w+", text)]
    return ["summarise" if word == "summarize" else word for word in found]


def mistakes(said, heard):
    """Count the words that were wrong, missing or added."""
    row = list(range(len(heard) + 1))
    for i, word in enumerate(said, 1):
        last, row[0] = row[0], i
        for j, other in enumerate(heard, 1):
            last, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, last + (word != other))
    return row[-1]


def save(path, audio):
    with wave.open(str(path), "wb") as file:
        file.setparams((1, 2, speech.SAMPLE_RATE, 0, "NONE", None))
        file.writeframes((numpy.clip(audio, -1, 1) * 32767).astype("int16").tobytes())


def load(path):
    with wave.open(str(path)) as file:
        sound = numpy.frombuffer(file.readframes(file.getnframes()), dtype="int16")
    return sound.astype("float32") / 32768


def start_all(recorders):
    """Start together. One after another, the second would miss the first word."""
    threads = [threading.Thread(target=recorder.start) for recorder in recorders]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()


def record():
    FOLDER.mkdir(parents=True, exist_ok=True)
    recorders = {way: speech.Recorder(lambda level: None, raw) for way, raw in WAYS.items()}
    for recorder in recorders.values():
        recorder.warm_up()
    pressed, finished = threading.Event(), threading.Event()
    keys = HoldToTalk(
        lambda: (finished.clear(), start_all(recorders.values()), pressed.set()),
        finished.set,
    )
    name = keys.start()
    if not name:
        sys.exit("Another app is using Ctrl + Space. Close Zoey and try again.")
    print(f"Hold {name} while you read each line out loud, the way you normally talk.\n")
    for index, sentence in enumerate(SENTENCES, 1):
        while True:
            pressed.clear()
            print(f"{index:2} of {len(SENTENCES)}:  {sentence}")
            pressed.wait()
            finished.wait()
            time.sleep(speech.Recorder.TAIL)
            sounds = {way: recorder.stop(tail=0) for way, recorder in recorders.items()}
            problem = recorders["raw"].problem
            if problem != "silent" and len(sounds["raw"]) > speech.SAMPLE_RATE * 0.8:
                break
            print("      I didn't catch that. Hold the keys the whole time you speak.")
        if problem:
            print(f"      {MIC_ADVICE[problem]}")
        for way, audio in sounds.items():
            save(FOLDER / f"{index:02}_{way}.wav", audio)
    (FOLDER / "sentences.json").write_text(json.dumps(SENTENCES), encoding="utf-8")


def score(way):
    """Return (words said, words wrong, seconds per command, the misheard lines)."""
    total = wrong = 0
    misheard = []
    start = time.time()
    sentences = json.loads((FOLDER / "sentences.json").read_text(encoding="utf-8"))
    for index, sentence in enumerate(sentences, 1):
        heard = speech.transcribe(load(FOLDER / f"{index:02}_{way}.wav"))
        errors = mistakes(plain(sentence), plain(heard))
        total += len(plain(sentence))
        wrong += errors
        if errors:
            misheard.append(f"   {sentence}\n     heard: {heard or '(nothing)'}")
    return total, wrong, (time.time() - start) / len(sentences), misheard


def main():
    if "--score" not in sys.argv:
        record()
        print("\nThank you. Checking what Zoey heard...")
    speech.load_model()
    for way, title in (("normal", "The old way"), ("raw", "The new way")):
        total, wrong, seconds, misheard = score(way)
        right = max(0, round(100 * (total - wrong) / total))
        print(f"\n{title}: {right}% of words right, {seconds:.1f} seconds per command")
        print("\n".join(misheard))


if __name__ == "__main__":
    main()