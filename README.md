# Zoey

A voice assistant for Windows that runs on your own laptop. Hold **Ctrl + Space**
in any app, say what you want, and let go.

Speech recognition (Whisper) and the language model (Qwen3 4B, through Ollama) both
run locally. Zoey only goes online for things that need it: weather, news, YouTube,
web pages and email.

## Start

Double-click `Zoey.bat`. To type in a terminal instead, run `Zoey.bat --text`.

## Things to say

| | |
|---|---|
| Apps | "Open Notepad and then type hello", "Snap Edge to the left" |
| Files | "Open my budget spreadsheet", "Tidy my downloads" |
| Laptop | "Set the volume to 40", "Why is my laptop slow?" |
| Planning | "Remind me to call mum tomorrow at 5 pm", "Good morning" |
| Web | "What's the weather?", "Summarise this page" |
| Study | "Quiz me on my biology notes", "Make a presentation about solar energy" |
| Writing | Select some text, then "make it more formal" |
| Coding | "Run my tests", "Commit my changes" |
| Screen | "What's on my screen?", "Click Settings", "Record my screen for 30 seconds" |
| Questions | "Which Wi-Fi am I on?", "How charged are my headphones?", "How do I rename a file?" |

Click **What I can do** in Zoey's window for the full list.

## If she mishears you

Close Zoey, double-click `Voice Check.bat` and read 15 short commands. It shows how many
words she got right, and which ones she missed. The recordings stay in `data/voice_check`
on your laptop, and you can delete them at any time.

Zoey picks up the microphone when she starts, so restart her after plugging in a headset.

## Her log

Zoey keeps a private log in `data/log.json`: what she heard, what she did, and whether you
said it was right or wrong. It never leaves your laptop, and helps find what to fix next.

- **Kept:** your last 1,000 commands, word for word, your yes or no answers, and your corrections.
- **Left out:** her replies, your answers to other questions, and talk she overhears.
- **To clear it:** close Zoey and delete the file.

## Teach her

- **Correct a mistake:** say "that's wrong", then the right steps: "open Edge, then
  search for cats". She does them, and remembers them for next time.
- **Teach a routine:** "When I say study mode, open Notepad and then set the volume to 20."
- **Unteach:** "Forget the routine study mode."

## Safety

- Asking a question never changes anything on your laptop.
- Deleting, moving, sending, pushing and shutting down always need a spoken yes.
- Deleted files go to the Recycle Bin.
- Zoey won't press buttons that spend money, and never handles passwords.
- What she learns stays in the `data` folder, which Git ignores.

## Set up on a new laptop

1. Install [Python 3.12](https://www.python.org/), [Ollama](https://ollama.com/) and the
   [Visual C++ runtime](https://aka.ms/vs/17/release/vc_redist.x64.exe).
2. In this folder, run:

   ```powershell
   py -m venv .venv
   .venv\Scripts\python.exe -m pip install -r requirements.txt
   ollama pull qwen3:4b
   ```

3. Optional, for reading and sending email: `.venv\Scripts\python.exe -m app.setup_email`

## Add a skill

Put a function in `app/skills`. The docstring tells the model when to use it, and the
optional phrases run it instantly.

```python
@skill("Fun", r"flip a coin")
def flip_coin(zoey):
    """Flip a coin."""
    return random.choice(["Heads.", "Tails."])
```

Run the tests with `.venv\Scripts\python.exe -m unittest`.
