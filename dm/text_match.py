"""Shared zero-backtracking Chinese text & vocabulary matching helpers for dm/."""
import re

QUOTED_RE = re.compile(r"“[^”]*”|‘[^’]*’|「[^」]*」|『[^』]*』|\"[^\"]*\"|'[^']*'")
SENTENCE_SPLIT_RE = re.compile(r"[。！？!?；;\n]+")
CLAUSE_SPLIT_RE = re.compile(r"[，,。！!？?；;：:\n]+")

HYPOTHETICAL_TERMS = ("如果", "假如", "若是", "倘若", "除非", "要是", "假设", "万一")
QUERY_TAIL_TERMS = ("吗", "呢", "？", "?")


def has_any(text, terms, *, ci=False):
    """Return True if any substring in terms appears in text."""
    if not text:
        return False
    hay = text.casefold() if ci else text
    return any((t.casefold() if ci else t) in hay for t in terms)


def starts_with_any(text, prefixes):
    if not text:
        return False
    return text.startswith(prefixes if isinstance(prefixes, tuple) else tuple(prefixes))


def strip_quotes(text, repl=""):
    return QUOTED_RE.sub(repl, text or "")


def split_sentences(text):
    return [s for s in SENTENCE_SPLIT_RE.split(text or "") if s]


def split_clauses(text):
    return [c for c in CLAUSE_SPLIT_RE.split(text or "") if c]


def is_hypothetical(text):
    return has_any(text, HYPOTHETICAL_TERMS)
