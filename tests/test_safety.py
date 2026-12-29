"""Risky actions need a clear yes, and only Zoey's own window can command her."""

import http.client
import json
import subprocess
import unittest
from unittest.mock import MagicMock, patch

from zoey.registry import SKILLS, Cancelled, SkillError
from zoey.server import Server
from zoey.skills import coding, files, mail, screen, system

from .helpers import ZoeyTest


class AsksFirstTest(ZoeyTest):
    def setUp(self):
        super().setUp()
        self.project = self.folder / "app"
        self.project.mkdir()
        (self.project / "main.py").touch()
        self.replace(coding, "find_project", lambda name="": self.project)
        self.replace(coding, "git", MagicMock(return_value="M main.py"))
        self.replace(mail, "account", lambda: ("me@example.com", "x", {"smtp": "none", "imap": "none"}))
        self.shutdown = self.replace(system, "power", MagicMock())
        self.recycle = self.replace(files, "recycle", MagicMock())
        self.started = self.replace(subprocess, "Popen", MagicMock())
        self.ran = self.replace(subprocess, "run", MagicMock())

    ARGUMENTS = {
        "move_file": {"file": "holiday photo", "folder": "notes"},
        "rename_file": {"file": "holiday photo", "name": "beach"},
        "delete_file": {"name": "holiday photo"},
        "organise_folder": {"folder": "notes"},
        "send_email": {"to": "a@example.com", "message": "hello"},
        "shut_down": {}, "restart": {}, "sleep": {},
        "run_project": {}, "run_tests": {}, "git_commit": {"message": "Fix"}, "git_push": {},
    }
    # Tested on their own below.
    SEPARATE = {"empty_recycle_bin", "click_on"}

    def test_the_list_is_complete(self):
        asking = {s.name for s in SKILLS.values() if s.asks_first}
        self.assertEqual(asking, set(self.ARGUMENTS) | self.SEPARATE)

    def test_no_means_no(self):
        before = sorted(p.name for p in self.folder.rglob("*"))
        for name, arguments in self.ARGUMENTS.items():
            for answer in ("no", "", "hmm", "no, don't do it"):
                zoey = self.zoey(answer)
                zoey.write = MagicMock(return_value={"subject": "Hi", "body": "Hello"})
                with self.subTest(name, answer=answer), self.assertRaises(Cancelled):
                    SKILLS[name].run(zoey, **arguments)
        self.assertEqual(sorted(p.name for p in self.folder.rglob("*")), before)
        for action in (self.shutdown, self.recycle, self.started, self.ran):
            action.assert_not_called()
        changes = [c.args[1] for c in coding.git.call_args_list if c.args[1] in ("add", "commit", "push")]
        self.assertEqual(changes, [])

    def test_recycle_bin(self):
        with patch.object(files, "shell") as shell:
            shell.SHQueryRecycleBin.return_value = (10, 3)
            with self.assertRaises(Cancelled):
                files.empty_recycle_bin(self.zoey("no"))
            shell.SHEmptyRecycleBin.assert_not_called()

    def test_clicking(self):
        with patch.object(screen, "windows") as windows, \
                patch.object(screen, "read_screen", return_value=[]), \
                patch.object(screen, "find_on_screen", return_value=(5, 5)):
            for label in ("Pay now", "Place order", "Buy"):
                with self.subTest(label), self.assertRaises(SkillError):
                    screen.click_on(self.zoey("yes"), label)
            with self.assertRaises(Cancelled):
                screen.click_on(self.zoey("no"), "Delete")
            windows.click.assert_not_called()
            screen.click_on(self.zoey(), "Settings")
            windows.click.assert_called_once_with(5, 5)

    def test_yes_works(self):
        SKILLS["rename_file"].run(self.zoey("yes"), file="holiday photo", name="beach")
        self.assertTrue((self.folder / "beach.jpg").exists())

    def test_names_cannot_leave_the_folder(self):
        SKILLS["rename_file"].run(self.zoey("yes"), file="holiday photo", name="..\\..\\evil")
        self.assertEqual([p.name for p in self.folder.glob("*evil*")], ["evil.jpg"])


class FindOnScreenTest(unittest.TestCase):
    def test_picks_the_named_words(self):
        def word(text, x, y):
            return {"text": text, "x": x, "y": y, "w": 40, "h": 10}

        lines = [[word("Save", 0, 0), word("as", 50, 0)], [word("Settings", 100, 50)], [word("Save", 200, 80)]]
        self.assertEqual(screen.find_on_screen("settings", lines), (120, 55))
        self.assertEqual(screen.find_on_screen("save as", lines), (45, 5))
        self.assertIsNone(screen.find_on_screen("print", lines))


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.commands = []
        self.server = Server(0, {"command": self.commands.append})
        self.server.start()
        self.addCleanup(self.server.http.server_close)
        self.addCleanup(self.server.http.shutdown)

    def request(self, method, path, headers=None, body=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.http.server_port, timeout=5)
        self.addCleanup(connection.close)
        connection.request(method, path, body, headers or {})
        return connection.getresponse()

    def test_commands_need_the_secret(self):
        body = json.dumps({"text": "hi"})
        for headers in ({}, {"X-Zoey-Token": "guess"}, {"X-Zoey-Token": self.server.token, "Host": "evil.com"}):
            with self.subTest(headers):
                self.assertEqual(self.request("POST", "/command", headers, body).status, 403)
        self.assertEqual(self.commands, [])
        good = {"X-Zoey-Token": self.server.token}
        self.assertEqual(self.request("POST", "/command", good, body).status, 200)
        self.assertEqual(self.commands, [{"text": "hi"}])

    def test_events_need_the_secret(self):
        self.assertEqual(self.request("GET", "/events?token=guess").status, 403)

    def test_serves_only_the_window(self):
        self.assertEqual(self.request("GET", "/").status, 200)
        for path in ("/../config.py", "/..%2fconfig.py", "/../../data/facts.json", "/missing.js"):
            with self.subTest(path):
                self.assertIn(self.request("GET", path).status, (403, 404))
