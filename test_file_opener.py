"""Run with: python -m unittest"""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import file_opener
import jarvis
from file_opener import find_files, learn_correction, open_file


class FakeUI:
    def __init__(self, *answers, second_hearing=""):
        self.answers = list(answers)
        self.second_hearing = second_hearing
        self.said = []

    def listen(self):
        return self.answers.pop(0)

    def listen_again(self):
        return self.second_hearing

    def say(self, text):
        self.said.append(text)


class FileOpenerTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name, "files")
        for name in (
            "Budget_2026.xlsx",
            "My-Résumé.pdf",
            "holiday photo.jpg",
            "budget_tool.exe",
            "Chemistry Assignment.docx",
            "Invoice March.pdf",
            "Vaccine Certificate.pdf",
            "notes/Physics Notes.docx",
            "notes/Physics Notes.pdf",
            "node_modules/readme.md",
        ):
            path = self.folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        for name, value in {
            "SEARCH_FOLDERS": [self.folder],
            "CORRECTIONS_FILE": Path(temp.name, "corrections.json"),
        }.items():
            patcher = patch.object(file_opener, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def find(self, query):
        matches, sure = find_files(query)
        return sorted({p.stem for p in matches}), sure


class FindFilesTest(FileOpenerTest):
    def test_clear_requests_open_without_asking(self):
        for query, expected in {
            "my budget file": "Budget_2026",
            "budgets": "Budget_2026",
            "resume": "My-Résumé",
            "holiday photo": "holiday photo",
            "physics notes": "Physics Notes",
        }.items():
            with self.subTest(query):
                self.assertEqual(self.find(query), ([expected], True))

    def test_misheard_words_find_the_right_file(self):
        for query, expected in {
            "bud jet": "Budget_2026",
            "budged": "Budget_2026",
            "fizzy knots": "Physics Notes",
            "physic nodes": "Physics Notes",
            "camis tree assignment": "Chemistry Assignment",
            "kemistry assinment": "Chemistry Assignment",
            "in voice march": "Invoice March",
            "inwoice march": "Invoice March",
            "waxing certificate": "Vaccine Certificate",
            "holly day photo": "holiday photo",
            "rezoom": "My-Résumé",
        }.items():
            with self.subTest(query):
                self.assertEqual(self.find(query)[0], [expected])

    def test_unrelated_requests_find_nothing(self):
        for query in (
            "wedding invitation", "bank statement", "biology homework", "shopping list",
            "passport scan", "history essay", "electricity bill", "readme",
        ):
            with self.subTest(query):
                self.assertEqual(self.find(query), ([], False))

    def test_same_name_returns_both_unless_type_given(self):
        self.assertEqual(len(find_files("physics notes")[0]), 2)
        self.assertEqual([p.suffix for p in find_files("physics notes pdf")[0]], [".pdf"])

    def test_refuses_programs(self):
        with self.assertRaises(ValueError):
            open_file(self.folder / "budget_tool.exe")

    def test_learned_correction_is_ignored_once_the_file_is_gone(self):
        target = self.folder / "holiday photo.jpg"
        learn_correction("zzz", target)
        self.assertEqual(find_files("open my zzz"), ([target], True))
        target.unlink()
        self.assertEqual(find_files("zzz"), ([], False))


class ConversationTest(FileOpenerTest):
    def setUp(self):
        super().setUp()
        patcher = patch.object(jarvis, "open_file")
        self.open_file = patcher.start()
        self.addCleanup(patcher.stop)

    def test_asks_then_remembers_a_yes(self):
        ui = FakeUI("Yes, that's right.")
        self.assertEqual(jarvis.handle_open_file("rezoom", ui), "Opening My-Résumé.pdf.")
        self.assertIn("Did you mean", ui.said[0])
        again = FakeUI()
        self.assertEqual(jarvis.handle_open_file("rezoom", again), "Opening My-Résumé.pdf.")
        self.assertEqual(again.said, [])

    def test_no_opens_and_learns_nothing(self):
        for answer in ("No.", "That's not right", "", "banana"):
            with self.subTest(answer):
                jarvis.handle_open_file("rezoom", FakeUI(answer))
                self.open_file.assert_not_called()
                self.assertFalse(file_opener.CORRECTIONS_FILE.exists())

    def test_second_hearing_is_confirmed_before_opening(self):
        ui = FakeUI("no", second_hearing="open my vaccine certificate")
        jarvis.handle_open_file("back seen certified gate", ui)
        self.assertIn("Vaccine Certificate.pdf", ui.said[0])
        self.open_file.assert_not_called()

    def test_open_commands(self):
        for text, expected in {
            "Open my fizzy knots.": "my fizzy knots",
            "Hey Jarvis, can you open the budget?": "the budget",
            "Hopen my rezoom please.": "my rezoom please",
            "Oh pen my budget.": "my budget",
            "Delete my budget file.": None,
            "What does open source mean?": None,
        }.items():
            with self.subTest(text):
                self.assertEqual(jarvis.open_request(text), expected)

    def test_words_added_by_the_model_are_dropped(self):
        self.assertEqual(jarvis.spoken_query("Show my budget", "budget spreadsheet"), "budget")

    def test_number_answers(self):
        for text, expected in {
            "two": 1, "Too.": 1, "the second one": 1, "number three": 2, "Tree": 2,
            "I want to open three": 2, "none of them": None, "": None,
        }.items():
            with self.subTest(text):
                self.assertEqual(jarvis.pick_number(text, 3), expected)


if __name__ == "__main__":
    unittest.main()
