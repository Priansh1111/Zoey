"""Shared test setup. Nothing here touches your real files, data or windows."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from zoey import config, finder, skills  # noqa: F401
from zoey.assistant import Zoey

FILES = (
    "Budget_2026.xlsx", "My-Résumé.pdf", "holiday photo.jpg", "budget_tool.exe",
    "Chemistry Assignment.docx", "Invoice March.pdf", "Vaccine Certificate.pdf",
    "notes/Physics Notes.docx", "notes/Physics Notes.pdf", "node_modules/readme.md",
)


class FakeUI:
    def __init__(self, *answers, second_hearing=""):
        self.answers = list(answers)
        self.second_hearing = second_hearing
        self.said = []

    def listen(self):
        return self.answers.pop(0) if self.answers else ""

    def listen_again(self):
        return self.second_hearing

    def say(self, text):
        self.said.append(text)

    def show(self, event, **details):
        pass


class ZoeyTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name, "files")
        for name in FILES:
            path = self.folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(name, encoding="utf-8")
        self.replace(config, "DATA", Path(temp.name, "data"))
        self.replace(finder, "SEARCH_FOLDERS", [self.folder])

    def replace(self, target, name, value):
        patcher = patch.object(target, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)
        return value

    def zoey(self, *answers, **options):
        return Zoey(FakeUI(*answers, **options))
