"""Hand-written lexical analyzer (scanner) for Python++.

The lexer reads the source code one character at a time and groups the
characters into tokens, following the rules in section 3 of the
Python++ Language Specification v1.1.

How it works, in short:

1. Look at the current character.
2. That one character decides which *scanning routine* to run, for example
   a letter starts an identifier/keyword, a digit starts a number, ``"``
   starts a string.  Each routine is a small state machine (a DFA written
   as ordinary Python code) that keeps reading while the characters still
   fit the token's pattern.
3. When the routine stops, the characters it read form one token.
4. Whitespace and comments are read the same way but produce no token.
5. Repeat until the end of the input, then add an ``EOF`` token.

No regular-expression library and no lexer generator is used, so every
state transition is visible in this file.

Errors never stop the scan: each bad character or malformed literal is
recorded as a :class:`LexicalError`, skipped, and scanning continues
(spec section 20.4).  After ``max_errors`` errors the lexer stops with a
"too many errors" message.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Union

from .tokens import (
    KEYWORDS,
    ONE_CHAR_TOKENS,
    TWO_CHAR_OPERATORS,
    LiteralValue,
    Token,
    TokenType,
)

#: Longest identifier allowed (spec section 3.5, rule 5).
MAX_IDENTIFIER_LENGTH = 31

#: Largest INT literal allowed: signed 32-bit maximum (section 3.5, rule 3).
MAX_INT_LITERAL = 2_147_483_647

#: The compiler stops after this many errors (section 20.4).
DEFAULT_MAX_ERRORS = 25

#: Whitespace characters (section 3.2).
WHITESPACE = frozenset(" \t\r\n")

#: Valid escape sequences and the character each one stands for (6.2).
ESCAPES = {
    "n": "\n",
    "t": "\t",
    "r": "\r",
    "0": "\0",
    "\\": "\\",
    "'": "'",
    '"': '"',
}

_VALID_ESCAPES_TEXT = r"\n \t \r \0 \\ \' \""


class _InvalidEscape:
    """Marker returned when an escape sequence is not valid."""


_INVALID_ESCAPE = _InvalidEscape()


# ---------------------------------------------------------------------------
# Diagnostics
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class LexicalError:
    """A lexical error, printed in the format of spec section 20.2."""

    message: str
    line: int
    column: int

    def __str__(self) -> str:
        return (f"[Lexical Error] line {self.line}, col {self.column}: "
                f"{self.message}")


@dataclass(frozen=True)
class LexicalWarning:
    """A non-fatal warning (for example ``print`` resembling ``PRINT``)."""

    message: str
    line: int
    column: int

    def __str__(self) -> str:
        return (f"[Warning] line {self.line}, col {self.column}: "
                f"{self.message}")


class _TooManyErrors(Exception):
    """Raised internally to stop scanning once the error limit is hit."""


# ---------------------------------------------------------------------------
# Character classes (ASCII only, spec sections 3.1 and 3.5)
# ---------------------------------------------------------------------------

def is_letter(ch: str) -> bool:
    """``letter -> [A-Za-z]``"""
    return ("A" <= ch <= "Z") or ("a" <= ch <= "z")


def is_digit(ch: str) -> bool:
    """``digit -> [0-9]``"""
    return "0" <= ch <= "9"


def is_identifier_start(ch: str) -> bool:
    """First character of an identifier: letter or underscore."""
    return is_letter(ch) or ch == "_"


def is_identifier_part(ch: str) -> bool:
    """Later characters of an identifier: letter, digit or underscore."""
    return is_letter(ch) or is_digit(ch) or ch == "_"


def describe_char(ch: str) -> str:
    """Show a character in error messages in a readable, safe way."""
    if not ch.isascii():
        return f"'{ch}' (U+{ord(ch):04X})"
    if ch.isprintable():
        return f"'{ch}'"
    return repr(ch)


# ---------------------------------------------------------------------------
# The lexer
# ---------------------------------------------------------------------------

class Lexer:
    """Turns Python++ source code into a list of tokens.

    Usage::

        lexer = Lexer(source_code)
        tokens = lexer.tokenize()
        for error in lexer.errors:
            print(error)

    Line and column numbers start at 1.  Every character, including a tab,
    counts as one column.
    """

    def __init__(self, source: str,
                 max_errors: int = DEFAULT_MAX_ERRORS) -> None:
        self.source = source
        self.max_errors = max_errors
        self.tokens: List[Token] = []
        self.errors: List[LexicalError] = []
        self.warnings: List[LexicalWarning] = []
        self._pos = 0       # index of the current character
        self._line = 1      # line of the current character
        self._column = 1    # column of the current character
        # Where the token being scanned started:
        self._start_pos = 0
        self._start_line = 1
        self._start_column = 1
        self._done = False

    # ----- public API ---------------------------------------------------

    @property
    def has_errors(self) -> bool:
        """``True`` if at least one lexical error was found."""
        return bool(self.errors)

    def tokenize(self) -> List[Token]:
        """Scan the whole source and return the list of tokens.

        The list always ends with an ``EOF`` token.  Errors and warnings
        are available afterwards in :attr:`errors` and :attr:`warnings`.
        Calling this method again returns the same list.
        """
        if self._done:
            return self.tokens
        try:
            while not self._at_end():
                self._scan_token()
        except _TooManyErrors:
            pass
        self.tokens.append(Token(TokenType.EOF, "", self._line, self._column))
        self._done = True
        return self.tokens

    # ----- low-level character handling ---------------------------------

    def _at_end(self) -> bool:
        return self._pos >= len(self.source)

    def _peek(self, offset: int = 0) -> str:
        """Look ahead without consuming.  Returns '' past the end."""
        index = self._pos + offset
        if index < len(self.source):
            return self.source[index]
        return ""

    def _advance(self) -> str:
        """Consume the current character and update line/column."""
        ch = self.source[self._pos]
        self._pos += 1
        if ch == "\n":
            self._line += 1
            self._column = 1
        else:
            self._column += 1
        return ch

    def _mark_start(self) -> None:
        """Remember where the token that is about to be scanned begins."""
        self._start_pos = self._pos
        self._start_line = self._line
        self._start_column = self._column

    def _lexeme(self) -> str:
        """Text from the start of the current token up to now."""
        return self.source[self._start_pos:self._pos]

    def _add_token(self, token_type: TokenType,
                   value: LiteralValue = None) -> None:
        self.tokens.append(Token(token_type, self._lexeme(),
                                 self._start_line, self._start_column, value))

    def _error(self, message: str, line: Optional[int] = None,
               column: Optional[int] = None) -> None:
        """Record an error (at the token start unless a position is given)."""
        self.errors.append(LexicalError(
            message,
            self._start_line if line is None else line,
            self._start_column if column is None else column,
        ))
        if len(self.errors) >= self.max_errors:
            self.errors.append(LexicalError(
                f"too many errors ({self.max_errors}); lexical analysis "
                f"stopped", self._line, self._column))
            raise _TooManyErrors

    def _warning(self, message: str) -> None:
        self.warnings.append(
            LexicalWarning(message, self._start_line, self._start_column))

    # ----- dispatcher -----------------------------------------------------

    def _scan_token(self) -> None:
        """Scan one token (or skip whitespace / a comment)."""
        ch = self._peek()

        if ch in WHITESPACE:
            self._advance()
            return

        self._mark_start()
        nxt = self._peek(1)

        if ch == "/" and nxt == "/":
            self._skip_line_comment()
        elif ch == "/" and nxt == "*":
            self._skip_block_comment()
        elif is_identifier_start(ch):
            self._scan_identifier_or_keyword()
        elif is_digit(ch):
            self._scan_number()
        elif ch == "." and is_digit(nxt):
            self._scan_float_without_leading_digit()
        elif ch == "'":
            self._scan_char()
        elif ch == '"':
            self._scan_string()
        elif ch + nxt in TWO_CHAR_OPERATORS:
            # Two-character operators are tried before one-character
            # ones (maximal munch): "<=" wins over "<".
            self._advance()
            self._advance()
            self._add_token(TWO_CHAR_OPERATORS[ch + nxt])
        elif ch in ONE_CHAR_TOKENS:
            self._advance()
            self._add_token(ONE_CHAR_TOKENS[ch])
        elif ch == "!":
            self._advance()
            self._error("invalid character '!': Python++ has no '!' "
                        "operator (use NOT for negation or != for "
                        "'not equal')")
        else:
            self._advance()
            self._error(f"invalid character {describe_char(ch)}")

    # ----- comments ---------------------------------------------------------

    def _skip_line_comment(self) -> None:
        """``// ...`` up to (not including) the end of the line."""
        while not self._at_end() and self._peek() != "\n":
            self._advance()

    def _skip_block_comment(self) -> None:
        """``/* ... */``, may span lines, does not nest (spec 17)."""
        self._advance()  # '/'
        self._advance()  # '*'
        while not self._at_end():
            if self._peek() == "*" and self._peek(1) == "/":
                self._advance()
                self._advance()
                return
            self._advance()
        self._error("unterminated multi-line comment: '/*' has no "
                    "matching '*/' before the end of the file")

    # ----- identifiers and keywords ----------------------------------------

    def _scan_identifier_or_keyword(self) -> None:
        """Read ``(letter|_)(letter|digit|_)*`` then check the keyword table.

        The whole word is read first, so ``IFX`` is one identifier and not
        the keyword ``IF`` followed by ``X`` (spec 3.4).
        """
        while is_identifier_part(self._peek()):
            self._advance()
        word = self._lexeme()

        if len(word) > MAX_IDENTIFIER_LENGTH:
            self._error(f"identifier '{word}' is too long ({len(word)} "
                        f"characters; the maximum is "
                        f"{MAX_IDENTIFIER_LENGTH})")
            return

        keyword_type = KEYWORDS.get(word)
        if keyword_type is not None:
            value: LiteralValue = None
            if keyword_type is TokenType.TRUE:
                value = True
            elif keyword_type is TokenType.FALSE:
                value = False
            self._add_token(keyword_type, value)
            return

        upper = word.upper()
        if upper in KEYWORDS:
            self._warning(f"'{word}' looks like keyword '{upper}' "
                          f"(keywords are uppercase; '{word}' is treated "
                          f"as an identifier)")
        self._add_token(TokenType.ID)

    # ----- numbers -----------------------------------------------------------

    def _consume_digits(self) -> None:
        while is_digit(self._peek()):
            self._advance()

    def _scan_number(self) -> None:
        """INT_LIT ``digit+`` or FLOAT_LIT ``digit+ . digit+``."""
        self._consume_digits()
        is_float = False

        if self._peek() == ".":
            if is_digit(self._peek(1)):
                is_float = True
                self._advance()            # '.'
                self._consume_digits()
            else:
                self._advance()            # consume the lone '.'
                text = self._lexeme()
                self._error(f"malformed FLOAT literal '{text}': a digit "
                            f"is required after the decimal point "
                            f"(write {text}0)")
                return

        # A number glued to letters, e.g. "12abc" or "2count" (rule 1).
        if is_identifier_start(self._peek()):
            while is_identifier_part(self._peek()):
                self._advance()
            self._error(f"invalid numeric literal '{self._lexeme()}': a "
                        f"number cannot be followed directly by letters, "
                        f"and identifiers cannot start with a digit")
            return

        text = self._lexeme()
        if is_float:
            self._add_token(TokenType.FLOAT_LIT, float(text))
            return

        value = int(text)
        if value > MAX_INT_LITERAL:
            self._error(f"INT literal {text} is out of range (the maximum "
                        f"is {MAX_INT_LITERAL})")
            return
        self._add_token(TokenType.INT_LIT, value)

    def _scan_float_without_leading_digit(self) -> None:
        """``.5`` is not allowed: a digit is needed before the point."""
        self._advance()                    # '.'
        self._consume_digits()
        text = self._lexeme()
        self._error(f"malformed FLOAT literal '{text}': a digit is "
                    f"required before the decimal point (write 0{text})")

    # ----- escapes, characters and strings ---------------------------------

    def _read_escape(self) -> Union[str, _InvalidEscape, None]:
        """Read an escape sequence; the current character is ``\\``.

        Returns the character it stands for, ``_INVALID_ESCAPE`` if the
        escape is not one of the seven valid ones (an error is recorded),
        or ``None`` if the line/file ends right after the backslash (the
        caller then reports the literal as unterminated).
        """
        line, column = self._line, self._column
        self._advance()                    # '\'
        if self._at_end() or self._peek() == "\n":
            return None
        ch = self._advance()
        if ch in ESCAPES:
            return ESCAPES[ch]
        self._error(f"invalid escape sequence '\\{ch}' (valid escapes "
                    f"are {_VALID_ESCAPES_TEXT})", line, column)
        return _INVALID_ESCAPE

    def _scan_char(self) -> None:
        """CHAR_LIT: exactly one character or one escape in ``' '``."""
        self._advance()                    # opening '

        if self._at_end() or self._peek() == "\n":
            self._error("unterminated character literal: missing "
                        "closing '")
            return
        if self._peek() == "'":
            self._advance()
            self._error("empty character literal '': a CHAR literal must "
                        "contain exactly one character")
            return

        valid = True
        value: Optional[str] = None
        if self._peek() == "\\":
            escaped = self._read_escape()
            if escaped is None:
                self._error("unterminated character literal: missing "
                            "closing '")
                return
            if isinstance(escaped, _InvalidEscape):
                valid = False
            else:
                value = escaped
        else:
            value = self._advance()
            if not value.isascii():
                valid = False
                self._error(f"CHAR literal must be an ASCII character, "
                            f"found {describe_char(value)}")

        if self._peek() == "'":
            self._advance()                # closing '
            if valid:
                self._add_token(TokenType.CHAR_LIT, value)
            return

        # More than one character before the closing quote, e.g. 'ab'.
        while not self._at_end() and self._peek() not in "'\n":
            if self._peek() == "\\" and self._peek(1) not in ("", "\n"):
                self._advance()            # skip the escaped character too
            self._advance()
        if self._peek() == "'":
            self._advance()
            self._error(f"character literal {self._lexeme()} contains more "
                        f"than one character (a CHAR holds exactly one; "
                        f"use a STRING with double quotes)")
        else:
            self._error("unterminated character literal: missing "
                        "closing '")

    def _scan_string(self) -> None:
        """STRING_LIT: characters between ``" "`` on a single line."""
        self._advance()                    # opening "
        chars: List[str] = []
        valid = True

        while True:
            if self._at_end() or self._peek() == "\n":
                self._error('unterminated string literal: missing closing " '
                            "before the end of the line (strings cannot "
                            "span lines; use \\n)")
                return
            ch = self._peek()
            if ch == '"':
                self._advance()            # closing "
                break
            if ch == "\\":
                escaped = self._read_escape()
                if escaped is None:
                    continue               # next loop reports unterminated
                if isinstance(escaped, _InvalidEscape):
                    valid = False
                else:
                    chars.append(escaped)
            else:
                chars.append(self._advance())

        if valid:
            self._add_token(TokenType.STRING_LIT, "".join(chars))


def tokenize(source: str) -> List[Token]:
    """Convenience helper: tokenize ``source`` and return the tokens.

    Use the :class:`Lexer` class directly when you also need the errors
    and warnings.
    """
    return Lexer(source).tokenize()
