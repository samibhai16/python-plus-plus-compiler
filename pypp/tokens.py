"""Token definitions for the Python++ lexical analyzer.

Everything in this module comes from the Python++ Language Specification
v1.1 (``docs/Python++_Language_Specification.md``):

* section 3  - lexical conventions (token classes, maximal munch)
* section 4  - the 28 reserved words
* section 7  - operators and punctuators
* Appendix A - token summary

A *token* is the smallest meaningful unit of a program, such as the keyword
``PRINT``, the identifier ``total`` or the operator ``<=``.  The lexer turns
raw source text into a list of :class:`Token` objects.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Dict, FrozenSet, Union


class TokenCategory(Enum):
    """Broad group a token type belongs to (used for readable output)."""

    KEYWORD = "keyword"
    IDENTIFIER = "identifier"
    LITERAL = "literal"
    OPERATOR = "operator"
    PUNCTUATOR = "punctuator"
    END = "end"


class TokenType(Enum):
    """Every kind of token Python++ has.

    The value of each member is the token name used in Appendix A of the
    specification, so ``TokenType.LE.value == "LE"``.
    """

    # ----- Reserved words (28), spec section 4 -----
    # Program structure
    START = "START"
    STOP = "STOP"
    # Data types
    INT = "INT"
    FLOAT = "FLOAT"
    CHAR = "CHAR"
    STRING = "STRING"
    BOOL = "BOOL"
    VOID = "VOID"
    # Qualifier
    CONST = "CONST"
    # Boolean literals
    TRUE = "TRUE"
    FALSE = "FALSE"
    # Selection
    IF = "IF"
    ELSE = "ELSE"
    SWITCH = "SWITCH"
    CASE = "CASE"
    DEFAULT = "DEFAULT"
    # Iteration
    FOR = "FOR"
    WHILE = "WHILE"
    DO = "DO"
    # Jump
    BREAK = "BREAK"
    CONTINUE = "CONTINUE"
    RETURN = "RETURN"
    # Functions
    FUNC = "FUNC"
    # Input / output
    INPUT = "INPUT"
    PRINT = "PRINT"
    # Logical operators
    AND = "AND"
    OR = "OR"
    NOT = "NOT"

    # ----- Identifiers and literals -----
    ID = "ID"
    INT_LIT = "INT_LIT"
    FLOAT_LIT = "FLOAT_LIT"
    CHAR_LIT = "CHAR_LIT"
    STRING_LIT = "STRING_LIT"

    # ----- Arithmetic operators -----
    PLUS = "PLUS"            # +
    MINUS = "MINUS"          # -
    STAR = "STAR"            # *
    SLASH = "SLASH"          # /
    PERCENT = "PERCENT"      # %

    # ----- Assignment operators -----
    ASSIGN = "ASSIGN"                  # =
    PLUS_ASSIGN = "PLUS_ASSIGN"        # +=
    MINUS_ASSIGN = "MINUS_ASSIGN"      # -=
    STAR_ASSIGN = "STAR_ASSIGN"        # *=
    SLASH_ASSIGN = "SLASH_ASSIGN"      # /=
    PERCENT_ASSIGN = "PERCENT_ASSIGN"  # %=

    # ----- Relational operators -----
    EQ = "EQ"    # ==
    NE = "NE"    # !=
    LT = "LT"    # <
    LE = "LE"    # <=
    GT = "GT"    # >
    GE = "GE"    # >=

    # ----- Punctuators -----
    SEMI = "SEMI"            # ;
    COMMA = "COMMA"          # ,
    COLON = "COLON"          # :
    LPAREN = "LPAREN"        # (
    RPAREN = "RPAREN"        # )
    LBRACE = "LBRACE"        # {
    RBRACE = "RBRACE"        # }
    LBRACKET = "LBRACKET"    # [
    RBRACKET = "RBRACKET"    # ]

    # ----- End of input ($ in the grammar) -----
    EOF = "EOF"

    @property
    def category(self) -> TokenCategory:
        """Return the broad category of this token type."""
        return _CATEGORY_OF[self]


# ---------------------------------------------------------------------------
# Lookup tables
# ---------------------------------------------------------------------------

#: The 28 reserved words.  Keys are the exact (uppercase) spelling.
#: Keywords are case-sensitive: ``PRINT`` is a keyword, ``print`` is not.
KEYWORDS: Dict[str, TokenType] = {
    tt.value: tt
    for tt in (
        TokenType.START, TokenType.STOP,
        TokenType.INT, TokenType.FLOAT, TokenType.CHAR, TokenType.STRING,
        TokenType.BOOL, TokenType.VOID,
        TokenType.CONST,
        TokenType.TRUE, TokenType.FALSE,
        TokenType.IF, TokenType.ELSE, TokenType.SWITCH, TokenType.CASE,
        TokenType.DEFAULT,
        TokenType.FOR, TokenType.WHILE, TokenType.DO,
        TokenType.BREAK, TokenType.CONTINUE, TokenType.RETURN,
        TokenType.FUNC,
        TokenType.INPUT, TokenType.PRINT,
        TokenType.AND, TokenType.OR, TokenType.NOT,
    )
}

#: Two-character operators.  The lexer tries these BEFORE the
#: one-character ones, so ``<=`` is never split into ``<`` and ``=``
#: (maximal munch, spec section 3.4).
TWO_CHAR_OPERATORS: Dict[str, TokenType] = {
    "+=": TokenType.PLUS_ASSIGN,
    "-=": TokenType.MINUS_ASSIGN,
    "*=": TokenType.STAR_ASSIGN,
    "/=": TokenType.SLASH_ASSIGN,
    "%=": TokenType.PERCENT_ASSIGN,
    "==": TokenType.EQ,
    "!=": TokenType.NE,
    "<=": TokenType.LE,
    ">=": TokenType.GE,
}

#: One-character operators and punctuators.
ONE_CHAR_TOKENS: Dict[str, TokenType] = {
    "+": TokenType.PLUS,
    "-": TokenType.MINUS,
    "*": TokenType.STAR,
    "/": TokenType.SLASH,
    "%": TokenType.PERCENT,
    "=": TokenType.ASSIGN,
    "<": TokenType.LT,
    ">": TokenType.GT,
    ";": TokenType.SEMI,
    ",": TokenType.COMMA,
    ":": TokenType.COLON,
    "(": TokenType.LPAREN,
    ")": TokenType.RPAREN,
    "{": TokenType.LBRACE,
    "}": TokenType.RBRACE,
    "[": TokenType.LBRACKET,
    "]": TokenType.RBRACKET,
}

_LITERAL_TYPES: FrozenSet[TokenType] = frozenset({
    TokenType.INT_LIT, TokenType.FLOAT_LIT,
    TokenType.CHAR_LIT, TokenType.STRING_LIT,
})

_PUNCTUATOR_TYPES: FrozenSet[TokenType] = frozenset({
    TokenType.SEMI, TokenType.COMMA, TokenType.COLON,
    TokenType.LPAREN, TokenType.RPAREN,
    TokenType.LBRACE, TokenType.RBRACE,
    TokenType.LBRACKET, TokenType.RBRACKET,
})


def _build_category_table() -> Dict[TokenType, TokenCategory]:
    table: Dict[TokenType, TokenCategory] = {}
    for tt in TokenType:
        if tt.value in KEYWORDS:
            table[tt] = TokenCategory.KEYWORD
        elif tt is TokenType.ID:
            table[tt] = TokenCategory.IDENTIFIER
        elif tt in _LITERAL_TYPES:
            table[tt] = TokenCategory.LITERAL
        elif tt in _PUNCTUATOR_TYPES:
            table[tt] = TokenCategory.PUNCTUATOR
        elif tt is TokenType.EOF:
            table[tt] = TokenCategory.END
        else:
            table[tt] = TokenCategory.OPERATOR
    return table


_CATEGORY_OF: Dict[TokenType, TokenCategory] = _build_category_table()


# ---------------------------------------------------------------------------
# Token
# ---------------------------------------------------------------------------

#: Python value carried by literal tokens (``None`` for all other tokens).
LiteralValue = Union[int, float, str, bool, None]


@dataclass(frozen=True)
class Token:
    """One token produced by the lexer.

    Attributes:
        type:   what kind of token it is (a :class:`TokenType`).
        lexeme: the exact characters from the source code, e.g. ``'\\n'``
                for a CHAR literal written with an escape.
        line:   1-based line where the token starts.
        column: 1-based column where the token starts.
        value:  the decoded value for literals, so later phases do not
                have to re-read the lexeme: ``int`` for INT_LIT, ``float``
                for FLOAT_LIT, a 1-character ``str`` for CHAR_LIT, ``str``
                for STRING_LIT (escapes already converted), ``bool`` for
                TRUE/FALSE.  ``None`` for every other token.
    """

    type: TokenType
    lexeme: str
    line: int
    column: int
    value: LiteralValue = None

    def __str__(self) -> str:
        return (f"{self.type.value}({self.lexeme!r}) "
                f"at line {self.line}, col {self.column}")
