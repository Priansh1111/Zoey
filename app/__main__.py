"""Start Zoey.

    python -m app          her window, voice and Ctrl + Space
    python -m app --text   type in the terminal instead (handy for testing)
"""

import os
import queue
import re
import subprocess
import sys
import threading
import webbrowser

from . import brain, config, finder, knowledge, log, skills  # noqa: F401  (skills registers itself)
from .assistant import STOP, Zoey, is_yes
from .registry import SKILLS, tidy
from .skills import planner

FAREWELL = re.compile(r"(?:good ?bye|bye|bye bye|quit|exit)(?: zoey)?|(?:close|quit|exit) zoey", re.I)

MIC_ADVICE = {
    "silent": "Your microphone sent no sound. Check that it isn't muted.",
    "quiet": "You sound very quiet. Move closer, or turn the microphone up in Windows.",
    "loud": "You're too loud for the microphone. Move back a little.",
}


class Terminal:
    def listen(self):
        return input("\nYou: ").strip()

    def listen_again(self):
        return ""  # Typed text has no second hearing.

    def say(self, text):
        print(f"Zoey: {text}")

    def show(self, event, **details):
        if event == "step" and details["total"] > 1:
            print(f"  [{details['index']}/{details['total']}] {details['text']}")


class Desk:
    """Connects the window, the microphone and the voice to the assistant."""

    ANSWER_SECONDS = 60

    def __init__(self):
        from . import hotkey, server, speech

        self.speech = speech
        self.heard = queue.Queue()  # Things you said or typed, waiting for their turn.
        self.audio = None
        self.recording = threading.Lock()
        self.waiting_for_answer = False
        self.speaking = False
        self.busy = False
        self.closing = threading.Event()
        self.server = server.Server(config.PORT, {
            "command": self.on_typed, "hold": self.on_hold, "stop": lambda _: self.stop(),
            "wake": self.on_wake_toggle, "library": lambda _: self.library(),
            "forget": self.on_forget,
        })
        self.voice = speech.Voice()
        self.recorder = speech.Recorder(lambda level: self.show("level", value=round(level, 3)))
        self.wake = speech.WakeListener(
            self.on_overheard, lambda level: self.show("level", value=round(level, 3)),
            lambda: self.speaking or self.recording.locked(),
        )
        self.keys = hotkey.HoldToTalk(self.press, self.release)
        self.zoey = Zoey(self)
        self.hints = None

    # --- What the assistant uses ---

    def show(self, event, **details):
        if event == "thinking":
            event, details = "state", {"value": "thinking"}
        self.server.send(event, **details)

    def say(self, text):
        print(f"Zoey: {text}")
        self.show("said", text=text)
        self.show("state", value="speaking")
        self.speaking = True
        try:
            self.voice.say(text)
        finally:
            self.speaking = False
            self.show("state", value="working" if self.busy else "idle")

    def listen(self):
        """Wait for an answer to a question. Returns "" if there isn't one."""
        self.waiting_for_answer = True
        self.show("state", value="waiting")
        try:
            return self.heard.get(timeout=self.ANSWER_SECONDS)
        except queue.Empty:
            return ""
        finally:
            self.waiting_for_answer = False
            self.show("state", value="working")

    def listen_again(self):
        """Replay the last recording, this time expecting words from your file names."""
        if self.audio is None:
            return ""
        if self.hints is None:
            self.hints = finder.file_name_hints()
        return self.speech.transcribe(self.audio, self.hints or None)

    # --- Input ---

    def press(self):
        self.voice.stop()
        if not self.recording.acquire(blocking=False):
            return
        try:
            self.recorder.start()
            self.show("state", value="listening")
        except Exception as error:  # Usually a missing or blocked microphone.
            print(f"[microphone] {error}")
            self.recording.release()
            self.show("notice", text="I can't use the microphone. Check Windows privacy settings.")

    def release(self):
        if not self.recording.locked():
            return
        audio = self.recorder.stop()
        problem = self.recorder.problem
        self.recording.release()
        self.show("level", value=0)
        self.show("state", value="thinking")
        # On its own thread, so you can hold the keys again straight away.
        threading.Thread(target=lambda: self.take(audio, self.speech.transcribe(audio), problem)).start()

    def take(self, audio, text, problem=None):
        if problem:
            print(f"[microphone] {MIC_ADVICE[problem]}")
            self.show("notice", text=MIC_ADVICE[problem])
        if not text:
            if len(audio) >= self.speech.SAMPLE_RATE // 2:  # Shorter is a slip of the finger.
                log.add_unheard(problem or "unclear")
            if not problem:
                self.show("notice", text="I didn't catch any words. Hold the keys while you speak.")
            self.show("state", value="waiting" if self.waiting_for_answer else "idle")
            return
        self.receive(text, audio)

    def receive(self, text, audio=None):
        print(f"\nYou: {text}")
        self.show("heard", text=text)
        # "Stop" shouldn't wait behind the thing it is meant to stop.
        if STOP.fullmatch(tidy(text)) and self.busy:
            return self.stop()
        self.audio = audio
        self.heard.put(text)

    def on_hold(self, data):
        self.press() if data.get("down") else threading.Thread(target=self.release).start()

    def on_typed(self, data):
        text = str(data.get("text", "")).strip()[:2000]
        if text:
            self.voice.stop()
            self.receive(text)

    def on_overheard(self, audio):
        text = self.speech.transcribe(audio)
        command = self.speech.after_wake_word(text)
        if self.waiting_for_answer and text:
            self.receive(command or text, audio)
        elif command:
            self.receive(command, audio)
        elif command == "":
            self.receive("Hey Zoey", audio)

    def on_wake_toggle(self, data):
        on = bool(data.get("on"))
        knowledge.settings.update(lambda s: s.update(wake=on))
        self.wake.start() if on else self.wake.stop()
        self.show("wake", on=on)

    def on_forget(self, data):
        knowledge.forget(str(data.get("command", "")))
        return self.library()

    def stop(self):
        self.zoey.stop_requested.set()
        self.voice.stop()
        if self.waiting_for_answer:
            self.heard.put("")

    def library(self):
        """Everything the window's side panel shows."""
        groups = {}
        for item in SKILLS.values():
            groups.setdefault(item.group, []).append({
                "name": item.name.replace("_", " ").capitalize(),
                "description": item.description, "asks": item.asks_first,
            })
        routines = [
            {"command": r["command"], "worked": r["worked"], "failed": r["failed"],
             "steps": [s["skill"].replace("_", " ") for s in r["steps"]]}
            for r in knowledge.routines.load()
        ]
        return {
            "skills": groups, "routines": routines, "todos": planner.todos.load(),
            "schedule": sorted(planner.schedule.load(), key=lambda e: e["at"]),
        }

    # --- Running ---

    def on_due(self, entry):
        """Queue a timer, reminder or scheduled command for the main loop."""
        self.heard.put(entry)

    def warm_up_microphone(self):
        if self.recording.acquire(blocking=False):
            try:
                self.recorder.warm_up()
            except Exception as error:
                print(f"[microphone] {error}")
            finally:
                self.recording.release()
                self.show("level", value=0)

    def open_window(self):
        for folder in (os.environ.get("ProgramFiles(x86)", ""), os.environ.get("ProgramFiles", "")):
            edge = os.path.join(folder, "Microsoft", "Edge", "Application", "msedge.exe")
            if os.path.exists(edge):
                subprocess.Popen([edge, f"--app={self.server.address}", "--window-size=1180,780"])
                return
        webbrowser.open(self.server.address)

    def run(self):
        self.server.start()
        self.show("state", value="starting")
        name = self.keys.start()
        self.show("hotkey", name=name or "")
        wake = bool(knowledge.settings.load().get("wake"))
        self.show("wake", on=wake)
        self.open_window()
        print("Getting ready. The first start after a reboot can take a minute or two...")
        loading = threading.Thread(target=self.speech.load_model)
        loading.start()
        threading.Thread(target=self.warm_up_microphone).start()
        brain.preload()
        loading.join()
        planner.run_scheduler(self.on_due, self.closing)
        if wake:
            self.wake.start()
        self.say(f"Hi, I'm Zoey. Hold {name.replace(' + ', ' and ')} to talk." if name else "Hi, I'm Zoey.")
        while not self.closing.is_set():
            self.show("state", value="idle")
            item = self.heard.get()
            self.busy = True
            self.show("state", value="working")
            try:
                if not self.work(item):
                    return
            except Exception as error:  # Keep going whatever happens to one command.
                print(f"[zoey] {type(error).__name__}: {error}")
                self.say("Sorry, something went wrong with that.")
            finally:
                self.busy = False
                self.show("done")

    def work(self, item):
        """Handle one spoken command or due entry. Returns False to quit."""
        if isinstance(item, dict):
            if item["kind"] == "command":
                self.say(f"It's time to {item['text']}.")
                self.zoey.handle(item["text"], "scheduled")
            else:
                self.show("reminder", text=item["text"])
                prefix = "Reminder: " if item["kind"] == "reminder" else ""
                self.say(f"{prefix}{item['text']}")
        elif item and FAREWELL.fullmatch(tidy(item)):
            self.say("Goodbye.")
            self.show("closed")
            self.closing.set()
            return False
        elif item and re.fullmatch(r"(?:hey |hi )?zoey", item.strip(" .!?,"), re.I):
            self.say("I'm listening.")
        elif item:
            self.zoey.handle(item, "typed" if self.audio is None else "voice")
        return True


def run_terminal():
    ui = Terminal()
    zoey = Zoey(ui)
    brain.preload()
    ui.say("Hi, I'm Zoey. What can I do? Say goodbye to quit.")
    while True:
        text = ui.listen()
        if FAREWELL.fullmatch(tidy(text) or ""):
            return ui.say("Goodbye.")
        zoey.handle(text)


def main():
    try:
        run_terminal() if "--text" in sys.argv else Desk().run()
    except (KeyboardInterrupt, EOFError):
        print("\nGoodbye.")


if __name__ == "__main__":
    main()
