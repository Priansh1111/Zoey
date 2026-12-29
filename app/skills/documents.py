"""Make documents, and study from the ones you have."""

import csv
import os
import re
from pathlib import Path

from .. import finder
from ..matching import words
from ..registry import SkillError, skill
from .files import clean_name

DOCUMENT = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "sections": {"type": "array", "minItems": 2, "maxItems": 8, "items": {
            "type": "object",
            "properties": {
                "heading": {"type": "string"},
                "points": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 5},
            },
            "required": ["heading", "points"],
        }},
    },
    "required": ["title", "sections"],
}
TABLE = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "columns": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 10},
        "rows": {"type": "array", "maxItems": 40, "items": {"type": "array", "items": {"type": "string"}}},
    },
    "required": ["title", "columns", "rows"],
}
QUESTIONS = {
    "type": "object",
    "properties": {"cards": {"type": "array", "minItems": 3, "maxItems": 12, "items": {
        "type": "object",
        "properties": {"question": {"type": "string"}, "answer": {"type": "string"}},
        "required": ["question", "answer"],
    }}},
    "required": ["cards"],
}
VERDICT = {
    "type": "object",
    "properties": {"comparison": {"type": "string"}, "correct": {"type": "boolean"}},
    "required": ["comparison", "correct"],
}


GAVE_UP = re.compile(r"\b(?:no idea|don'?t know|not sure|pass|skip|no clue)\b", re.I)


def read_text(path):
    """Return the text of a document."""
    kind = path.suffix.lower()
    if kind in {".txt", ".md", ".csv", ".py", ".js", ".html", ".json"}:
        return path.read_text(encoding="utf-8", errors="replace")
    try:
        if kind == ".pdf":
            from pypdf import PdfReader

            return "\n".join(page.extract_text() or "" for page in PdfReader(path).pages)
        if kind == ".docx":
            from docx import Document

            return "\n".join(p.text for p in Document(path).paragraphs)
        if kind == ".pptx":
            from pptx import Presentation

            return "\n".join(
                shape.text_frame.text for slide in Presentation(path).slides
                for shape in slide.shapes if shape.has_text_frame
            )
        if kind == ".xlsx":
            from openpyxl import load_workbook

            return "\n".join(
                ", ".join(str(c) for c in row if c is not None)
                for sheet in load_workbook(path, read_only=True, data_only=True)
                for row in sheet.iter_rows(values_only=True)
            )
    except Exception as error:  # Each library has its own errors for damaged files.
        print(f"[documents] {path.name}: {error}")
        raise SkillError(f"I couldn't read {path.name}.") from error
    raise SkillError(f"I can't read {kind} files.")


