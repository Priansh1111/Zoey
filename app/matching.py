"""Match what was heard against real names, allowing for accents and mishearing."""

import re
import unicodedata
from difflib import SequenceMatcher
from functools import lru_cache

SURE_SCORE = 0.8  # Spelled closely enough to act without asking.
MAYBE_SCORE = 0.75  # Sounds close enough to ask "did you mean...?"
TIE_MARGIN = 0.05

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


def compare(wanted, name_words):
    """Score heard words against a name. Returns (by sound, by spelling)."""
    if not wanted or not name_words:
        return 0.0, 0.0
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
    return 0.8 * by_sound + 0.2 * whole_sound, 0.8 * by_spelling + 0.2 * whole_spelled


def pick(scored):
    """Choose from [(by sound, by spelling, item)].

    Returns (closest items, sure). More than one item means it's too close to
    call. If sure is False, the match relies on sound, so check before acting.
    """
    spelled = [(s, item) for _, s, item in scored if s >= SURE_SCORE]
    candidates = spelled or [(s, item) for s, _, item in scored if s >= MAYBE_SCORE]
    if not candidates:
        return [], False
    top = max(s for s, _ in candidates)
    close = [item for s, item in candidates if s >= top - TIE_MARGIN]
    return close, bool(spelled)


def best_name(query, names):
    """Return the one name that fits the query, or None."""
    wanted = words(query)
    for name in names:
        if words(name) == wanted:
            return name
    matches, _ = pick([(*compare(wanted, words(name)), name) for name in names])
    return max(matches, key=lambda n: sum(compare(wanted, words(n)))) if matches else None


UNITS = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen "
    "fourteen fifteen sixteen seventeen eighteen nineteen"
).split()
TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def number(text):
    """'35', 'thirty five', 'a hundred' or 'half' -> a whole number, or None."""
    text = str(text).lower().replace("-", " ").replace("%", " ")
    digits = re.search(r"\d+", text)
    if digits:
        return int(digits.group())
    total, found = 0, False
    for word in text.split():
        if word in UNITS:
            total, found = total + UNITS.index(word), True
        elif word in TENS:
            total, found = total + TENS.index(word) * 10, True
        elif word == "hundred":
            total, found = max(total, 1) * 100, True
        elif word == "half":
            total, found = 50, True
        elif word in ("full", "maximum", "max"):
            total, found = 100, True
    return total if found else None
