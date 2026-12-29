"""Create, copy, move, rename, zip, tidy, search and delete files."""

import shutil
import subprocess
import time
from pathlib import Path

from win32com.shell import shell, shellcon

from .. import finder
from ..registry import SkillError, skill

NEW_TYPES = {
    "text": ".txt", "markdown": ".md", "python": ".py", "html": ".html", "csv": ".csv",
}
SORT_FOLDERS = {
    "Pictures": {".jpg", ".jpeg", ".png", ".webp", ".gif", ".svg"},
    "Documents": {".pdf", ".doc", ".docx", ".txt", ".md", ".ppt", ".pptx", ".xls", ".xlsx", ".csv"},
    "Videos": {".mp4", ".mkv", ".mov", ".avi"},
    "Music": {".mp3", ".wav", ".flac", ".m4a"},
    "Archives": {".zip", ".rar", ".7z"},
    "Installers": {".exe", ".msi"},
}
A_FILE = r"(?:the |my )?(?:file |document )?(?:called |named )?"


def clean_name(name):
    """Remove characters that Windows doesn't allow, including path separators."""
    cleaned = "".join(c for c in name if c not in '<>:"/\\|?*' and ord(c) >= 32).strip(" .")
    if not cleaned:
        raise SkillError("I need a name for that.")
    return cleaned


def place(name):
    folder = finder.find_folder(name) if name else Path.home() / "Desktop"
    if not folder:
        raise SkillError(f"I couldn't find a folder called {name}.")
    return folder


@skill(
    "Files",
    r"(?:create|make|add)(?: me)? (?:a )?(?:new )?folder (?:called |named )?(?P<name>.+?)(?: (?:in|on|inside) (?:the |my )?(?P<location>.+?)(?: folder)?)?",
)
def create_folder(zoey, name, location=""):
    """Create a folder. It goes on the Desktop unless a location is given."""
    folder = place(location) / clean_name(name)
    if folder.exists():
        return f"There's already a folder called {folder.name} there."
    folder.mkdir()
    return f"Created {folder.name} in {folder.parent.name}."


@skill(
    "Files",
    r"(?:create|make)(?: me)? (?:a )?(?:new )?(?P<kind>text|markdown|python|html|csv)? ?file (?:called |named )(?P<name>.+?)(?: (?:in|on|inside) (?:the |my )?(?P<location>.+?)(?: folder)?)?",
)
def create_file(zoey, name, location="", kind="text"):
    """Create an empty text, markdown, python, html or csv file."""
    name = clean_name(name)
    if not Path(name).suffix:
        name += NEW_TYPES.get(kind.lower(), ".txt")
    path = finder.free_path(place(location) / name)
    path.touch()
    return f"Created {path.name} in {path.parent.name}."


@skill("Files", rf"copy {A_FILE}(?P<file>.+?) (?:to|into) (?:the |my )?(?P<folder>.+?)(?: folder)?")
def copy_file(zoey, file, folder):
    """Copy a file into another folder."""
    source, target = zoey.pick_file(file, any_type=True), place(folder)
    copied = shutil.copy2(source, finder.free_path(target / source.name))
    return f"Copied {Path(copied).name} to {target.name}."


@skill(
    "Files",
    rf"move {A_FILE}(?P<file>.+?) (?:to|into) (?:the |my )?(?P<folder>.+?)(?: folder)?",
    asks_first=True,
)
def move_file(zoey, file, folder):
    """Move a file into another folder."""
    source, target = zoey.pick_file(file, any_type=True), place(folder)
    zoey.confirm(f"Move {source.name} from {source.parent.name} to {target.name}?")
    shutil.move(source, finder.free_path(target / source.name))
    return f"Moved {source.name} to {target.name}."


@skill("Files", rf"rename {A_FILE}(?P<file>.+?) (?:to|as) (?P<name>.+)", asks_first=True)
def rename_file(zoey, file, name):
    """Rename a file."""
    source = zoey.pick_file(file, any_type=True)
    name = clean_name(name)
    if Path(name).suffix.lower() != source.suffix.lower():
        name += source.suffix
    target = source.with_name(name)
    if target.exists():
        raise SkillError(f"There's already a file called {name} there.")
    zoey.confirm(f"Rename {source.name} to {name}?")
    source.rename(target)
    return f"Renamed it to {name}."


