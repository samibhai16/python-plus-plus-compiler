"""Python++ lexer written with PLY's ``lex`` module (demonstration only).

The main compiler uses the hand-written lexer in ``pypp/lexer.py``; this
file shows how the same tokens are described for a lexer *generator*.
PLY builds a master regular expression from the ``t_`` rules:

* rules written as **functions** are tried in the order they are defined
  (so ``FLOAT_LIT`` comes before ``INT_LIT``, and comments come first);
* rules written as **strings** are sorted by decreasing regex length, so
  ``<=`` is tried before ``<`` (maximal munch).

Token names are identical to ``pypp.tokens.TokenType`` names, and literal
values are decoded the same way, so both lexers produce the same tokens
for valid programs.  Error handling here is simpler than in the
hand-written lexer (it reports and skips bad characters).
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import List, Tuple

import ply.lex as lex

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from pypp.lexer import ESCAPES  # noqa: E402
from pypp.tokens import KEYWORDS  # noqa: E402

reserved = {word: word for word in KEYWORDS}          # the 28 keywords

tokens = [
    "ID", "INT_LIT", "FLOAT_LIT", "CHAR_LIT", "STRING_LIT",
    "PLUS", "MINUS", "STAR", "SLASH", "PERCENT",
    "ASSIGN", "PLUS_ASSIGN", "MINUS_ASSIGN", "STAR_ASSIGN", "SLASH_ASSIGN",
    "PERCENT_ASSIGN",
    "EQ", "NE", "LT", "LE", "GT", "GE",
    "SEMI", "COMMA", "COLON", "LPAREN", "RPAREN", "LBRACE", "RBRACE",
    "LBRACKET", "RBRACKET",
] + list(reserved.values())

# ----- operators and punctuators (string rules) -----
t_PLUS_ASSIGN = r"\+="
t_MINUS_ASSIGN = r"-="
t_STAR_ASSIGN = r"\*="
t_SLASH_ASSIGN = r"/="
t_PERCENT_ASSIGN = r"%="
t_EQ = r"=="
t_NE = r"!="
t_LE = r"<="
t_GE = r">="
t_PLUS = r"\+"
t_MINUS = r"-"
t_STAR = r"\*"
t_SLASH = r"/"
t_PERCENT = r"%"
t_ASSIGN = r"="
t_LT = r"<"
t_GT = r">"
t_SEMI = r";"
t_COMMA = r","
t_COLON = r":"
t_LPAREN = r"\("
t_RPAREN = r"\)"
t_LBRACE = r"\{"
t_RBRACE = r"\}"
t_LBRACKET = r"\["
t_RBRACKET = r"\]"

t_ignore = " \t\r"

_ESCAPE = r"\\[ntr0\\'\"]"


def _decode(body: str) -> str:
    out, i = [], 0
    while i < len(body):
        if body[i] == "\\":
            out.append(ESCAPES[body[i + 1]])
            i += 2
        else:
            out.append(body[i])
            i += 1
    return "".join(out)


# ----- function rules (tried in this order) -----

def t_BLOCK_COMMENT(t):
    r"/\*(.|\n)*?\*/"
    t.lexer.lineno += t.value.count("\n")


def t_LINE_COMMENT(t):
    r"//[^\n]*"


def t_FLOAT_LIT(t):
    r"[0-9]+\.[0-9]+"
    t.value = float(t.value)
    return t


def t_INT_LIT(t):
    r"[0-9]+"
    t.value = int(t.value)
    return t


def t_CHAR_LIT(t):
    r"'([^'\\\n]|\\[ntr0\\'\"])'"
    t.value = _decode(t.value[1:-1])
    return t


def t_STRING_LIT(t):
    r'"([^"\\\n]|\\[ntr0\\\'"])*"'
    t.value = _decode(t.value[1:-1])
    return t


def t_ID(t):
    r"[A-Za-z_][A-Za-z0-9_]*"
    t.type = reserved.get(t.value, "ID")
    if t.type == "TRUE":
        t.value = True
    elif t.type == "FALSE":
        t.value = False
    return t


def t_newline(t):
    r"\n+"
    t.lexer.lineno += len(t.value)


def t_error(t):
    t.lexer.errors.append(
        f"[Lexical Error] line {t.lexer.lineno}: invalid character "
        f"{t.value[0]!r}")
    t.lexer.skip(1)


def build_lexer():
    """Create a fresh PLY lexer object (with an ``errors`` list)."""
    lexer = lex.lex(module=sys.modules[__name__])
    lexer.errors = []
    return lexer


def column_of(source: str, lexpos: int) -> int:
    """1-based column of a character position."""
    line_start = source.rfind("\n", 0, lexpos) + 1
    return lexpos - line_start + 1


def tokenize(source: str) -> Tuple[List, List[str]]:
    """Return (list of PLY LexToken objects, error messages)."""
    lexer = build_lexer()
    lexer.input(source)
    result = []
    while True:
        tok = lexer.token()
        if tok is None:
            break
        result.append(tok)
    return result, lexer.errors
