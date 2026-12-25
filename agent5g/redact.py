"""Hides secrets in text before it is saved or sent to the AI."""

import re

HIDDEN = "[hidden]"
RULES = [
    # -----BEGIN PRIVATE KEY----- ... -----END PRIVATE KEY-----
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S), HIDDEN),
    # postgres://user:password@host
    (re.compile(r"(\w+://[^\s:/@]*):[^\s/]+@"), rf"\1:{HIDDEN}@"),
    # Authorization: Bearer abc / Basic abc
    (re.compile(r"\b(Bearer|Basic)\s+[\w.~+/=-]{8,}", re.I), rf"\1 {HIDDEN}"),
    # PASSWORD=abc, "api_key": "abc", secret: abc
    (re.compile(r"""(?i)([\w-]*(?:password|passwd|pwd|secret|token|api[_-]?key|private[_-]?key)[\w-]*["']?\s*[=:]\s*)("[^"]*"|'[^']*'|[^\s,;&]+)"""), rf"\1{HIDDEN}"),
    # Sign-in tokens and well-known key shapes
    (re.compile(r"\beyJ[\w-]+\.[\w-]+\.[\w-]*"), HIDDEN),
    (re.compile(r"\b(?:AIza[\w-]{20,}|sk-[\w-]{16,}|gh[pousr]_\w{20,}|AKIA[A-Z0-9]{12,})"), HIDDEN),
    (re.compile(r"\b[a-fA-F0-9]{40,}\b"), HIDDEN),
    (re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"), "[email]"),
]


def redact(text: str) -> str:
    for pattern, replacement in RULES:
        text = pattern.sub(replacement, text)
    return text