@skill("Files", rf"(?:zip|compress) (?:up )?{A_FILE}(?P<name>.+)")
def zip_item(zoey, name):
    """Make a zip file from a folder or file."""
    source = finder.find_folder(name) or zoey.pick_file(name, any_type=True)
    target = finder.free_path(source.with_name(source.stem + ".zip"))
    shutil.make_archive(
        str(target.with_suffix("")), "zip", source if source.is_dir() else source.parent,
        "." if source.is_dir() else source.name,
    )
    return f"Zipped it as {target.name}, in {target.parent.name}."


def recycle(path):
    flags = shellcon.FOF_ALLOWUNDO | shellcon.FOF_NOCONFIRMATION | shellcon.FOF_SILENT
    result, aborted = shell.SHFileOperation((0, shellcon.FO_DELETE, str(path), None, flags))
    if result or aborted or path.exists():
        raise SkillError(f"Windows wouldn't let me delete {path.name}.")


@skill(
    "Files",
    rf"(?:delete|remove|bin|trash) (?!.*\b(?:reminder|timer|alarm|event|task|to-?do|routine|note)\b){A_FILE}(?P<name>.+)",
    asks_first=True,
)
def delete_file(zoey, name):
    """Move a file to the Recycle Bin, where it can be restored."""
    path = zoey.pick_file(name, any_type=True)
    zoey.confirm(f"Move {path.name}, from {path.parent.name}, to the Recycle Bin?")
    recycle(path)
    return f"{path.name} is in the Recycle Bin."


@skill("Files", r"(?:find|look for|where(?:'s| is)) (?:the |my )?(?:file |document )(?:called |named )?(?P<name>.+)", r"where(?:'s| is) (?:the |my )?(?P<name>.+?) (?:file|document)")
def find_file(zoey, name):
    """Say where a file is and show it in File Explorer."""
    path = zoey.pick_file(name, any_type=True)
    subprocess.Popen(f'explorer.exe /select,"{path}"')
    return f"{path.name} is in {path.parent.name}."


@skill("Files", r"(?:find|search for|which) (?:files?|documents?|notes) (?:containing|about|that (?:say|mention|contain)) (?P<text>.+)")
def search_contents(zoey, text):
    """Find documents that contain certain words."""
    from .documents import read_text

    deadline, found = time.time() + 20, []
    for path in sorted(finder.list_files(), key=finder.modified_time, reverse=True):
        if time.time() > deadline or len(found) == 5:
            break
        if path.suffix.lower() in {".txt", ".md", ".pdf", ".docx", ".csv"}:
            try:
                if text.lower() in read_text(path).lower():
                    found.append(path)
            except (SkillError, OSError):
                continue
    if not found:
        return f"I couldn't find a document that mentions {text}."
    return "I found " + ", ".join(f"{p.name} in {p.parent.name}" for p in found) + "."


@skill("Files", r"(?:what are|show|list)(?: me)? my (?:recent|latest|newest) files")
def recent_files(zoey):
    """List the files changed most recently."""
    newest = sorted(finder.list_files(), key=finder.modified_time, reverse=True)[:5]
    return "Your newest files are " + ", ".join(p.name for p in newest) + "."


@skill(
    "Files",
    r"(?:organi[sz]e|sort|tidy|clean)(?: up| out)? (?:the |my )?(?P<folder>.+?)(?: folder)?",
    asks_first=True,
)
def organise_folder(zoey, folder):
    """Sort the loose files in a folder into subfolders by type."""
    target = place(folder)
    moves = []
    for path in target.iterdir():
        for name, types in SORT_FOLDERS.items():
            if path.is_file() and path.suffix.lower() in types:
                moves.append((path, target / name))
    if not moves:
        return f"{target.name} is already tidy."
    names = sorted({destination.name for _, destination in moves})
    zoey.confirm(f"Sort {len(moves)} files in {target.name} into {', '.join(names)}?")
    for path, destination in moves:
        destination.mkdir(exist_ok=True)
        shutil.move(path, finder.free_path(destination / path.name))
    return f"Sorted {len(moves)} files."


@skill("Files", r"empty (?:the |my )?(?:recycle bin|trash|bin)", asks_first=True)
def empty_recycle_bin(zoey):
    """Permanently delete everything in the Recycle Bin."""
    size, count = shell.SHQueryRecycleBin(None)
    if not count:
        return "The Recycle Bin is already empty."
    zoey.confirm(f"Permanently delete {count} items from the Recycle Bin? This can't be undone.")
    shell.SHEmptyRecycleBin(0, None, 1 | 2 | 4)  # No extra prompt, progress or sound.
    return "The Recycle Bin is empty."
