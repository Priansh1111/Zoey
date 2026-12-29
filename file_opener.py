"""Find a file from a spoken description and open it.

The language model never supplies a path. It only passes on the words you said,
and this module matches them against files that really exist.
"""

import json
import os
import re
import unicodedata
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

SEARCH_FOLDERS = [
    Path.home() / name
    for name in ("Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos")
]

SKIP_FOLDERS = {"node_modules", "venv", "env", "__pycache__", "site-packages"}

# Words that hint at a file type, and the extensions they mean.
TYPE_WORDS = {
    "pdf": {".pdf"},
    "word": {".doc", ".docx"},
    "excel": {".xls", ".xlsx", ".csv"},
    "spreadsheet": {".xls", ".xlsx", ".csv"},
    "powerpoint": {".ppt", ".pptx"},
    "presentation": {".ppt", ".pptx"},
    "text": {".txt", ".md"},
    "photo": {".jpg", ".jpeg", ".png", ".webp"},
    "picture": {".jpg", ".jpeg", ".png", ".webp"},
    "image": {".jpg", ".jpeg", ".png", ".webp", ".gif"},
    "video": {".mp4", ".mkv", ".mov", ".avi"},
    "song": {".mp3", ".wav", ".flac", ".m4a"},
}

# Only these types can be opened, so a misheard command can't run a program.
ALLOWED_EXTENSIONS = set().union(*TYPE_WORDS.values())

FILLER_WORDS = {"a", "an", "the", "my", "file", "document", "called", "named", "please", "open"}

SURE_SCORE = 0.8  # Spelled closely enough to open without asking.
MAYBE_SCORE = 0.75  # Sounds close enough to ask "did you mean...?"
TIE_MARGIN = 0.05

CORRECTIONS_FILE = Path(__file__).with_name("corrections.json")

# Spellings that share a sound, then consonants that accents often swap.
SOUND_SPELLINGS = [
    (r"^kn", "n"), (r"^wr", "r"), (r"ph", "f"), (r"tion|sion", "shn"),
    (r"dge|j", "g"), (r"ck", "k"), (r"x", "ks"), (r"c(?=[eiy])", "s"),
]
SOUND_GROUPS = str.maketrans("bfvwdgcqz", "pppptkkks")


def words(text):
    """'My_Résumé-2026' -> ['my', 'resume', '2026']"""
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text)
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.findall(r"[^\W_]+", text.lower())


def list_files(folders=None):
    for folder in folders or SEARCH_FOLDERS:
        for root, dirs, names in os.walk(folder):
            dirs[:] = [d for d in dirs if d not in SKIP_FOLDERS and not d.startswith(".")]
            for name in names:
                path = Path(root, name)
                # Names starting with ~$ are Office lock files.
                if path.suffix.lower() in ALLOWED_EXTENSIONS and not name.startswith("~$"):
                    yield path


def sound_key(word):
    """Reduce a word to its consonant sounds, merging ones that accents often swap.

    'physics' and 'fizziks' give the same key, as do 'very' and 'wery'.
    """
    for spelling, sound in SOUND_SPELLINGS:
        word = re.sub(spelling, sound, word)
    key = "".join(c for c in word.translate(SOUND_GROUPS) if c not in "aeiouyh")
    return re.sub(r"(.)\1+", r"\1", key)


@lru_cache(maxsize=100_000)
def similarity(heard, name):
    """Return (how alike they sound or look, how alike they are spelled)."""
    spelled = SequenceMatcher(None, heard, name).ratio()
    heard_key, name_key = sound_key(heard), sound_key(name)
    if min(len(heard_key), len(name_key)) < 2:
        return spelled, spelled  # Too short for the sound to mean much.
    sound = SequenceMatcher(None, heard_key, name_key).ratio()
    return max(spelled, 0.7 * sound + 0.3 * spelled), spelled


def score(query, path):
    """Return (match by sound or spelling, match by spelling alone). 1.0 is great."""
    query_words = [w for w in words(query) if w not in FILLER_WORDS]
    hints = [w for w in query_words if w in TYPE_WORDS]
    wanted = [w for w in query_words if w not in TYPE_WORDS]
    name_words = words(path.stem)
    if not query_words or not name_words:
        return 0.0, 0.0

    if wanted:
        pairs = [[similarity(w, n) for n in name_words] for w in wanted]
        by_sound = sum(max(p[0] for p in row) for row in pairs) / len(wanted)
        by_spelling = sum(max(p[1] for p in row) for row in pairs) / len(wanted)
        # Speech recognition may split or join words ("bud jet"), so also compare
        # everything heard, run together, with each run of words in the name.
        heard = "".join(wanted)
        for i in range(len(name_words)):
            for j in range(i + 1, min(i + 4, len(name_words)) + 1):
                sound, spelled = similarity(heard, "".join(name_words[i:j]))
                by_sound = max(by_sound, sound)
                by_spelling = max(by_spelling, spelled)
        whole_sound, whole_spelled = similarity(heard, "".join(name_words))
        by_sound = 0.8 * by_sound + 0.2 * whole_sound
        by_spelling = 0.8 * by_spelling + 0.2 * whole_spelled
    else:
        by_sound = by_spelling = 0.8  # Only a type was given, as in "open my pdf".

    bonus = 0.0
    for hint in hints:
        matches = path.suffix.lower() in TYPE_WORDS[hint] or hint in name_words
        bonus += 0.1 if matches else -0.2
    return by_sound + bonus, by_spelling + bonus


def modified_time(path):
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def find_files(query, folders=None, limit=3):
    """Return (best matches, sure).

    More than one match means it's too close to call. If sure is False, the match
    relies on sound or a loose spelling, so check with the user before opening.
    """
    learned = load_corrections().get(correction_key(query))
    if learned and Path(learned).is_file():
        return [Path(learned)], True

    scored = [(*score(query, p), p) for p in list_files(folders)]
    spelled = [(s, p) for _, s, p in scored if s >= SURE_SCORE]
    sure = bool(spelled)
    candidates = spelled or [(s, p) for s, _, p in scored if s >= MAYBE_SCORE]
    if not candidates:
        return [], False
    top = max(s for s, _ in candidates)
    close = [p for s, p in candidates if s >= top - TIE_MARGIN]
    return sorted(close, key=modified_time, reverse=True)[:limit], sure


def correction_key(query):
    return " ".join(w for w in words(query) if w not in FILLER_WORDS)


def load_corrections():
    try:
        return json.loads(CORRECTIONS_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def learn_correction(query, path):
    """Remember that these heard words mean this file."""
    corrections = load_corrections()
    corrections[correction_key(query)] = str(path)
    CORRECTIONS_FILE.write_text(
        json.dumps(corrections, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def file_name_hints(limit=40):
    """Words from your most recent files, to help speech recognition expect them."""
    hints = {}
    for path in sorted(list_files(), key=modified_time, reverse=True):
        for word in words(path.stem):
            if len(word) > 2 and word.isalpha():
                hints[word] = None
        if len(hints) >= limit:
            break
    return " ".join(list(hints)[:limit])


def open_file(path):
    if path.suffix.lower() not in ALLOWED_EXTENSIONS:
        raise ValueError(f"Not allowed to open {path.suffix} files")
    os.startfile(path)
