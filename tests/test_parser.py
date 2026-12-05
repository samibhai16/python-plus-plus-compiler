"""Automated tests for the Python++ recursive-descent parser (Phase 3).

Run from the project root:

    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import random
import subprocess
import sys
import unittest
from typing import List

from spec_examples import (PROJECT_ROOT, spec_invalid_programs,
                           spec_valid_programs)
from pypp import ast_nodes as ast
from pypp.ast_printer import format_ast, format_expr
from pypp.lexer import Lexer
from pypp.parser import Parser, ParseResult, parse
from pypp.tokens import Token, TokenType


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def parse_expr(text: str) -> str:
    """Parse one expression and return it fully parenthesised."""
    lexer = Lexer(text)
    parser = Parser(lexer.tokenize())
    node = parser.parse_expression()
    if parser.errors or node is None:
        raise AssertionError(f"syntax errors in {text!r}: "
                             f"{[str(e) for e in parser.errors]}")
    return format_expr(node)


def expr_errors(text: str) -> List[str]:
    parser = Parser(Lexer(text).tokenize())
    parser.parse_expression()
    return [e.message for e in parser.errors]


def wrap(body: str) -> str:
    """Put statements inside START ... STOP."""
    return f"START\n{body}\nSTOP\n"


class ParserTestCase(unittest.TestCase):
    def parse_ok(self, source: str) -> ast.Program:
        result = parse(source)
        problems = [str(e) for e in result.lexical_errors +
                    result.syntax_errors]
        self.assertEqual(problems, [], "unexpected errors")
        return result.program

    def main_stmts(self, body: str) -> List[ast.Node]:
        return self.parse_ok(wrap(body)).main

    def stmt(self, body: str) -> ast.Node:
        stmts = self.main_stmts(body)
        self.assertEqual(len(stmts), 1)
        return stmts[0]

    def syntax_messages(self, source: str) -> List[str]:
        return [e.message for e in parse(source).syntax_errors]

    def assertSyntaxError(self, source: str, fragment: str) -> None:
        messages = self.syntax_messages(source)
        self.assertTrue(any(fragment in m for m in messages),
                        f"expected a syntax error containing {fragment!r}, "
                        f"got {messages}")


# ---------------------------------------------------------------------------
# Program structure
# ---------------------------------------------------------------------------

class TestProgramStructure(ParserTestCase):
    def test_hello_world_ast(self):
        program = self.parse_ok(wrap('    PRINT("Hello, World!");'))
        self.assertEqual(program.declarations, [])
        self.assertEqual(program.main, [
            ast.Print([ast.Literal("Hello, World!", "STRING")])])
        self.assertEqual((program.main[0].line, program.main[0].column),
                         (2, 5))

    def test_empty_main_program(self):
        self.assertEqual(self.parse_ok("START\nSTOP").main, [])

    def test_globals_and_functions_before_start(self):
        program = self.parse_ok(
            "CONST INT LIMIT = 10;\nINT counter = 0;\n"
            "FUNC INT square(INT n) { RETURN n * n; }\n"
            "START PRINT(square(LIMIT)); STOP")
        kinds = [type(d).__name__ for d in program.declarations]
        self.assertEqual(kinds, ["Declaration", "Declaration", "FuncDecl"])
        self.assertTrue(program.declarations[0].is_const)

    def test_missing_start(self):
        self.assertSyntaxError("INT x;\nPRINT(x);\nSTOP",
                               "expected START before the main program")

    def test_missing_stop(self):
        self.assertSyntaxError("START\nPRINT(1);\n",
                               "expected STOP at the end of the program")

    def test_tokens_after_stop(self):
        self.assertSyntaxError("START\nSTOP\nPRINT(1);",
                               "nothing may follow STOP")

    def test_empty_file(self):
        self.assertSyntaxError("", "expected START")

    def test_statement_before_globals_is_reported(self):
        self.assertSyntaxError("} START STOP", "expected a function, a global")


# ---------------------------------------------------------------------------
# Expressions: precedence and associativity (spec section 8)
# ---------------------------------------------------------------------------

class TestExpressions(unittest.TestCase):
    CASES = {
        "2 + 3 * 4": "(2 + (3 * 4))",
        "(2 + 3) * 4": "((2 + 3) * 4)",
        "10 - 4 - 3": "((10 - 4) - 3)",
        "a / b * c % d": "(((a / b) * c) % d)",
        "-x * y": "((-x) * y)",
        "- - x": "(-(-x))",
        "+x - -y": "((+x) - (-y))",
        "a + b > c * d": "((a + b) > (c * d))",
        "a < b == c < d": "((a < b) == (c < d))",
        "a == b": "(a == b)",
        "NOT x > 5": "(NOT (x > 5))",
        "NOT a AND b": "((NOT a) AND b)",
        "NOT NOT a": "(NOT (NOT a))",
        "a OR b AND c": "(a OR (b AND c))",
        "a AND b OR c AND d": "((a AND b) OR (c AND d))",
        "a OR b OR c": "((a OR b) OR c)",
        "x == (NOT y)": "(x == (NOT y))",
        "marks >= 70 AND marks < 85 OR NOT hasAttendance":
            "(((marks >= 70) AND (marks < 85)) OR (NOT hasAttendance))",
        "j % 2 == 0": "((j % 2) == 0)",
        "INT(area) + FLOAT(a) / b": "(INT(area) + (FLOAT(a) / b))",
        "CHAR(65)": "CHAR(65)",
        "add(1, 2 * 3) - f()": "(add(1, (2 * 3)) - f())",
        "scores[i + 1] * 2": "(scores[(i + 1)] * 2)",
        "first + second": "(first + second)",
        "3.14 * r * r": "((3.14 * r) * r)",
        "'A' != c": "('A' != c)",
        "TRUE AND FALSE": "(TRUE AND FALSE)",
        '"Line\\n"': '"Line\\n"',
    }

    def test_precedence_and_associativity(self):
        for source, expected in self.CASES.items():
            with self.subTest(expr=source):
                self.assertEqual(parse_expr(source), expected)

    def test_chained_relational_is_error(self):
        messages = expr_errors("a < b < c")
        self.assertTrue(any("cannot be chained" in m for m in messages),
                        messages)

    def test_chained_equality_is_error(self):
        self.assertTrue(any("cannot be chained" in m
                            for m in expr_errors("a == b == c")))

    def test_not_after_equality_needs_parentheses(self):
        self.assertTrue(any("put it in parentheses" in m
                            for m in expr_errors("x == NOT y")))

    def test_missing_operand(self):
        self.assertTrue(any("expected an expression" in m
                            for m in expr_errors("a +")))

    def test_unbalanced_parenthesis(self):
        self.assertTrue(any("')' to close the parenthesis" in m
                            for m in expr_errors("(a + b")))

    def test_cast_requires_parenthesis(self):
        self.assertTrue(any("'(' after INT" in m
                            for m in expr_errors("INT x")))

    def test_literal_values_and_types(self):
        node = Parser(Lexer("f(42, 2.5, 'z', \"s\", TRUE)").tokenize()) \
            .parse_expression()
        self.assertEqual([(a.value, a.type_name) for a in node.args], [
            (42, "INT"), (2.5, "FLOAT"), ("z", "CHAR"), ("s", "STRING"),
            (True, "BOOL")])

    def test_operator_node_positions(self):
        node = Parser(Lexer("a +\n b").tokenize()).parse_expression()
        self.assertEqual((node.line, node.column), (1, 3))


# ---------------------------------------------------------------------------
# Declarations and assignments
# ---------------------------------------------------------------------------

class TestDeclarations(ParserTestCase):
    def test_declaration_with_several_declarators(self):
        decl = self.stmt("INT a = 1, b, c = a + 2;")
        self.assertEqual(decl.type_name, "INT")
        self.assertEqual([d.name for d in decl.declarators], ["a", "b", "c"])
        self.assertIsNone(decl.declarators[1].init)
        self.assertEqual(format_expr(decl.declarators[2].init), "(a + 2)")

    def test_const_declaration(self):
        decl = self.stmt("CONST FLOAT PI = 3.14159;")
        self.assertTrue(decl.is_const)
        self.assertEqual(decl.declarators[0].init,
                         ast.Literal(3.14159, "FLOAT"))

    def test_const_needs_initialiser(self):
        self.assertSyntaxError(wrap("CONST INT X;"), "needs an initial value")

    def test_array_declarations(self):
        decl = self.stmt("INT primes[5] = {2, 3, 5, 7, 11};")
        d = decl.declarators[0]
        self.assertTrue(d.is_array)
        self.assertEqual(d.array_size, 5)
        self.assertEqual([e.value for e in d.array_init], [2, 3, 5, 7, 11])
        plain = self.stmt("FLOAT temps[3];").declarators[0]
        self.assertEqual((plain.array_size, plain.array_init), (3, None))

    def test_array_size_must_be_integer_literal(self):
        self.assertSyntaxError(wrap("INT a[n];"), "integer literal")
        self.assertSyntaxError(wrap("INT a[-3];"), "integer literal")

    def test_zero_size_is_left_for_semantic_analysis(self):
        # [0] is syntactically valid; spec 20.3 rule 8 rejects it later.
        self.assertEqual(self.stmt("INT b[0];").declarators[0].array_size, 0)

    def test_missing_semicolon_spec_message(self):
        self.assertSyntaxError(wrap("INT x = 10\nPRINT(x);"),
                               "expected ';' or ',' after declaration, "
                               "found 'PRINT'")

    def test_all_assignment_operators(self):
        stmts = self.main_stmts("x = 1; x += 2; x -= 3; x *= 4; x /= 5; "
                                "x %= 6;")
        self.assertEqual([s.op for s in stmts],
                         ["=", "+=", "-=", "*=", "/=", "%="])

    def test_indexed_assignment(self):
        node = self.stmt("marks[i + 1] = marks[i] * 2;")
        self.assertIsInstance(node.target, ast.Index)
        self.assertEqual(format_expr(node.target), "marks[(i + 1)]")
        self.assertEqual(format_expr(node.value), "(marks[i] * 2)")

    def test_chained_assignment_is_error(self):
        self.assertSyntaxError(wrap("a = b = 0;"), "chained assignment")

    def test_expression_statement_is_error(self):
        self.assertSyntaxError(wrap("a + 1;"),
                               "expected an assignment operator")
        self.assertSyntaxError(wrap("a;"), "expected '=', '[' or '('")

    def test_plus_plus_is_error(self):
        self.assertSyntaxError(wrap("i++;"), "'++' is not supported")


# ---------------------------------------------------------------------------
# Statements
# ---------------------------------------------------------------------------

class TestStatements(ParserTestCase):
    def test_if_else_if_else_chain(self):
        node = self.stmt('IF (m >= 85) { PRINT("A"); } '
                         'ELSE IF (m >= 70) { PRINT("B"); } '
                         'ELSE { PRINT("F"); }')
        self.assertIsInstance(node, ast.If)
        self.assertIsInstance(node.else_branch, ast.If)
        self.assertIsInstance(node.else_branch.else_branch, ast.Block)
        self.assertEqual(format_expr(node.else_branch.condition),
                         "(m >= 70)")

    def test_nested_if_and_dangling_else(self):
        # ELSE belongs to the IF whose block it follows (braces decide).
        node = self.stmt("IF (a) { IF (b) { x = 1; } ELSE { x = 2; } }")
        self.assertIsNone(node.else_branch)
        inner = node.then_block.statements[0]
        self.assertIsInstance(inner.else_branch, ast.Block)

    def test_if_requires_parentheses_and_braces(self):
        self.assertSyntaxError(wrap('IF x > 0 { PRINT(1); }'),
                               "expected '(' after IF")
        self.assertSyntaxError(wrap('IF (x > 0) PRINT(1);'),
                               "braces are required")

    def test_switch(self):
        node = self.stmt("SWITCH (c) { CASE 'a': { PRINT(1); } "
                         "CASE -1: { BREAK; } DEFAULT: { PRINT(0); } }")
        self.assertEqual([(c.label.value, c.label.type_name)
                          for c in node.cases], [("a", "CHAR"), (-1, "INT")])
        self.assertIsInstance(node.default, ast.Block)
        self.assertIsInstance(node.cases[1].body.statements[0], ast.Break)

    def test_switch_without_default_or_cases(self):
        self.assertIsNone(self.stmt("SWITCH (d) { CASE 1: { } }").default)
        self.assertEqual(self.stmt("SWITCH (d) { }").cases, [])

    def test_case_label_must_be_literal(self):
        self.assertSyntaxError(wrap("SWITCH (d) { CASE x: { } }"),
                               "must be an INT or CHAR literal")

    def test_duplicate_default(self):
        self.assertSyntaxError(
            wrap("SWITCH (d) { DEFAULT: { } DEFAULT: { } }"),
            "only one DEFAULT")

    def test_for_with_declaration(self):
        node = self.stmt("FOR (INT i = 1; i <= 10; i += 1) { sum += i; }")
        self.assertIsInstance(node.init, ast.Declaration)
        self.assertEqual(node.init.declarators[0].name, "i")
        self.assertEqual(format_expr(node.condition), "(i <= 10)")
        self.assertEqual((node.update.target.name, node.update.op),
                         ("i", "+="))
        self.assertEqual(len(node.body.statements), 1)

    def test_for_with_assignment_and_empty_parts(self):
        node = self.stmt("FOR (k = 1; k < n; k *= 2) { }")
        self.assertIsInstance(node.init, ast.Assign)
        empty = self.stmt("FOR (;;) { BREAK; }")
        self.assertEqual((empty.init, empty.condition, empty.update),
                         (None, None, None))
        partial = self.stmt("FOR (; p < 100; p *= 2) { }")
        self.assertIsNone(partial.init)

    def test_for_header_variable_must_be_initialised(self):
        self.assertSyntaxError(wrap("FOR (INT i; i < 3; i += 1) { }"),
                               "must be initialised")

    def test_for_update_must_be_assignment(self):
        self.assertSyntaxError(wrap("FOR (INT i = 0; i < 3; PRINT(i)) { }"),
                               "must be an assignment")

    def test_while_and_do_while(self):
        loop = self.stmt("WHILE (n > 0) { n = n / 10; }")
        self.assertIsInstance(loop, ast.While)
        do = self.stmt("DO { c += 1; } WHILE (c <= 3);")
        self.assertIsInstance(do, ast.DoWhile)
        self.assertEqual(format_expr(do.condition), "(c <= 3)")

    def test_do_while_needs_semicolon(self):
        self.assertSyntaxError(wrap("DO { } WHILE (TRUE)"),
                               "';' after the DO-WHILE statement")

    def test_input_print_return_break_continue(self):
        stmts = self.main_stmts('INPUT(age, marks[2]); PRINT("a", b + 1); '
                                'PRINT();')
        self.assertEqual(len(stmts[0].targets), 2)
        self.assertIsInstance(stmts[0].targets[1], ast.Index)
        self.assertEqual(len(stmts[1].args), 2)
        self.assertEqual(stmts[2].args, [])
        func = self.parse_ok("FUNC VOID f() { RETURN; }\n"
                             "FUNC INT g() { WHILE (TRUE) { BREAK; "
                             "CONTINUE; } RETURN 1; }\nSTART STOP")
        self.assertIsNone(func.declarations[0].body.statements[0].value)
        loop_body = func.declarations[1].body.statements[0].body.statements
        self.assertEqual([type(s) for s in loop_body],
                         [ast.Break, ast.Continue])

    def test_input_needs_a_variable(self):
        self.assertSyntaxError(wrap("INPUT();"), "at least one variable")

    def test_call_statement(self):
        node = self.stmt("greet(\"Python++\");")
        self.assertIsInstance(node, ast.CallStmt)
        self.assertEqual(node.call.name, "greet")

    def test_nested_block_statement(self):
        node = self.stmt("{ INT x = 1; { x = 2; } }")
        self.assertIsInstance(node, ast.Block)
        self.assertIsInstance(node.statements[1], ast.Block)

    def test_empty_statement_is_error(self):
        self.assertSyntaxError(wrap(";"), "expected a statement, found ';'")


# ---------------------------------------------------------------------------
# Functions
# ---------------------------------------------------------------------------

class TestFunctions(ParserTestCase):
    def test_function_declaration(self):
        program = self.parse_ok("FUNC FLOAT average(FLOAT a, FLOAT b) {\n"
                                "    RETURN (a + b) / 2;\n}\nSTART STOP")
        func = program.declarations[0]
        self.assertEqual((func.return_type, func.name), ("FLOAT", "average"))
        self.assertEqual([(p.type_name, p.name) for p in func.params],
                         [("FLOAT", "a"), ("FLOAT", "b")])
        self.assertEqual(format_expr(func.body.statements[0].value),
                         "((a + b) / 2)")

    def test_void_function_without_parameters(self):
        func = self.parse_ok("FUNC VOID line() { PRINT(\"--\"); }\n"
                             "START line(); STOP").declarations[0]
        self.assertEqual((func.return_type, func.params), ("VOID", []))

    def test_array_parameter_rejected(self):
        self.assertSyntaxError("FUNC INT sum(INT a[]) { RETURN 0; }\n"
                               "START STOP", "array parameters are not "
                                             "supported")

    def test_void_parameter_rejected(self):
        self.assertSyntaxError("FUNC INT f(VOID x) { RETURN 0; }\nSTART STOP",
                               "expected a parameter type")

    def test_function_inside_main_rejected(self):
        self.assertSyntaxError(wrap("FUNC INT f() { RETURN 1; }"),
                               "must be declared before START")


# ---------------------------------------------------------------------------
# Error recovery (panic mode)
# ---------------------------------------------------------------------------

class TestErrorRecovery(ParserTestCase):
    def test_several_errors_in_one_run(self):
        source = wrap("INT x = 10\n"
                      "PRINT(x);\n"
                      "y = ;\n"
                      "IF (x > 1) { PRINT(\"big\") }\n"
                      "PRINT(\"end\");")
        result = parse(source)
        lines = [e.line for e in result.syntax_errors]
        self.assertEqual(lines, [3, 4, 5])
        # Statements after the errors are still in the AST.
        self.assertIsInstance(result.program.main[-1], ast.Print)

    def test_error_inside_block_does_not_cascade(self):
        result = parse(wrap("WHILE (TRUE) {\n  x = = 1;\n  BREAK;\n}\n"
                            "PRINT(1);"))
        self.assertEqual(len(result.syntax_errors), 1)
        self.assertIsInstance(result.program.main[-1], ast.Print)

    def test_missing_closing_brace(self):
        result = parse("START\nIF (TRUE) {\n  PRINT(1);\nSTOP\n")
        self.assertEqual([e.message for e in result.syntax_errors],
                         ["expected '}' to close the block opened at line 2, "
                          "found 'STOP'"])

    def test_broken_function_does_not_hide_main(self):
        result = parse("FUNC INT f( { RETURN 1; }\n"
                       "START\nPRINT(2);\nSTOP")
        self.assertEqual(len(result.syntax_errors), 1)
        self.assertEqual(len(result.program.main), 1)

    def test_error_limit(self):
        source = wrap("\n".join("x = ;" for _ in range(40)))
        result = parse(source)
        self.assertEqual(len(result.syntax_errors), 26)
        self.assertIn("too many errors", result.syntax_errors[-1].message)

    def test_parser_always_terminates_on_random_tokens(self):
        rng = random.Random(4031)
        kinds = [t for t in TokenType if t is not TokenType.EOF]
        for _ in range(300):
            tokens = [Token(rng.choice(kinds), "x", 1, i + 1)
                      for i in range(rng.randint(0, 40))]
            parser = Parser(tokens)
            parser.parse_program()             # must not hang or crash
            self.assertLessEqual(len(parser.errors), 26)


# ---------------------------------------------------------------------------
# Programs from the specification
# ---------------------------------------------------------------------------

class TestSpecificationPrograms(ParserTestCase):
    def test_all_valid_programs_parse(self):
        programs = spec_valid_programs()
        self.assertEqual(len(programs), 11)
        for name, source in programs.items():
            with self.subTest(program=name):
                program = self.parse_ok(source)
                self.assertGreater(len(program.main), 0)

    def test_program_8_functions_structure(self):
        source = spec_valid_programs()[
            "26.8 Functions with parameters and return values"]
        program = self.parse_ok(source)
        self.assertEqual([f.name for f in program.declarations],
                         ["add", "factorial", "isEven", "average", "greet"])
        factorial = program.declarations[1]
        self.assertEqual(format_expr(factorial.body.statements[1].value),
                         "(n * factorial((n - 1)))")

    def test_program_11_combined_structure(self):
        name = next(n for n in spec_valid_programs() if n.startswith("26.11"))
        program = self.parse_ok(spec_valid_programs()[name])
        kinds = [type(s).__name__ for s in program.main]
        for expected in ("Declaration", "Print", "Input", "For", "Assign",
                         "DoWhile", "Switch", "CallStmt"):
            self.assertIn(expected, kinds)

    # Expected (line, message fragment) of the FIRST error of each
    # syntax-error example in spec section 27.2.
    SYNTAX_EXAMPLES = {
        "S1": (3, "expected ';' or ',' after declaration, found 'PRINT'"),
        "S2": (4, "expected '}' to close the block"),
        "S3": (3, "expected '(' after IF"),
        "S4": (2, "ELSE without a matching IF"),
        "S5": (5, "DEFAULT must be the last clause"),
        "S6": (3, "relational operators cannot be chained"),
        "S7": (2, "functions must be declared before START"),
        "S8": (3, "chained assignment"),
        "S9": (3, "expected an assignment operator"),
        "S10": (2, "expected ';' after the function call, found '{'"),
        "S11": (2, "expected ';' after the FOR initialization"),
    }

    def test_syntax_error_examples(self):
        programs = spec_invalid_programs()
        for label, (line, fragment) in self.SYNTAX_EXAMPLES.items():
            with self.subTest(example=label):
                result = parse(programs[label])
                self.assertEqual(result.lexical_errors, [])
                self.assertTrue(result.syntax_errors, "no syntax error")
                first = result.syntax_errors[0]
                self.assertEqual(first.line, line, str(first))
                self.assertIn(fragment, first.message)

    def test_s11_reports_exactly_the_five_documented_errors(self):
        result = parse(spec_invalid_programs()["S11"])
        self.assertEqual([e.line for e in result.syntax_errors],
                         [2, 3, 4, 5, 6])
        self.assertIn("'++' is not supported", result.syntax_errors[2].message)

    def test_semantic_examples_are_syntactically_valid(self):
        programs = spec_invalid_programs()
        semantic = {k: v for k, v in programs.items() if k.startswith("M")}
        self.assertEqual(len(semantic), 15)
        for label, source in semantic.items():
            with self.subTest(example=label):
                self.parse_ok(source)


# ---------------------------------------------------------------------------
# AST printer and command-line driver
# ---------------------------------------------------------------------------

class TestOutput(ParserTestCase):
    def test_format_ast_contains_structure(self):
        program = self.parse_ok(wrap("IF (a < 1) { x = -a; }"))
        text = format_ast(program)
        for fragment in ("Program", "If @2:1", "condition: BinaryOp op='<'",
                         "UnaryOp op='-'", "Identifier a"):
            self.assertIn(fragment, text)

    def test_parse_result_flags(self):
        self.assertFalse(parse("START STOP").has_errors)
        self.assertTrue(parse("START x = ; STOP").has_errors)
        self.assertIsInstance(parse("START STOP"), ParseResult)

    def test_main_ast_option(self):
        result = subprocess.run(
            [sys.executable, str(PROJECT_ROOT / "main.py"),
             str(PROJECT_ROOT / "examples" / "hello.pypp"), "--ast"],
            capture_output=True, text=True, encoding="utf-8",
            cwd=PROJECT_ROOT)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("AST ===", result.stdout)
        self.assertIn('Literal STRING "Hello, World!"', result.stdout)
        self.assertNotIn("TOKEN TYPE", result.stdout)

    def test_main_reports_syntax_errors(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.pypp"
            path.write_text("START\nINT x = 10\nPRINT(x);\nSTOP\n",
                            encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(PROJECT_ROOT / "main.py"), str(path)],
                capture_output=True, text=True, encoding="utf-8",
                cwd=PROJECT_ROOT)
        self.assertEqual(result.returncode, 1)
        self.assertIn("[Syntax Error] line 3, col 1: expected ';' or ','",
                      result.stdout)


if __name__ == "__main__":
    unittest.main()
