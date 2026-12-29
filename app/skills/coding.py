"""Open, run and test projects, explain errors, and use Git."""

import json
import os
import shutil
import subprocess
from pathlib import Path

from .. import finder, knowledge, windows
from ..matching import compare, pick, words
from ..registry import SkillError, skill

MARKERS = {
    ".git", "package.json", "pyproject.toml", "requirements.txt", "main.py", "app.py",
    "manage.py", "pom.xml", "Cargo.toml", "go.mod",
}


def find_project(name=""):
    """Return a project folder by name, or the one used last."""
    if not name or name.lower() in ("it", "this", "project", "the project", "my project"):
        last = knowledge.settings.load().get("project")
        if not last or not Path(last).is_dir():
            raise SkillError("Which project? Open one first, by saying: open project, and its name.")
        return Path(last)
    wanted = [w for w in words(name) if w != "project"]
    found = []
    for root, dirs, names in finder.walk():
        if MARKERS & (set(names) | ({".git"} if (root / ".git").exists() else set())):
            found.append((*compare(wanted, words(root.name)), root))
    matches, _ = pick(found)
    if not matches:
        raise SkillError(f"I couldn't find a project called {name}.")
    # A project's own folder beats folders inside it.
    project = min(matches, key=lambda p: len(p.parts))
    knowledge.settings.update(lambda s: s.update(project=str(project)))
    return project


def python_for(project):
    for folder in (".venv", "venv"):
        local = project / folder / "Scripts" / "python.exe"
        if local.exists():
            return str(local)
    return "py" if shutil.which("py") else "python"


def run_command(project):
    package = project / "package.json"
    if package.exists():
        scripts = json.loads(package.read_text(encoding="utf-8")).get("scripts", {})
        for name in ("dev", "start"):
            if name in scripts:
                return ["npm", "run", name]
    if (project / "manage.py").exists():
        return [python_for(project), "manage.py", "runserver"]
    for name in ("main.py", "app.py", "run.py"):
        if (project / name).exists():
            return [python_for(project), name]
    if (project / "Cargo.toml").exists():
        return ["cargo", "run"]
    raise SkillError(f"I don't know how to run {project.name}.")


def test_command(project):
    if (project / "package.json").exists():
        return ["npm", "test"]
    if (project / "Cargo.toml").exists():
        return ["cargo", "test"]
    return [python_for(project), "-m", "unittest"]


def git(project, *arguments):
    program = shutil.which("git") or r"C:\Program Files\Git\cmd\git.exe"
    if not Path(program).exists():
        raise SkillError("Git isn't installed.")
    done = subprocess.run(
        [program, "-C", str(project), *arguments], capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=120, creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if done.returncode:
        print(f"[git] {done.stderr.strip()[:400]}")
        raise SkillError("Git reported a problem: " + (done.stderr or done.stdout).strip()[:150])
    return done.stdout.rstrip()  # Leading spaces mean something in git status.


@skill("Coding", r"open (?:the |my )?project (?P<name>.+)", r"open (?:the |my )?(?P<name>.+?) project")
def open_project(zoey, name):
    """Open a coding project in VS Code, or in File Explorer and a terminal."""
    project = find_project(name)
    code = shutil.which("code")
    if code:
        subprocess.Popen([code, str(project)], creationflags=subprocess.CREATE_NO_WINDOW)
    else:
        os.startfile(project)
        subprocess.Popen(["powershell"], cwd=project, creationflags=subprocess.CREATE_NEW_CONSOLE)
    return f"Opening {project.name}."


@skill("Coding", r"run (?:the |my )?(?:project|code)(?: (?P<name>.+))?", r"run (?:the |my )?(?P<name>.+?) project", asks_first=True)
def run_project(zoey, name=""):
    """Run a coding project in a new terminal."""
    project = find_project(name)
    command = run_command(project)
    zoey.confirm(f"Run {project.name} with {' '.join(Path(c).name for c in command)}?")
    line = " ".join(f'"{c}"' if " " in c else c for c in command)
    subprocess.Popen(["cmd", "/k", line], cwd=project, creationflags=subprocess.CREATE_NEW_CONSOLE)
    return f"Running {project.name}."


@skill("Coding", r"(?:run|check) (?:the |my )?tests?(?: (?:for|in|on) (?:the |my )?(?P<name>.+))?", asks_first=True)
def run_tests(zoey, name=""):
    """Run a project's tests and say how they went."""
    project = find_project(name)
    zoey.confirm(f"Run the tests in {project.name}?")
    command = test_command(project)
    command[0] = shutil.which(command[0]) or command[0]
    try:
        done = subprocess.run(
            command, cwd=project, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=300, creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        raise SkillError("I couldn't finish running the tests.") from None
    if done.returncode == 0:
        return "All the tests passed."
    return "Some tests failed. " + zoey.write(
        "Say which tests failed and why, in two short spoken sentences.",
        (done.stdout + done.stderr)[-6000:],
    )


@skill("Coding", r"explain (?:this|the|that) (?:error|code)", r"what does this (?:error|code) (?:mean|do)", r"what(?:'s| is) wrong with (?:this|my) code")
def explain_code(zoey):
    """Explain the selected code or error, or an error visible on the screen."""
    text = windows.get_selection().strip()
    if not text:
        from .screen import screen_text

        text = screen_text()
    return zoey.write(
        "Explain this code or error for a student in three short spoken sentences, "
        "including how to fix it if it's an error.", text[:8000],
    )


@skill("Coding", r"(?:what(?:'s| is) (?:the |my )?)?git status(?: (?:of|for) (?P<name>.+))?", r"what (?:have i|did i) changed?(?: in (?P<name>.+))?")
def git_status(zoey, name=""):
    """Say which files changed in a project."""
    project = find_project(name)
    changed = git(project, "status", "--porcelain").splitlines()
    branch = git(project, "branch", "--show-current") or "no branch"
    if not changed:
        return f"{project.name} has no changes, on {branch}."
    names = ", ".join(Path(line[3:].strip('"')).name for line in changed[:5])
    return f"{len(changed)} files changed in {project.name}, on {branch}: {names}."


@skill("Coding", r"commit(?: (?:my |the |these )?changes)?(?: (?:to|in) (?P<name>.+?))?(?: (?:with (?:the )?message|saying) (?P<message>.+))?", asks_first=True)
def git_commit(zoey, message="", name=""):
    """Commit the changes in a project, with a message."""
    project = find_project(name)
    changed = git(project, "status", "--porcelain")
    if not changed:
        return "There's nothing to commit."
    if not message:
        message = zoey.write(
            "Write a Git commit message for this change: one line under 60 characters, starting "
            "with a verb such as Add or Fix.",
            changed[:1500] + "\n" + git(project, "diff", "HEAD", "--stat")[:3000],
        ).splitlines()[0].strip('"` ')
    zoey.confirm(f"Commit {len(changed.splitlines())} files in {project.name} as: {message}?")
    git(project, "add", "-A")
    git(project, "commit", "-m", message)
    return "Committed."


@skill("Coding", r"push(?: (?:my |the |these )?(?:changes|code|commits))?(?: (?:to|in|from) (?P<name>.+?))?(?: to github)?", asks_first=True)
def git_push(zoey, name=""):
    """Push a project's commits to GitHub."""
    project = find_project("" if name.lower() in ("github", "git") else name)
    branch = git(project, "branch", "--show-current")
    zoey.confirm(f"Push {project.name}, branch {branch}, to GitHub?")
    git(project, "push", "-u", "origin", branch)
    return "Pushed."
