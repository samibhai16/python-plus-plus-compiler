"""Automated tests for the Python++ hand-written lexer (Phase 2).

Run from the project root with either:

    python -m unittest discover -s tests -v
    python -m pytest tests          (if pytest is installed)

Besides hand-written snippets, these tests read the example programs
directly from the language specification (sections 26 and 27), so the
lexer is always checked against the real documented examples.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import List, Tuple

from spec_examples import (PROJECT_ROOT, spec_invalid_programs,
                           spec_valid_programs)
from pypp.lexer import Lexer
from pypp.tokens import KEYWORDS, TokenCategory, TokenType

T = TokenType


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def lex(source: str) -> Lexer:
    lexer = Lexer(source)
    lexer.tokenize()
    return lexer


def kinds(source: str) -> List[TokenType]:
    """Token types without the final EOF."""
    return [tok.type for tok in lex(source).tokens[:-1]]


def pairs(source: str) -> List[Tuple[TokenType, str]]:
    """(type, lexeme) pairs without the final EOF."""
    return [(tok.type, tok.lexeme) for tok in lex(source).tokens[:-1]]


def error_messages(source: str) -> List[str]:
    return [err.message for err in lex(source).errors]


class LexerTestCase(unittest.TestCase):
    def assertNoLexErrors(self, source: str) -> Lexer:
        lexer = lex(source)
        self.assertEqual(lexer.errors, [],
                         "unexpected errors:\n" +
                         "\n".join(str(e) for e in lexer.errors))
        return lexer

    def assertLexError(self, source: str, fragment: str) -> None:
        messages = error_messages(source)
        self.assertTrue(any(fragment in m for m in messages),
                        f"expected an error containing {fragment!r}, "
                        f"got {messages}")


# ---------------------------------------------------------------------------
# 1. Hello World
# ---------------------------------------------------------------------------

class TestHelloWorld(LexerTestCase):
    SOURCE = ('// Program 1: Hello World\n'
              'START\n'
              '    PRINT("Hello, World!");\n'
              'STOP\n')

    def test_token_sequence_with_positions(self):
        tokens = self.assertNoLexErrors(self.SOURCE).tokens
        expected = [
            (T.START, "START", 2, 1),
            (T.PRINT, "PRINT", 3, 5),
            (T.LPAREN, "(", 3, 10),
            (T.STRING_LIT, '"Hello, World!"', 3, 11),
            (T.RPAREN, ")", 3, 26),
            (T.SEMI, ";", 3, 27),
            (T.STOP, "STOP", 4, 1),
            (T.EOF, "", 5, 1),
        ]
        actual = [(t.type, t.lexeme, t.line, t.column) for t in tokens]
        self.assertEqual(actual, expected)
        self.assertEqual(tokens[3].value, "Hello, World!")

    def test_example_file_matches(self):
        source = (PROJECT_ROOT / "examples" / "hello.pypp").read_text(
            encoding="utf-8")
        self.assertEqual(kinds(source), kinds(self.SOURCE))


# ---------------------------------------------------------------------------
# 2. Variable declarations
# ---------------------------------------------------------------------------

class TestDeclarations(LexerTestCase):
    def test_multiple_declarators(self):
        self.assertEqual(kinds("INT a = 1, b, c = a + 2;"), [
            T.INT, T.ID, T.ASSIGN, T.INT_LIT, T.COMMA, T.ID, T.COMMA,
            T.ID, T.ASSIGN, T.ID, T.PLUS, T.INT_LIT, T.SEMI])

    def test_const_declaration(self):
        self.assertEqual(pairs("CONST FLOAT PI = 3.14159;"), [
            (T.CONST, "CONST"), (T.FLOAT, "FLOAT"), (T.ID, "PI"),
            (T.ASSIGN, "="), (T.FLOAT_LIT, "3.14159"), (T.SEMI, ";")])

    def test_reassignment_and_compound_assignment(self):
        self.assertEqual(kinds("x = 1; x += 2; x -= 3; x *= 4; x /= 5; "
                               "x %= 6;"), [
            T.ID, T.ASSIGN, T.INT_LIT, T.SEMI,
            T.ID, T.PLUS_ASSIGN, T.INT_LIT, T.SEMI,
            T.ID, T.MINUS_ASSIGN, T.INT_LIT, T.SEMI,
            T.ID, T.STAR_ASSIGN, T.INT_LIT, T.SEMI,
            T.ID, T.SLASH_ASSIGN, T.INT_LIT, T.SEMI,
            T.ID, T.PERCENT_ASSIGN, T.INT_LIT, T.SEMI])


# ---------------------------------------------------------------------------
# 3. All five data types and their literals
# ---------------------------------------------------------------------------

class TestDataTypesAndLiterals(LexerTestCase):
    def test_type_keywords(self):
        self.assertEqual(kinds("INT FLOAT CHAR STRING BOOL VOID"), [
            T.INT, T.FLOAT, T.CHAR, T.STRING, T.BOOL, T.VOID])

    def test_literal_values(self):
        source = 'INT a = 42; FLOAT g = 3.75; CHAR c = \'A\'; ' \
                 'STRING s = "Ayesha"; BOOL b = TRUE; BOOL f = FALSE;'
        tokens = self.assertNoLexErrors(source).tokens
        values = {t.type: t.value for t in tokens
                  if t.type in (T.INT_LIT, T.FLOAT_LIT, T.CHAR_LIT,
                                T.STRING_LIT, T.TRUE, T.FALSE)}
        self.assertEqual(values, {
            T.INT_LIT: 42, T.FLOAT_LIT: 3.75, T.CHAR_LIT: "A",
            T.STRING_LIT: "Ayesha", T.TRUE: True, T.FALSE: False})

    def test_integer_and_float_forms(self):
        tokens = lex("0 15 2026 007 0.0 100.0 2147483647").tokens[:-1]
        self.assertEqual([t.type for t in tokens],
                         [T.INT_LIT] * 4 + [T.FLOAT_LIT] * 2 + [T.INT_LIT])
        self.assertEqual(tokens[3].value, 7)        # leading zeros allowed
        self.assertEqual(tokens[-1].value, 2147483647)

    def test_all_escape_sequences(self):
        source = r'''"\n\t\r\0\\\'\"" '\n' '\'' '\\' '\0' '"' "it's"'''
        tokens = self.assertNoLexErrors(source).tokens[:-1]
        self.assertEqual(tokens[0].value, "\n\t\r\0\\'\"")
        self.assertEqual([t.value for t in tokens[1:6]],
                         ["\n", "'", "\\", "\0", '"'])
        self.assertEqual(tokens[6].value, "it's")
        self.assertEqual(tokens[1].lexeme, r"'\n'")   # lexeme kept as written

    def test_empty_string_is_valid(self):
        tokens = self.assertNoLexErrors('""').tokens
        self.assertEqual((tokens[0].type, tokens[0].value),
                         (T.STRING_LIT, ""))

    def test_non_ascii_allowed_inside_string(self):
        tokens = self.assertNoLexErrors('"café"').tokens
        self.assertEqual(tokens[0].value, "café")


# ---------------------------------------------------------------------------
# 4. Arithmetic expressions and operators (maximal munch)
# ---------------------------------------------------------------------------

class TestOperators(LexerTestCase):
    def test_arithmetic_expression(self):
        self.assertEqual(kinds("area = PI * (r + 1) / 2 - x % 3;"), [
            T.ID, T.ASSIGN, T.ID, T.STAR, T.LPAREN, T.ID, T.PLUS,
            T.INT_LIT, T.RPAREN, T.SLASH, T.INT_LIT, T.MINUS, T.ID,
            T.PERCENT, T.INT_LIT, T.SEMI])

    def test_relational_operators(self):
        self.assertEqual(kinds("a < b <= c > d >= e == f != g"), [
            T.ID, T.LT, T.ID, T.LE, T.ID, T.GT, T.ID, T.GE, T.ID,
            T.EQ, T.ID, T.NE, T.ID])

    def test_longest_match_without_spaces(self):
        self.assertEqual(pairs("x<=y==z!=w>=v+=1"), [
            (T.ID, "x"), (T.LE, "<="), (T.ID, "y"), (T.EQ, "=="),
            (T.ID, "z"), (T.NE, "!="), (T.ID, "w"), (T.GE, ">="),
            (T.ID, "v"), (T.PLUS_ASSIGN, "+="), (T.INT_LIT, "1")])

    def test_unary_minus_is_separate_token(self):
        # Negative numbers are unary minus + literal (spec 3.5 rule 3).
        self.assertEqual(kinds("x==-1"), [T.ID, T.EQ, T.MINUS, T.INT_LIT])
        self.assertEqual(kinds("a - -b"), [T.ID, T.MINUS, T.MINUS, T.ID])

    def test_triple_equals_is_eq_then_assign(self):
        self.assertEqual(kinds("a===b"), [T.ID, T.EQ, T.ASSIGN, T.ID])

    def test_plus_plus_is_two_plus_tokens(self):
        # No ++ operator exists; the parser will reject it (spec S11).
        self.assertEqual(kinds("m++"), [T.ID, T.PLUS, T.PLUS])

    def test_cast_syntax(self):
        self.assertEqual(kinds("INT(3.9) FLOAT(a) CHAR(65)"), [
            T.INT, T.LPAREN, T.FLOAT_LIT, T.RPAREN,
            T.FLOAT, T.LPAREN, T.ID, T.RPAREN,
            T.CHAR, T.LPAREN, T.INT_LIT, T.RPAREN])


# ---------------------------------------------------------------------------
# 5. Conditions and logical operators
# ---------------------------------------------------------------------------

class TestConditions(LexerTestCase):
    def test_if_else_if_else(self):
        source = ('IF (marks >= 85) { PRINT("A"); } '
                  'ELSE IF (marks >= 70) { PRINT("B"); } '
                  'ELSE { PRINT("F"); }')
        types = kinds(source)
        self.assertEqual(types.count(T.IF), 2)
        self.assertEqual(types.count(T.ELSE), 2)
        self.assertEqual(types.count(T.LBRACE), types.count(T.RBRACE))
        self.assertEqual(types[:6], [T.IF, T.LPAREN, T.ID, T.GE,
                                     T.INT_LIT, T.RPAREN])

    def test_logical_operators(self):
        self.assertEqual(kinds("a AND NOT b OR c"), [
            T.ID, T.AND, T.NOT, T.ID, T.OR, T.ID])

    def test_logical_keywords_are_case_sensitive(self):
        lexer = lex("and or not")
        self.assertEqual([t.type for t in lexer.tokens[:-1]], [T.ID] * 3)
        self.assertEqual(len(lexer.warnings), 3)


# ---------------------------------------------------------------------------
# 6. SWITCH-CASE
# ---------------------------------------------------------------------------

class TestSwitch(LexerTestCase):
    def test_switch_tokens(self):
        source = ("SWITCH (option) { CASE 'a': { PRINT(1); } "
                  "CASE -1: { BREAK; } DEFAULT: { PRINT(0); } }")
        types = kinds(source)
        self.assertEqual(types[:8], [T.SWITCH, T.LPAREN, T.ID, T.RPAREN,
                                     T.LBRACE, T.CASE, T.CHAR_LIT, T.COLON])
        self.assertIn(T.DEFAULT, types)
        self.assertIn(T.BREAK, types)
        idx = types.index(T.MINUS)
        self.assertEqual(types[idx - 1:idx + 3],
                         [T.CASE, T.MINUS, T.INT_LIT, T.COLON])


# ---------------------------------------------------------------------------
# 7. FOR, WHILE and DO-WHILE
# ---------------------------------------------------------------------------

class TestLoops(LexerTestCase):
    def test_three_part_for(self):
        self.assertEqual(kinds("FOR (INT i = 0; i < 10; i += 1) { }"), [
            T.FOR, T.LPAREN, T.INT, T.ID, T.ASSIGN, T.INT_LIT, T.SEMI,
            T.ID, T.LT, T.INT_LIT, T.SEMI, T.ID, T.PLUS_ASSIGN,
            T.INT_LIT, T.RPAREN, T.LBRACE, T.RBRACE])

    def test_for_with_empty_parts(self):
        self.assertEqual(kinds("FOR (;;) { BREAK; }"), [
            T.FOR, T.LPAREN, T.SEMI, T.SEMI, T.RPAREN, T.LBRACE,
            T.BREAK, T.SEMI, T.RBRACE])

    def test_while_and_do_while(self):
        self.assertEqual(kinds("WHILE (n > 0) { n = n / 10; }"), [
            T.WHILE, T.LPAREN, T.ID, T.GT, T.INT_LIT, T.RPAREN, T.LBRACE,
            T.ID, T.ASSIGN, T.ID, T.SLASH, T.INT_LIT, T.SEMI, T.RBRACE])
        self.assertEqual(kinds("DO { CONTINUE; } WHILE (TRUE);"), [
            T.DO, T.LBRACE, T.CONTINUE, T.SEMI, T.RBRACE, T.WHILE,
            T.LPAREN, T.TRUE, T.RPAREN, T.SEMI])

    def test_no_to_or_step_keywords_in_v11(self):
        # TO and STEP were removed in spec v1.1; they are identifiers now.
        self.assertEqual(kinds("TO STEP"), [T.ID, T.ID])


# ---------------------------------------------------------------------------
# 8. Functions
# ---------------------------------------------------------------------------

class TestFunctions(LexerTestCase):
    def test_function_declaration_and_call(self):
        source = ("FUNC INT add(INT a, INT b) { RETURN a + b; }\n"
                  "FUNC VOID greet() { RETURN; }\n"
                  "START s = add(4, 6); greet(); STOP")
        types = self.assertNoLexErrors(source).tokens
        types = [t.type for t in types[:-1]]
        self.assertEqual(types[:11], [
            T.FUNC, T.INT, T.ID, T.LPAREN, T.INT, T.ID, T.COMMA, T.INT,
            T.ID, T.RPAREN, T.LBRACE])
        self.assertEqual(types.count(T.FUNC), 2)
        self.assertEqual(types.count(T.RETURN), 2)
        self.assertIn(T.VOID, types)


# ---------------------------------------------------------------------------
# 9. Arrays
# ---------------------------------------------------------------------------

class TestArrays(LexerTestCase):
    def test_array_declaration_and_indexing(self):
        self.assertEqual(kinds("INT s[5] = {72, 88}; s[i + 1] = s[0];"), [
            T.INT, T.ID, T.LBRACKET, T.INT_LIT, T.RBRACKET, T.ASSIGN,
            T.LBRACE, T.INT_LIT, T.COMMA, T.INT_LIT, T.RBRACE, T.SEMI,
            T.ID, T.LBRACKET, T.ID, T.PLUS, T.INT_LIT, T.RBRACKET,
            T.ASSIGN, T.ID, T.LBRACKET, T.INT_LIT, T.RBRACKET, T.SEMI])


# ---------------------------------------------------------------------------
# 10. Input / output
# ---------------------------------------------------------------------------

class TestInputOutput(LexerTestCase):
    def test_input_and_print(self):
        self.assertEqual(kinds('INPUT(age, marks[2]); PRINT("Sum = ", a + b); '
                               'PRINT();'), [
            T.INPUT, T.LPAREN, T.ID, T.COMMA, T.ID, T.LBRACKET, T.INT_LIT,
            T.RBRACKET, T.RPAREN, T.SEMI,
            T.PRINT, T.LPAREN, T.STRING_LIT, T.COMMA, T.ID, T.PLUS, T.ID,
            T.RPAREN, T.SEMI,
            T.PRINT, T.LPAREN, T.RPAREN, T.SEMI])


# ---------------------------------------------------------------------------
# 11. Comments
# ---------------------------------------------------------------------------

class TestComments(LexerTestCase):
    def test_single_line_comment(self):
        self.assertEqual(pairs("INT x = 5;   // initial value\nx = 6;"), [
            (T.INT, "INT"), (T.ID, "x"), (T.ASSIGN, "="), (T.INT_LIT, "5"),
            (T.SEMI, ";"), (T.ID, "x"), (T.ASSIGN, "="), (T.INT_LIT, "6"),
            (T.SEMI, ";")])

    def test_comment_at_end_of_file_without_newline(self):
        self.assertEqual(kinds("STOP // bye"), [T.STOP])

    def test_multi_line_comment_and_line_tracking(self):
        source = ("/* This program calculates\n"
                  "   the average. */\n"
                  "INT a; /* inline */ INT b;")
        tokens = self.assertNoLexErrors(source).tokens
        self.assertEqual([t.type for t in tokens[:-1]],
                         [T.INT, T.ID, T.SEMI, T.INT, T.ID, T.SEMI])
        self.assertEqual((tokens[0].line, tokens[0].column), (3, 1))
        self.assertEqual((tokens[3].line, tokens[3].column), (3, 21))

    def test_comment_markers_inside_string(self):
        tokens = self.assertNoLexErrors('"http://site /* no */"').tokens
        self.assertEqual(tokens[0].value, "http://site /* no */")

    def test_comments_do_not_nest(self):
        # The comment ends at the first */ ; "c */" is scanned as code.
        self.assertEqual(pairs("/* a /* b */ c */"), [
            (T.ID, "c"), (T.STAR, "*"), (T.SLASH, "/")])

    def test_non_ascii_allowed_in_comments(self):
        self.assertNoLexErrors("// café ☕\n/* naïve */ STOP")

    def test_slash_alone_is_division(self):
        self.assertEqual(kinds("a / b"), [T.ID, T.SLASH, T.ID])


# ---------------------------------------------------------------------------
# Keywords vs identifiers
# ---------------------------------------------------------------------------

class TestKeywordsAndIdentifiers(LexerTestCase):
    def test_exactly_28_keywords(self):
        self.assertEqual(len(KEYWORDS), 28)

    def test_every_keyword_is_recognised(self):
        source = " ".join(KEYWORDS)
        tokens = self.assertNoLexErrors(source).tokens[:-1]
        self.assertEqual([t.type for t in tokens], list(KEYWORDS.values()))
        self.assertTrue(all(t.type.category is TokenCategory.KEYWORD
                            for t in tokens))

    def test_identifier_rules(self):
        self.assertEqual(pairs("count total_marks _temp studentAge2 MAX_SIZE"),
                         [(T.ID, "count"), (T.ID, "total_marks"),
                          (T.ID, "_temp"), (T.ID, "studentAge2"),
                          (T.ID, "MAX_SIZE")])

    def test_keyword_prefix_is_identifier(self):
        # Whole word read first: IFX is not IF + X (spec 3.4).
        self.assertEqual(pairs("IFX INT1 PRINTER _IF"), [
            (T.ID, "IFX"), (T.ID, "INT1"), (T.ID, "PRINTER"), (T.ID, "_IF")])

    def test_case_sensitivity(self):
        self.assertEqual(kinds("total Total TOTAL"), [T.ID, T.ID, T.ID])

    def test_lowercase_keyword_is_identifier_with_warning(self):
        lexer = lex('print("hi");')
        self.assertEqual(lexer.tokens[0].type, T.ID)
        self.assertEqual(lexer.errors, [])
        self.assertEqual(len(lexer.warnings), 1)
        self.assertIn("'print' looks like keyword 'PRINT'",
                      lexer.warnings[0].message)
        self.assertTrue(str(lexer.warnings[0]).startswith("[Warning] line 1"))

    def test_identifier_length_limit(self):
        self.assertNoLexErrors("a" * 31)
        self.assertLexError("b" * 32, "is too long (32 characters")

    def test_hyphen_splits_identifiers(self):
        self.assertEqual(kinds("total-marks"), [T.ID, T.MINUS, T.ID])


# ---------------------------------------------------------------------------
# Line and column tracking
# ---------------------------------------------------------------------------

class TestPositions(LexerTestCase):
    def test_positions_over_several_lines(self):
        source = "START\n\tINT x;\n  x = 10;\r\nSTOP"
        tokens = self.assertNoLexErrors(source).tokens
        got = [(t.lexeme, t.line, t.column) for t in tokens]
        self.assertEqual(got, [
            ("START", 1, 1), ("INT", 2, 2), ("x", 2, 6), (";", 2, 7),
            ("x", 3, 3), ("=", 3, 5), ("10", 3, 7), (";", 3, 9),
            ("STOP", 4, 1), ("", 4, 5)])

    def test_eof_always_last(self):
        for source in ("", "   \n  ", "// only a comment", "STOP"):
            with self.subTest(source=source):
                tokens = lex(source).tokens
                self.assertEqual(tokens[-1].type, T.EOF)
                self.assertEqual(sum(t.type is T.EOF for t in tokens), 1)

    def test_tokenize_twice_returns_same_list(self):
        lexer = Lexer("INT x;")
        self.assertIs(lexer.tokenize(), lexer.tokenize())


# ---------------------------------------------------------------------------
# 12. Invalid characters
# ---------------------------------------------------------------------------

class TestInvalidCharacters(LexerTestCase):
    def test_spec_example_L1_position(self):
        lexer = lex("START\n    INT x = 5 @ 3;\nSTOP")
        self.assertEqual(len(lexer.errors), 1)
        self.assertEqual(str(lexer.errors[0]),
                         "[Lexical Error] line 2, col 15: invalid character '@'")

    def test_scanning_continues_after_error(self):
        lexer = lex("INT x = 5 @ 3;")
        self.assertEqual([t.type for t in lexer.tokens[:-1]], [
            T.INT, T.ID, T.ASSIGN, T.INT_LIT, T.INT_LIT, T.SEMI])

    def test_various_invalid_characters(self):
        for ch in "@$#`?~^&|.\\":
            with self.subTest(ch=ch):
                self.assertLexError(f"x {ch} y", f"invalid character '{ch}'")

    def test_lone_exclamation_mark(self):
        self.assertLexError("BOOL ok = !TRUE;", "use NOT")

    def test_non_ascii_outside_string(self):
        self.assertLexError("INT café = 1;", "U+00E9")

    def test_several_errors_reported(self):
        lexer = lex("@\n$\n#")
        self.assertEqual([(e.line, e.column) for e in lexer.errors],
                         [(1, 1), (2, 1), (3, 1)])

    def test_error_limit(self):
        lexer = Lexer("@" * 100, max_errors=5)
        lexer.tokenize()
        self.assertEqual(len(lexer.errors), 6)        # 5 + "too many errors"
        self.assertIn("too many errors", lexer.errors[-1].message)
        self.assertEqual(lexer.tokens[-1].type, T.EOF)


# ---------------------------------------------------------------------------
# 13. Malformed literals
# ---------------------------------------------------------------------------

class TestMalformedLiterals(LexerTestCase):
    def test_float_missing_digits_after_point(self):
        self.assertLexError("FLOAT f = 3.;", "malformed FLOAT literal '3.'")

    def test_float_missing_digits_before_point(self):
        self.assertLexError("FLOAT f = .5;", "malformed FLOAT literal '.5'")

    def test_number_followed_by_letters(self):
        self.assertLexError("INT 2count = 0;",
                            "invalid numeric literal '2count'")
        self.assertLexError("x = 12abc;", "invalid numeric literal '12abc'")
        self.assertLexError("x = 3.5kg;", "invalid numeric literal '3.5kg'")

    def test_int_out_of_range(self):
        self.assertNoLexErrors("2147483647")
        self.assertLexError("2147483648", "out of range")

    def test_bad_character_literals(self):
        self.assertLexError("CHAR a = 'ab';", "more than one character")
        self.assertLexError("CHAR b = '';", "empty character literal")
        self.assertLexError("CHAR c = 'x", "unterminated character literal")
        self.assertLexError("CHAR d = '\\q';", "invalid escape sequence '\\q'")
        self.assertLexError("CHAR e = 'é';", "must be an ASCII character")

    def test_bad_string_literals(self):
        self.assertLexError('PRINT("Hello);', "unterminated string literal")
        self.assertLexError('s = "line one\nline two";',
                            "unterminated string literal")
        self.assertLexError('s = "tab\\q";', "invalid escape sequence '\\q'")
        self.assertLexError('s = "ends with backslash\\', "unterminated string")

    def test_unterminated_string_position_is_opening_quote(self):
        lexer = lex('START\n    PRINT("Hello);\nSTOP')
        self.assertEqual((lexer.errors[0].line, lexer.errors[0].column),
                         (2, 11))
        # The next line is still scanned normally.
        self.assertEqual(lexer.tokens[-2].type, T.STOP)

    def test_malformed_literal_produces_no_token(self):
        self.assertEqual(kinds("x = 3.;"), [T.ID, T.ASSIGN, T.SEMI])


# ---------------------------------------------------------------------------
# 14. Unterminated multi-line comment
# ---------------------------------------------------------------------------

class TestUnterminatedComment(LexerTestCase):
    def test_reported_at_comment_start(self):
        lexer = lex('START\n    /* this comment never ends\n    PRINT("hi");\n'
                    'STOP\n')
        self.assertEqual(len(lexer.errors), 1)
        err = lexer.errors[0]
        self.assertIn("unterminated multi-line comment", err.message)
        self.assertEqual((err.line, err.column), (2, 5))
        # Everything after /* was swallowed by the comment.
        self.assertEqual([t.type for t in lexer.tokens], [T.START, T.EOF])

    def test_star_without_slash_does_not_close(self):
        self.assertLexError("/* * / */x /* *", "unterminated multi-line")


# ---------------------------------------------------------------------------
# Programs taken directly from the specification
# ---------------------------------------------------------------------------

class TestSpecificationPrograms(LexerTestCase):
    def test_all_valid_programs_from_section_26(self):
        programs = spec_valid_programs()
        self.assertEqual(len(programs), 11)
        for name, source in programs.items():
            with self.subTest(program=name):
                lexer = self.assertNoLexErrors(source)
                self.assertEqual(lexer.tokens[-1].type, T.EOF)
                types = [t.type for t in lexer.tokens]
                self.assertIn(T.START, types)
                self.assertIn(T.STOP, types)

    # Expected message fragments for the lexical-error examples (27.1).
    LEXICAL_EXAMPLES = {
        "L1": ["invalid character '@'"],
        "L2": ["unterminated string literal"],
        "L3": ["malformed FLOAT literal '3.'",
               "invalid numeric literal '2count'"],
        "L4": ["more than one character", "empty character literal",
               "invalid escape sequence '\\q'"],
        "L5": ["unterminated multi-line comment"],
        "L6": ["invalid character '!'"],
    }

    def test_lexical_error_examples_from_section_27_1(self):
        programs = spec_invalid_programs()
        for label, fragments in self.LEXICAL_EXAMPLES.items():
            with self.subTest(example=label):
                messages = error_messages(programs[label])
                for fragment in fragments:
                    self.assertTrue(any(fragment in m for m in messages),
                                    f"{label}: no error with {fragment!r} "
                                    f"in {messages}")

    def test_syntax_and_semantic_examples_are_lexically_valid(self):
        # Sections 27.2 / 27.3 contain errors for LATER phases only.
        programs = spec_invalid_programs()
        later = {k: v for k, v in programs.items() if k[0] in "SM"}
        self.assertGreaterEqual(len(later), 25)
        for label, source in later.items():
            with self.subTest(example=label):
                self.assertNoLexErrors(source)


# ---------------------------------------------------------------------------
# Command-line driver
# ---------------------------------------------------------------------------

class TestMainScript(unittest.TestCase):
    def run_main(self, path: Path) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(PROJECT_ROOT / "main.py"), str(path)],
            capture_output=True, text=True, encoding="utf-8",
            cwd=PROJECT_ROOT)

    def test_hello_example(self):
        result = self.run_main(PROJECT_ROOT / "examples" / "hello.pypp")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("STRING_LIT", result.stdout)
        self.assertIn('"Hello, World!"', result.stdout)
        self.assertIn("0 lexical error(s)", result.stdout)

    def test_file_with_errors_exits_with_1(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.pypp"
            path.write_text("START\n    INT x = 5 @ 3;\nSTOP\n",
                            encoding="utf-8")
            result = self.run_main(path)
        self.assertEqual(result.returncode, 1)
        self.assertIn("[Lexical Error] line 2, col 15: invalid character '@'",
                      result.stdout)

    def test_missing_file_exits_with_2(self):
        result = self.run_main(PROJECT_ROOT / "no_such_file.pypp")
        self.assertEqual(result.returncode, 2)
        self.assertIn("file not found", result.stderr)


if __name__ == "__main__":
    unittest.main()