def best_parts(text, question, limit=12000):
    """Return the passages that share the most words with the question."""
    if len(text) <= limit:
        return text
    pieces = [text[i:i + 1500] for i in range(0, len(text), 1300)]
    wanted = {w for w in words(question) if len(w) > 3}
    ranked = sorted(range(len(pieces)), key=lambda i: -len(wanted & set(words(pieces[i]))))
    return "\n...\n".join(pieces[i] for i in sorted(ranked[:limit // 1500]))


def material(zoey, file):
    path = zoey.pick_file(file)
    text = read_text(path).strip()
    if not text:
        raise SkillError(f"{path.name} has no text I can read. It may be a scan.")
    return path, text


def save_as(title, extension):
    folder = Path.home() / "Documents" / "Zoey"
    folder.mkdir(parents=True, exist_ok=True)
    return finder.free_path(folder / f"{clean_name(title)[:80]}{extension}")


def show(path):
    try:
        os.startfile(path)
    except OSError:  # Nothing is installed that can open it.
        os.startfile(path.parent)


@skill("Documents and study", r"(?:make|create|write)(?: me)? (?:an? )?(?:word )?(?:document|report|essay) (?:about|on|for|titled|called) (?P<topic>.+)")
def make_document(zoey, topic):
    """Write a Word document about a topic."""
    from docx import Document

    plan = zoey.write(
        f"Write a clear document about {topic}. Each point is a full paragraph of two to four sentences.",
        schema=DOCUMENT,
    )
    document = Document()
    document.add_heading(plan["title"], 0)
    for section in plan["sections"]:
        document.add_heading(section["heading"], 1)
        for point in section["points"]:
            document.add_paragraph(point)
    path = save_as(plan["title"], ".docx")
    document.save(path)
    show(path)
    return f"I've written {path.stem}. It's in Documents, Zoey. Check the facts before you use it."


@skill("Documents and study", r"(?:make|create)(?: me)? (?:an? )?(?:powerpoint|presentation|slides|slide deck|powerpoint presentation)(?: slides)? (?:about|on|for|titled|called) (?P<topic>.+)")
def make_presentation(zoey, topic):
    """Make a PowerPoint presentation about a topic."""
    from pptx import Presentation

    plan = zoey.write(
        f"Plan a presentation about {topic}. Each section is one slide, with short points.",
        schema=DOCUMENT,
    )
    deck = Presentation()
    first = deck.slides.add_slide(deck.slide_layouts[0])
    first.shapes.title.text = plan["title"]
    for section in plan["sections"]:
        slide = deck.slides.add_slide(deck.slide_layouts[1])
        slide.shapes.title.text = section["heading"]
        slide.placeholders[1].text = "\n".join(section["points"])
    path = save_as(plan["title"], ".pptx")
    deck.save(path)
    show(path)
    return f"I've made {path.stem}, with {len(plan['sections']) + 1} slides. It's in Documents, Zoey."


@skill("Documents and study", r"(?:make|create)(?: me)? (?:an? )?(?:excel )?(?:spreadsheet|table|excel sheet|excel file) (?:about|on|for|of|to|with|called) (?P<topic>.+)")
def make_spreadsheet(zoey, topic):
    """Make an Excel spreadsheet, such as a budget or timetable template."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    plan = zoey.write(f"Plan a useful spreadsheet for {topic}. Give column names and starter rows.", schema=TABLE)
    book = Workbook()
    sheet = book.active
    sheet.append(plan["columns"])
    for cell in sheet[1]:
        cell.font = Font(bold=True)
        sheet.column_dimensions[cell.column_letter].width = max(14, len(str(cell.value)) + 4)
    for row in plan["rows"]:
        # Numbers stay numbers, and text can't turn into a formula.
        sheet.append([
            float(v) if re.fullmatch(r"-?\d+(?:\.\d+)?", v) else v.lstrip("=")
            for v in row[:len(plan["columns"])]
        ])
    path = save_as(plan["title"], ".xlsx")
    book.save(path)
    show(path)
    return f"I've made {path.stem}. It's in Documents, Zoey."


@skill("Documents and study", r"summari[sz]e (?!this|that|it$|my (?:new |unread |latest )?e?mails?)(?:the |my )?(?:file |document )?(?P<file>.+)")
def summarise_file(zoey, file):
    """Summarise a document, such as a PDF or notes."""
    path, text = material(zoey, file)
    return zoey.write("Summarise this in four short spoken sentences.", best_parts(text, "introduction summary conclusion"))


@skill(
    "Documents and study",
    r"(?:what (?:does|do)|according to) (?:the |my )?(?P<file>.+?)(?:,| say about| says about) (?P<question>.+)",
    r"ask (?:the |my )?(?P<file>.+?) (?P<question>(?:what|who|when|where|why|how|which|about) .+)",
)
def ask_document(zoey, file, question):
    """Answer a question using one of the user's documents."""
    path, text = material(zoey, file)
    return zoey.write(
        f"Using only this document, answer in one to three spoken sentences: {question}. "
        "If it isn't in the document, say so.", best_parts(text, question),
    )


@skill("Documents and study", r"(?:quiz|test) me (?:on|about|from) (?:the |my )?(?P<file>.+)")
def quiz(zoey, file):
    """Quiz the user out loud from a document."""
    path, text = material(zoey, file)
    cards = zoey.write("Write 5 short quiz questions with short answers, using only this document.",
                       best_parts(text, ""), QUESTIONS)["cards"][:5]
    score, feedback = 0, "Say stop to end. "
    for number, card in enumerate(cards, 1):
        reply = zoey.ask(f"{feedback}Question {number}. {card['question']}")
        correct = not GAVE_UP.search(reply) and zoey.write(
            f"Question: {card['question']}\nRight answer: {card['answer']}\nThe material is a student's "
            "spoken answer. Compare its meaning with the right answer in one sentence, then say "
            "if it is correct. Different wording is fine. A wrong or empty answer is not.",
            reply, VERDICT,
        )["correct"]
        score += correct
        feedback = "Correct. " if correct else f"Not quite. The answer is: {card['answer'].rstrip('.')}. "
    return f"{feedback}You got {score} out of {len(cards)}."


@skill("Documents and study", r"(?:make|create)(?: me)? flash ?cards (?:from|on|about|for) (?:the |my )?(?P<file>.+)")
def make_flashcards(zoey, file):
    """Make flashcards from a document, as a CSV that Anki and Quizlet can import."""
    path, text = material(zoey, file)
    cards = zoey.write("Write 12 flashcards covering the key facts in this document.",
                       best_parts(text, ""), QUESTIONS)["cards"]
    target = save_as(f"{path.stem} flashcards", ".csv")
    with target.open("w", newline="", encoding="utf-8-sig") as handle:
        csv.writer(handle).writerows([["Question", "Answer"], *((c["question"], c["answer"]) for c in cards)])
    return f"I've made {len(cards)} flashcards. They're in Documents, Zoey."


@skill("Documents and study", r"transcribe (?:the |my )?(?:recording |lecture |file )?(?P<file>.+)")
def transcribe(zoey, file):
    """Turn a recording or video into a text file."""
    from ..speech import transcribe_file

    path = zoey.pick_file(file)
    zoey.say("I'm on it. Long recordings take a while.")
    text = transcribe_file(path)
    if not text:
        raise SkillError("I couldn't hear any speech in it.")
    target = save_as(f"{path.stem} transcript", ".txt")
    target.write_text(text, encoding="utf-8")
    show(target)
    return "The transcript is in Documents, Zoey."
