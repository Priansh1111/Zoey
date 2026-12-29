"""Find files and folders from a spoken description.

The language model never supplies a path. It only passes on the words you said,
and this module matches them against files that really exist.
"""

import os
from pathlib import Path

from .config import Store
from .matching import compare, pick, words

HOME_FOLDERS = ("Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos")
SEARCH_FOLDERS = [Path.home() / name for name in HOME_FOLDERS]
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
OPENABLE = set().union(*TYPE_WORDS.values())
# These can be moved, renamed and so on, but not opened.
KNOWN = OPENABLE | {".zip", ".py", ".js", ".ts", ".html", ".css", ".json", ".java", ".c", ".cpp"}

FILLER_WORDS = {
    "a", "an", "the", "my", "file", "folder", "document", "called", "named", "please", "open",
}

corrections = Store("corrections", dict)


def walk(folders=None):
    for folder in folders or SEARCH_FOLDERS:
        for root, dirs, names in os.walk(folder):
            dirs[:] = [d for d in dirs if d not in SKIP_FOLDERS and not d.startswith(".")]
            yield Path(root), dirs, names


def list_files(folders=None, types=OPENABLE):
    for root, _, names in walk(folders):
        for name in names:
            path = root / name
            # Names starting with ~$ are Office lock files.
            if path.suffix.lower() in types and not name.startswith("~$"):
                yield path


def score(query, path):
    """Return (match by sound or spelling, match by spelling alone). 1.0 is great."""
    query_words = [w for w in words(query) if w not in FILLER_WORDS]
    hints = [w for w in query_words if w in TYPE_WORDS]
    wanted = [w for w in query_words if w not in TYPE_WORDS]
    name_words = words(path.stem)
    if not query_words or not name_words:
        return 0.0, 0.0
    # With only a type, as in "open my pdf", any file of that type will do.
    by_sound, by_spelling = compare(wanted, name_words) if wanted else (0.8, 0.8)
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


def find_files(query, folders=None, limit=3, types=OPENABLE):
    """Return (best matches, sure). See matching.pick for what they mean."""
    learned = corrections.load().get(correction_key(query))
    if learned and Path(learned).is_file():
        return [Path(learned)], True
    matches, sure = pick([(*score(query, p), p) for p in list_files(folders, types)])
    return sorted(matches, key=modified_time, reverse=True)[:limit], sure


def find_folder(query):
    """Return the folder that best fits the words, or None."""
    wanted = [w for w in words(query) if w not in FILLER_WORDS]
    if not wanted:
        return None
    for folder in SEARCH_FOLDERS:
        if [folder.name.lower().rstrip("s")] == [w.rstrip("s") for w in wanted]:
            return folder
    found = [(*compare(wanted, words(d)), root / d) for root, dirs, _ in walk() for d in dirs]
    matches, sure = pick(found)
    return max(matches, key=modified_time) if matches and sure else None


def correction_key(query):
    return " ".join(w for w in words(query) if w not in FILLER_WORDS)


def learn_correction(query, path):
    """Remember that these heard words mean this file."""
    corrections.update(lambda known: known.update({correction_key(query): str(path)}))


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


def open_path(path):
    if path.is_file() and path.suffix.lower() not in OPENABLE:
        raise ValueError(f"Not allowed to open {path.suffix} files")
    os.startfile(path)


def free_path(path):
    """Add a number if the name is taken, so nothing is ever overwritten."""
    candidate, count = path, 2
    while candidate.exists():
        candidate = path.with_name(f"{path.stem} ({count}){path.suffix}")
        count += 1
    return candidate
