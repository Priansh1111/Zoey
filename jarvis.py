"""Jarvis: say "open my budget file" and it opens.

    python jarvis.py          talk to it
    python jarvis.py --text   type instead (handy for testing)
"""

import json
import re
import sys

import ollama

from file_opener import file_name_hints, find_files, learn_correction, open_file, words

BRAIN_MODEL = "llama3.2:3b"
SPEECH_MODEL = "small.en"
SAMPLE_RATE = 16000
HISTORY_MESSAGES = 10
KEEP_LOADED = "30m"  # How long Ollama keeps the model in memory between requests.

SYSTEM_PROMPT = """You are Jarvis, a polite and concise voice assistant.
Reply in clear, natural English, in one or two short sentences.

Choose one action for each message:
- "open_file": the user asks you to open a file. Put the words describing the file
  in file_query, including its type if they said it. Example: "open my budget
  spreadsheet" gives file_query "budget spreadsheet".
- "unsupported": the user asks you to do anything else on the computer, such as
  deleting, moving, renaming or editing a file, playing music, launching an app or
  sending a message. "Delete my budget file" is unsupported, not open_file.
- "chat": conversation, general knowledge and questions about you. Leave
  file_query empty and answer in reply from what you know. Examples: "what can you
  do?" is chat, with the reply "I can open files for you, and we can chat."
  "How many days are in a week?" is chat, with the reply "There are seven."

Opening files is the only thing you can do on this computer. Never claim to have
done something you didn't."""

DECISION_SCHEMA = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": ["open_file", "unsupported", "chat"]},
        "file_query": {"type": "string"},
        "reply": {"type": "string"},
    },
    "required": ["action", "file_query", "reply"],
}

NUMBER_WORDS = {
    "1": 0, "one": 0, "first": 0,
    "2": 1, "two": 1, "second": 1,
    "3": 2, "three": 2, "third": 2,
}
# Common mishearings of the numbers, trusted only in very short answers.
NUMBER_SOUNDALIKES = {"won": 0, "to": 1, "too": 1, "tree": 2, "free": 2}

YES_WORDS = {"yes", "yeah", "yep", "yup", "ya", "yah", "sure", "correct", "right", "okay", "ok"}
NO_WORDS = {"no", "nope", "nah", "not", "none", "neither", "wrong", "cancel", "dont"}


# A direct "open ..." command, including common mishearings of "open".
OPEN_COMMAND = re.compile(
    r"^(?:(?:hey|hi|okay|ok|please|jarvis|can you|could you|would you)\W+)*"
    r"(?:h?open|oh pen)\s+(?:up\s+)?(.+)$",
    re.IGNORECASE,
)


class TextInterface:
    def listen(self):
        return input("\nYou: ").strip()

    def listen_again(self):
        return ""  # Typed text has no second hearing.

    def say(self, text):
        print(f"Jarvis: {text}")


class VoiceInterface:
    def __init__(self):
        # Imported here so --text works without any audio setup.
        import sounddevice
        import win32com.client
        from faster_whisper import WhisperModel

        print("Loading speech recognition (the first run downloads it)...")
        self.sounddevice = sounddevice
        self.whisper = WhisperModel(SPEECH_MODEL, device="cpu", compute_type="int8")
        self.voice = win32com.client.Dispatch("SAPI.SpVoice")
        self.hints = file_name_hints() or None

    def listen(self):
        import numpy

        input("\nPress Enter to talk...")
        chunks = []
        with self.sounddevice.InputStream(
            samplerate=SAMPLE_RATE,
            channels=1,
            dtype="float32",
            callback=lambda data, *_: chunks.append(data.copy()),
        ):
            input("Listening. Press Enter when you're done.")
        if not chunks:
            return ""
        self.last_audio = numpy.concatenate(chunks).flatten()
        text = self.transcribe()
        print(f"You: {text or '(nothing heard)'}")
        return text

    def listen_again(self):
        """Replay the last recording, this time expecting words from your file names.

        The hints help with names but garble ordinary speech, so they are only a
        second opinion.
        """
        return self.transcribe(hotwords=self.hints)

    def transcribe(self, hotwords=None):
        segments, _ = self.whisper.transcribe(
            self.last_audio, language="en", vad_filter=True, hotwords=hotwords
        )
        return " ".join(s.text.strip() for s in segments).strip()

    def say(self, text):
        print(f"Jarvis: {text}")
        self.voice.Speak(text)


