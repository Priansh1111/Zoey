from unittest.mock import patch

from zoey import finder
from zoey.assistant import pick_number
from zoey.finder import find_files, learn_correction, open_path
from zoey.registry import Cancelled

from .helpers import ZoeyTest


class FindFilesTest(ZoeyTest):
    def find(self, query):
        matches, sure = find_files(query)
        return sorted({p.stem for p in matches}), sure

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
            open_path(self.folder / "budget_tool.exe")

    def test_learned_correction_is_ignored_once_the_file_is_gone(self):
        target = self.folder / "holiday photo.jpg"
        learn_correction("zzz", target)
        self.assertEqual(find_files("open my zzz"), ([target], True))
        target.unlink()
        self.assertEqual(find_files("zzz"), ([], False))

    def test_names_never_overwrite(self):
        self.assertEqual(finder.free_path(self.folder / "Invoice March.pdf").name, "Invoice March (2).pdf")


class PickFileTest(ZoeyTest):
    def test_asks_then_remembers_a_yes(self):
        zoey = self.zoey("Yes, that's right.")
        self.assertEqual(zoey.pick_file("rezoom").name, "My-Résumé.pdf")
        self.assertIn("Did you mean", zoey.ui.said[0])
        again = self.zoey()
        self.assertEqual(again.pick_file("rezoom").name, "My-Résumé.pdf")
        self.assertEqual(again.ui.said, [])

    def test_no_learns_nothing(self):
        for answer in ("No.", "That's not right", "", "banana", "please don't"):
            with self.subTest(answer), self.assertRaises(Cancelled):
                self.zoey(answer).pick_file("rezoom")
            self.assertEqual(finder.corrections.load(), {})

    def test_second_hearing_is_confirmed_before_opening(self):
        zoey = self.zoey("no", second_hearing="open my vaccine certificate")
        with self.assertRaises(Cancelled):
            zoey.pick_file("back seen certified gate")
        self.assertIn("Vaccine Certificate.pdf", zoey.ui.said[0])

    def test_number_answers(self):
        for text, expected in {
            "two": 1, "Too.": 1, "the second one": 1, "number three": 2, "Tree": 2,
            "I want to open three": 2, "none of them": None, "": None,
        }.items():
            with self.subTest(text):
                self.assertEqual(pick_number(text, 3), expected)

    def test_opens_by_voice(self):
        zoey = self.zoey()
        with patch.object(finder, "open_path") as opened, \
                patch("zoey.skills.opening.find_app", return_value=None):
            zoey.handle("Hey Zoey, open my budget spreadsheet please.")
        self.assertEqual(opened.call_args[0][0].name, "Budget_2026.xlsx")
        self.assertEqual(zoey.ui.said, ["Opening Budget_2026.xlsx."])