def decide(history):
    """Ask the model what to do. The schema forces a valid, parseable answer."""
    response = ollama.chat(
        model=BRAIN_MODEL,
        messages=[{"role": "system", "content": SYSTEM_PROMPT}, *history],
        format=DECISION_SCHEMA,
        options={"temperature": 0.2},
        keep_alive=KEEP_LOADED,
    )
    return json.loads(response.message.content)


def preload_brain():
    """Load the model up front so the first reply isn't slow."""
    print("Loading the language model (this can take a minute or two)...")
    try:
        ollama.generate(model=BRAIN_MODEL, keep_alive=KEEP_LOADED)
    except (ConnectionError, ollama.ResponseError) as error:
        print(f"Couldn't load it: {error}")


def answer_words(text):
    return re.findall(r"\w+", text.lower().replace("'", ""))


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


def open_request(text):
    """Return what to open if this is a plain "open ..." command, else None."""
    match = OPEN_COMMAND.match(text.strip())
    return match.group(1).strip(" .,!?") if match else None


def spoken_query(text, file_query):
    """Drop any words the model added that weren't actually said."""
    said = set(words(text))
    return " ".join(w for w in words(file_query) if w in said) or text


def hear_again(ui):
    """Listen again with file name hints. Returns matching files, if any."""
    text = ui.listen_again()
    if not text:
        return []
    return find_files(open_request(text) or text)[0]


def handle_open_file(query, ui):
    """Find and open a file. Returns what happened, for Jarvis to say."""
    matches, sure = find_files(query)
    if not sure:
        # Hints can make Whisper hear a file name that wasn't said, so these
        # matches still need a yes from the user.
        matches = hear_again(ui) or matches
    if not matches:
        return f"I couldn't find a file matching {query}."

    path = matches[0]
    if len(matches) > 1:
        options = ". ".join(
            f"{i}: {p.name}, in {p.parent.name}" for i, p in enumerate(matches, 1)
        )
        intro = "I found a few" if sure else f"I heard {query}. Did you mean one of these"
        ui.say(f"{intro}. {options}. Which number?")
        index = pick_number(ui.listen(), len(matches))
        if index is None:
            return "Okay, I won't open anything."
        path = matches[index]
    elif not sure:
        ui.say(f"I heard {query}. Did you mean {path.name}?")
        if not is_yes(ui.listen()):
            return "Okay, I won't open it. Please try saying it another way."

    if not sure:
        learn_correction(query, path)
    try:
        open_file(path)
    except OSError:
        return f"I found {path.name}, but Windows couldn't open it."
    return f"Opening {path.name}."


def main():
    ui = TextInterface() if "--text" in sys.argv else VoiceInterface()
    preload_brain()
    ui.say("Hello, I'm Jarvis. Which file should I open? Say goodbye to quit.")
    history = []

    while True:
        text = ui.listen()
        if not text:
            continue
        if re.sub(r"[^a-z ]", "", text.lower()).strip() in {
            "goodbye", "goodbye jarvis", "bye", "exit", "quit",
        }:
            ui.say("Goodbye.")
            return

        history.append({"role": "user", "content": text})
        request = open_request(text)
        try:
            if request:
                decision = {"action": "open_file", "file_query": request, "reply": ""}
            else:
                decision = decide(history)
        except ConnectionError:
            history.pop()
            ui.say("I can't reach Ollama. Please check that it's running.")
            continue
        except ollama.ResponseError as error:
            history.pop()
            print(f"Ollama error: {error.error}")
            ui.say("My language model returned an error.")
            continue
        except json.JSONDecodeError:
            history.pop()
            ui.say("Sorry, I didn't follow that. Please try again.")
            continue

        if decision["action"] == "open_file":
            reply = handle_open_file(request or spoken_query(text, decision["file_query"]), ui)
        elif decision["action"] == "unsupported":
            reply = "I can't do that yet. For now, I can only open files."
        else:
            reply = decision["reply"] or "Sorry, could you say that again?"
        ui.say(reply)

        # Record what really happened, not what the model expected to happen.
        history.append({"role": "assistant", "content": json.dumps({**decision, "reply": reply})})
        history = history[-HISTORY_MESSAGES:]


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nGoodbye.")
