"""Automated tests for semantic analysis (Phase 4) and the SDD demo.

Run from the project root:

    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import subprocess
import sys
import unittest
from typing import List

from spec_examples import (PROJECT_ROOT, spec_invalid_programs,
                           spec_valid_programs)
from pypp import ast_nodes as ast
from pypp.ast_printer import format_expr
from pypp.semantic import (FrontEndResult, SemanticResult, always_returns,
                           binary_result_type, check, fold_binary)


def wrap(body: str, before: str = "") -> str:
    return f"{before}\nSTART\n{body}\nSTOP\n"


class SemanticTestCase(unittest.TestCase):
    def analyse(self, source: str) -> SemanticResult:
        result = check(source)
        self.assertFalse(result.parse.has_errors,
                         [str(e) for e in result.parse.syntax_errors +
                          result.parse.lexical_errors])
        return result.semantic

    def ok(self, source: str) -> SemanticResult:
        result = self.analyse(source)
        self.assertEqual([str(e) for e in result.errors], [])
        return result

    def errors(self, source: str) -> List[str]:
        return [e.message for e in self.analyse(source).errors]

    def assertSemanticError(self, source: str, fragment: str,
                            count: int = None) -> None:
        messages = self.errors(source)
        self.assertTrue(any(fragment in m for m in messages),
                        f"expected error containing {fragment!r}, got "
                        f"{messages}")
        if count is not None:
            self.assertEqual(len(messages), count, messages)

    def warnings(self, source: str) -> List[str]:
        return [w.message for w in self.analyse(source).warnings]


# ---------------------------------------------------------------------------
# Programs from the specification
# ---------------------------------------------------------------------------

class TestSpecificationPrograms(SemanticTestCase):
    def test_valid_programs_have_no_errors_or_warnings(self):
        for name, source in spec_valid_programs().items():
            with self.subTest(program=name):
                result = self.ok(source)
                self.assertEqual([str(w) for w in result.warnings], [])

    # Every error that spec section 27.3 describes, in order.
    EXPECTED = {
        "M1": ["variable 'total' is not declared"],
        "M2": ["'x' is already declared in this scope (line 2)"],
        "M3": ["cannot convert STRING to INT",
               "cannot convert FLOAT to INT"],
        "M4": ["IF condition must be BOOL, found INT",
               "WHILE condition must be BOOL, found INT"],
        "M5": ["'add' expects 2 arguments but 1 given",
               "argument 2 of 'add': cannot convert STRING to INT"],
        "M6": ["return value of 'half': cannot convert FLOAT to INT",
               "VOID function 'hello' cannot return a value",
               "function 'sign' may not return a value on every path"],
        "M7": ["BREAK must be inside a loop or a SWITCH",
               "CONTINUE must be inside a loop"],
        "M8": ["cannot assign to constant 'LIMIT'",
               "cannot assign to constant 'LIMIT'"],
        "M9": ["SWITCH expression must be INT or CHAR, found FLOAT",
               "duplicate CASE label 1",
               "CASE label 'c' is CHAR but the SWITCH expression is INT"],
        "M10": ["too many initialisers for array 'a' (size 3, got 4)",
                "array size must be a positive integer (found 0)",
                "index 3 is out of range for array 'c'",
                "array index must be INT, found FLOAT",
                "array 'c' must be used with an index",
                "'e' is not an array"],
        "M11": ["operator '%' needs INT operands",
                "operator '+' cannot be applied to BOOL and INT",
                "operator '-' cannot be applied to STRING and STRING",
                "cannot compare STRING values"],
        "M12": ["FOR condition must be BOOL, found INT",
                "initialiser of 'k': cannot convert FLOAT to INT",
                "'j' is not declared"],
        "M13": ["function 'print' is not declared"],
        "M14": ["'secret' is not declared"],
        "M15": ["division by the constant zero"],
    }

    def test_semantic_error_examples(self):
        programs = spec_invalid_programs()
        for label, fragments in self.EXPECTED.items():
            with self.subTest(example=label):
                messages = self.errors(programs[label])
                self.assertEqual(len(messages), len(fragments), messages)
                for message, fragment in zip(messages, fragments):
                    self.assertIn(fragment, message)

    def test_m13_also_warns_about_lowercase_keyword(self):
        result = check(spec_invalid_programs()["M13"])
        self.assertTrue(any("looks like keyword 'PRINT'" in w.message
                            for w in result.warnings))

    def test_error_positions(self):
        result = self.analyse(spec_invalid_programs()["M10"])
        self.assertEqual([(e.line, e.column) for e in result.errors][:3],
                         [(2, 9), (3, 9), (5, 7)])
        self.assertTrue(str(result.errors[0]).startswith(
            "[Semantic Error] line 2, col 9:"))


# ---------------------------------------------------------------------------
# Scopes and the symbol table (spec 18)
# ---------------------------------------------------------------------------

class TestScopes(SemanticTestCase):
    def test_block_scope_ends(self):
        self.assertSemanticError(
            wrap("IF (TRUE) { INT inner = 1; PRINT(inner); }\n"
                 "PRINT(inner);"), "'inner' is not declared", count=1)

    def test_declare_before_use(self):
        self.assertSemanticError(wrap("PRINT(x);\nINT x = 1;"),
                                 "'x' is not declared")

    def test_shadowing_is_a_warning(self):
        warnings = self.warnings(wrap(
            "INT x = 1;\nIF (x > 0) { INT x = 2; PRINT(x); }\nPRINT(x);"))
        self.assertTrue(any("'x' shadows the declaration at line 3" in w
                            for w in warnings), warnings)

    def test_same_name_in_sibling_scopes_is_fine(self):
        self.ok(wrap("FOR (INT i = 0; i < 2; i += 1) { PRINT(i); }\n"
                     "FOR (INT i = 0; i < 2; i += 1) { PRINT(i); }"))

    def test_for_header_variable_conflicts_with_body_declaration(self):
        self.assertSemanticError(
            wrap("FOR (INT i = 0; i < 2; i += 1) { INT i = 5; PRINT(i); }"),
            "'i' is already declared in this scope")

    def test_parameter_and_body_share_scope(self):
        self.assertSemanticError(
            "FUNC INT f(INT x) { INT x = 1; RETURN x; }\nSTART STOP",
            "'x' is already declared in this scope")

    def test_duplicate_parameters(self):
        self.assertSemanticError(
            "FUNC INT f(INT a, INT a) { RETURN a; }\nSTART STOP",
            "parameter 'a' is declared twice")

    def test_globals_visible_after_declaration_only(self):
        self.ok("INT g = 5;\nFUNC INT getG() { RETURN g; }\n"
                "START PRINT(getG()); STOP")
        self.assertSemanticError(
            "FUNC INT getG() { RETURN g; }\nINT g = 5;\n"
            "START PRINT(getG(), g); STOP", "'g' is not declared")

    def test_main_variables_invisible_in_functions(self):
        self.assertSemanticError(spec_invalid_programs()["M14"],
                                 "'secret' is not declared")

    def test_forward_calls_and_mutual_recursion(self):
        self.ok("FUNC BOOL isEven(INT n) { IF (n == 0) { RETURN TRUE; } "
                "RETURN isOdd(n - 1); }\n"
                "FUNC BOOL isOdd(INT n) { IF (n == 0) { RETURN FALSE; } "
                "RETURN isEven(n - 1); }\n"
                "START PRINT(isEven(10)); STOP")

    def test_function_and_global_share_namespace(self):
        self.assertSemanticError(
            "INT total = 0;\nFUNC INT total() { RETURN 1; }\nSTART STOP",
            "already declared as a function")

    def test_duplicate_function(self):
        self.assertSemanticError(
            "FUNC INT f() { RETURN 1; }\nFUNC INT f() { RETURN 2; }\n"
            "START PRINT(f()); STOP", "function 'f' is already declared")

    def test_symbol_table_contents_and_offsets(self):
        result = self.ok("CONST INT N = 3;\nINT data[3];\n"
                         "FUNC FLOAT avg(INT a, FLOAT b) { RETURN a + b; }\n"
                         "START\nCHAR c = 'x';\nFLOAT f = avg(N, 1.5);\n"
                         "data[0] = 1; PRINT(c, f, data[0]);\nSTOP")
        table = result.symbols
        g = table.global_scope.symbols
        self.assertEqual((g["N"].kind, g["N"].const_value), ("const", 3))
        self.assertEqual((g["data"].kind, g["data"].array_size,
                          g["data"].offset, g["data"].size),
                         ("array", 3, 4, 12))
        self.assertEqual(g["avg"].describe_type(), "FLOAT(INT, FLOAT)")
        func = next(s for s in table.all_scopes if s.name == "function avg")
        self.assertEqual([(p.name, p.offset) for p in func.symbols.values()],
                         [("a", 0), ("b", 4)])
        main = next(s for s in table.all_scopes if s.name == "main")
        self.assertEqual([(s.name, s.offset) for s in main.symbols.values()],
                         [("c", 0), ("f", 1)])
        self.assertEqual(table.frame_size("global"), 16)
        text = table.format()
        self.assertIn("Scope 'function avg'", text)
        self.assertIn("INT[3]", text)


# ---------------------------------------------------------------------------
# Types (spec 19)
# ---------------------------------------------------------------------------

class TestTypes(SemanticTestCase):
    def expr_type(self, expr: str, decls: str = "") -> str:
        result = self.ok(wrap(f"{decls}\nPRINT({expr});"))
        return result.program.main[-1].args[0].inferred_type

    def test_expression_types(self):
        decls = ("INT i = 1; FLOAT f = 2.0; CHAR c = 'a'; STRING s = \"x\"; "
                 "BOOL b = TRUE;")
        cases = {
            "i + i": "INT", "i / i": "INT", "i + f": "FLOAT", "f * i": "FLOAT",
            "i % 2": "INT", "-f": "FLOAT", "s + s": "STRING",
            "i < f": "BOOL", "c >= 'a'": "BOOL", "s == s": "BOOL",
            "b != FALSE": "BOOL", "i == f": "BOOL", "NOT b AND b": "BOOL",
            "INT(f)": "INT", "FLOAT(i)": "FLOAT", "CHAR(65)": "CHAR",
            "INT(c)": "INT", "INT(b)": "INT",
        }
        for expr, expected in cases.items():
            with self.subTest(expr=expr):
                self.assertEqual(self.expr_type(expr, decls), expected)

    def test_invalid_operators(self):
        decls = ("INT i = 1; FLOAT f = 2.0; CHAR c = 'a'; STRING s = \"x\"; "
                 "BOOL b = TRUE;")
        cases = {
            "s + i": "cannot be applied to STRING and INT",
            "f % 2": "needs INT operands",
            "c + c": "cannot be applied to CHAR and CHAR",
            "b AND i": "needs BOOL operands",
            "NOT i": "NOT needs a BOOL operand",
            "-b": "unary '-' needs an INT or FLOAT operand",
            "c < i": "cannot be applied",
            "s == i": "cannot compare STRING with INT",
            "b < b": "cannot be applied",
        }
        for expr, fragment in cases.items():
            with self.subTest(expr=expr):
                self.assertSemanticError(wrap(f"{decls}\nPRINT({expr});"),
                                         fragment)

    def test_invalid_casts(self):
        for cast in ('INT("12")', "CHAR(2.5)", "FLOAT('a')", "CHAR(TRUE)"):
            with self.subTest(cast=cast):
                self.assertSemanticError(wrap(f"PRINT({cast});"),
                                         "invalid cast")

    def test_errors_do_not_cascade(self):
        # One undeclared name inside a big expression -> exactly one error.
        self.assertSemanticError(wrap("INT x = (y + 1) * 2 - 3;"),
                                 "'y' is not declared", count=1)

    def test_assignment_compatibility(self):
        self.ok(wrap("FLOAT f = 1; f = 2; PRINT(f);"))
        self.assertSemanticError(wrap("INT i = 1.5;"),
                                 "use INT(...) to convert explicitly")
        self.assertSemanticError(wrap("CHAR c = \"a\";"),
                                 "cannot convert STRING to CHAR")
        self.assertSemanticError(wrap("BOOL b = 1;"),
                                 "cannot convert INT to BOOL")

    def test_compound_assignment(self):
        self.ok(wrap("FLOAT f = 1.0; f += 1; STRING s = \"a\"; s += \"b\"; "
                     "INT i = 5; i %= 2; PRINT(f, s, i);"))
        self.assertSemanticError(wrap("INT i = 1; i += 1.5; PRINT(i);"),
                                 "produces FLOAT, which cannot be stored in "
                                 "INT")
        self.assertSemanticError(wrap("BOOL b = TRUE; b += 1; PRINT(b);"),
                                 "cannot be applied to BOOL and INT")
        self.assertSemanticError(wrap("STRING s = \"a\"; s -= \"b\"; PRINT(s);"),
                                 "cannot be applied to STRING and STRING")

    def test_int_to_float_nodes_are_inserted(self):
        result = self.ok(
            "FUNC FLOAT half(FLOAT x) { RETURN x / 2; }\n"
            "FUNC FLOAT one() { RETURN 1; }\n"
            "START\nINT i = 3;\nFLOAT f = i;\nFLOAT g = i + 0.5;\n"
            "FLOAT arr[2] = {1, 2.5};\nf += i;\n"
            "PRINT(half(i), one(), i < 2.5, f, g, arr[0]);\nSTOP")
        half, one = result.program.declarations
        self.assertEqual(format_expr(half.body.statements[0].value),
                         "(x / IntToFloat(2))")
        self.assertIsInstance(one.body.statements[0].value, ast.IntToFloat)
        main = result.program.main
        self.assertEqual(format_expr(main[1].declarators[0].init),
                         "IntToFloat(i)")
        self.assertEqual(format_expr(main[2].declarators[0].init),
                         "(IntToFloat(i) + 0.5)")
        self.assertEqual([format_expr(e) for e in
                          main[3].declarators[0].array_init],
                         ["IntToFloat(1)", "2.5"])
        self.assertEqual(format_expr(main[4].value), "IntToFloat(i)")
        args = main[5].args
        self.assertEqual(format_expr(args[0]), "half(IntToFloat(i))")
        self.assertEqual(format_expr(args[2]), "(IntToFloat(i) < 2.5)")
        self.assertEqual(args[0].args[0].inferred_type, "FLOAT")

    def test_type_rule_helpers(self):
        self.assertEqual(binary_result_type("+", "INT", "FLOAT"), "FLOAT")
        self.assertIsNone(binary_result_type("%", "FLOAT", "INT"))
        self.assertEqual(fold_binary("/", -7, 2), -3)   # truncation
        self.assertEqual(fold_binary("%", -7, 3), -1)   # sign of left
        self.assertIsNone(fold_binary("/", 1, 0))


# ---------------------------------------------------------------------------
# Statements, functions, control flow
# ---------------------------------------------------------------------------

class TestStatements(SemanticTestCase):
    def test_conditions_must_be_bool(self):
        for stmt in ("IF (1) { }", "WHILE (\"s\") { BREAK; }",
                     "DO { } WHILE (2.5);",
                     "FOR (INT i = 0; i; i += 1) { }"):
            with self.subTest(stmt=stmt):
                self.assertSemanticError(wrap(stmt), "must be BOOL")

    def test_break_and_continue_placement(self):
        self.ok(wrap("WHILE (TRUE) { SWITCH (1) { CASE 1: { BREAK; } } "
                     "BREAK; }"))
        self.ok(wrap("FOR (;;) { SWITCH (1) { CASE 1: { CONTINUE; } } }"))
        self.assertSemanticError(wrap("SWITCH (1) { CASE 1: { CONTINUE; } }"),
                                 "CONTINUE must be inside a loop")
        self.ok(wrap("SWITCH (1) { CASE 1: { BREAK; } }"))

    def test_switch_rules(self):
        self.ok(wrap("CHAR c = 'a'; SWITCH (c) { CASE 'a': { } "
                     "CASE 'b': { } DEFAULT: { } }"))
        self.ok(wrap("SWITCH (-1) { CASE -1: { } CASE 1: { } }"))
        self.assertSemanticError(
            wrap("SWITCH (\"x\") { CASE 1: { } }"),
            "SWITCH expression must be INT or CHAR", count=1)
        self.assertIn("empty SWITCH statement",
                      self.warnings(wrap("SWITCH (1) { }")))

    def test_return_rules(self):
        self.assertSemanticError(wrap("RETURN;"),
                                 "RETURN is not allowed in the main program")
        self.assertSemanticError(
            "FUNC INT f() { RETURN; }\nSTART PRINT(f()); STOP",
            "must return a INT value")
        self.ok("FUNC VOID f() { RETURN; }\nFUNC VOID g() { }\n"
                "START f(); g(); STOP")

    def test_missing_return_analysis(self):
        good = [
            "IF (n > 0) { RETURN 1; } ELSE { RETURN 2; }",
            "IF (n > 0) { RETURN 1; } ELSE IF (n < 0) { RETURN 2; } "
            "ELSE { RETURN 0; }",
            "SWITCH (n) { CASE 1: { RETURN 1; } DEFAULT: { RETURN 0; } }",
            "{ RETURN n; }",
        ]
        bad = [
            "IF (n > 0) { RETURN 1; }",
            "WHILE (TRUE) { RETURN 1; }",
            "SWITCH (n) { CASE 1: { RETURN 1; } }",
            "IF (n > 0) { RETURN 1; } ELSE IF (n < 0) { RETURN 2; }",
            "PRINT(n);",
        ]
        for body in good:
            with self.subTest(body=body):
                self.ok(f"FUNC INT f(INT n) {{ {body} }}\n"
                        f"START PRINT(f(1)); STOP")
        for body in bad:
            with self.subTest(body=body):
                self.assertSemanticError(
                    f"FUNC INT f(INT n) {{ {body} }}\nSTART PRINT(f(1)); STOP",
                    "may not return a value on every path")
        self.assertFalse(always_returns([]))

    def test_calls(self):
        decls = ("FUNC INT add(INT a, INT b) { RETURN a + b; }\n"
                 "FUNC VOID show() { }\nINT notFunc = 1;\n")
        self.ok(wrap("PRINT(add(1, 2)); show(); add(3, 4); "
                     "PRINT(notFunc);", decls))
        self.assertSemanticError(wrap("INT x = show(); PRINT(x);", decls),
                                 "VOID function 'show' does not return a "
                                 "value")
        self.assertSemanticError(wrap("PRINT(show());", decls),
                                 "VOID function 'show'")
        self.assertSemanticError(wrap("notFunc();", decls),
                                 "'notFunc' is not a function")
        self.assertSemanticError(wrap("PRINT(add);", decls),
                                 "'add' is a function")
        self.assertSemanticError(wrap("add = 1;", decls),
                                 "'add' is a function, not a variable")
        self.assertSemanticError(wrap("PRINT(add(1, 2, 3));", decls),
                                 "expects 2 arguments but 3 given")

    def test_input_targets(self):
        self.ok(wrap("INT a; FLOAT m[3]; INPUT(a, m[1]); PRINT(a, m[1]);"))
        self.assertSemanticError(wrap("INT m[3]; INPUT(m); PRINT(m[0]);"),
                                 "cannot use the whole array 'm' in INPUT")
        self.assertSemanticError(wrap("INPUT(q);"),
                                 "variable 'q' is not declared")

    def test_arrays(self):
        self.ok(wrap("CONST INT LAST = 2; INT a[3]; a[LAST] = 1; "
                     "PRINT(a[LAST]);"))
        self.assertSemanticError(
            wrap("CONST INT N = 3; INT a[3]; a[N] = 1; PRINT(a[0]);"),
            "index 3 is out of range")
        self.assertSemanticError(wrap("INT a[3]; a[-1] = 1; PRINT(a[0]);"),
                                 "index -1 is out of range")
        self.assertSemanticError(wrap("INT a[3]; INT b[3]; a = b;"),
                                 "cannot use the whole array 'a'")
        self.assertSemanticError(
            wrap("INT a[2] = {1, \"two\"}; PRINT(a[0]);"),
            "element 1 of array 'a': cannot convert STRING to INT")

    def test_division_by_constant_zero(self):
        self.assertSemanticError(wrap("CONST INT Z = 0; PRINT(5 / Z);"),
                                 "division by the constant zero")
        self.assertSemanticError(wrap("PRINT(5 % (3 - 3));"),
                                 "modulus by the constant zero")
        self.assertSemanticError(wrap("INT x = 4; x /= 0; PRINT(x);"),
                                 "division by the constant zero")
        self.ok(wrap("INT d = 0; PRINT(5 / d);"))   # runtime, not compile time

    def test_unused_variable_warning(self):
        warnings = self.warnings(wrap("INT unusedVar = 1;"))
        self.assertIn("'unusedVar' is declared but never used", warnings)
        self.assertEqual(self.warnings(wrap("INT x = 1; x += 1;")), [])

    def test_error_limit(self):
        source = wrap("\n".join(f"PRINT(undefined{i});" for i in range(40)))
        result = self.analyse(source)
        self.assertEqual(len(result.errors), 26)
        self.assertIn("too many errors", result.errors[-1].message)

    def test_semantic_analysis_skipped_after_syntax_errors(self):
        result = check(wrap("x = ;"))
        self.assertIsInstance(result, FrontEndResult)
        self.assertIsNone(result.semantic)
        self.assertTrue(result.has_errors)


# ---------------------------------------------------------------------------
# Command line and SDD demo
# ---------------------------------------------------------------------------

class TestOutput(unittest.TestCase):
    def run_main(self, *args):
        return subprocess.run([sys.executable, str(PROJECT_ROOT / "main.py"),
                               *args], capture_output=True, text=True,
                              encoding="utf-8", cwd=PROJECT_ROOT)

    def test_symbols_option(self):
        result = self.run_main(str(PROJECT_ROOT / "examples" /
                                   "08_functions.pypp"), "--symbols")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Phase 4: Symbol table", result.stdout)
        self.assertIn("FLOAT(FLOAT, FLOAT)", result.stdout)
        self.assertIn("0 semantic error(s)", result.stdout)

    def test_typed_ast(self):
        result = self.run_main(str(PROJECT_ROOT / "examples" /
                                   "04_arithmetic.pypp"), "--ast")
        self.assertIn("Phase 4: Typed AST", result.stdout)
        self.assertIn("IntToFloat : FLOAT", result.stdout)

    def test_semantic_errors_exit_code(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.pypp"
            path.write_text(spec_invalid_programs()["M1"], encoding="utf-8")
            result = self.run_main(str(path))
        self.assertEqual(result.returncode, 1)
        self.assertIn("[Semantic Error] line 2, col 5: variable 'total' is "
                      "not declared", result.stdout)


class TestSddDemo(unittest.TestCase):
    def test_s_attributed_evaluation(self):
        from parser_study.sdd_demo import s_attributed_eval
        tree, trace = s_attributed_eval("(2 + 3) * 4 - 7 / 2.0")
        self.assertEqual(tree.attrs, {"type": "FLOAT", "val": 16.5})
        tree, _ = s_attributed_eval("7 / 2")
        self.assertEqual(tree.attrs, {"type": "INT", "val": 3})
        self.assertTrue(any(step.startswith("reduce E -> E + T")
                            for step in s_attributed_eval("1 + 2")[1]))

    def test_l_attributed_declaration(self):
        from parser_study.sdd_demo import l_attributed_declaration
        tree, trace, symbols = l_attributed_declaration("CHAR x, y")
        self.assertEqual(symbols, {"x": "CHAR", "y": "CHAR"})
        self.assertEqual(trace[0], "T.type = CHAR            (synthesized)")
        self.assertEqual(tree.children[1].attrs, {"in": "CHAR"})

    def test_l_attributed_left_associativity(self):
        from parser_study.sdd_demo import l_attributed_tail
        self.assertEqual(l_attributed_tail("a - b - c")[0], "((a - b) - c)")
        self.assertEqual(l_attributed_tail("a + b - c + d")[0],
                         "(((a + b) - c) + d)")

    def test_demo_script(self):
        result = subprocess.run(
            [sys.executable, str(PROJECT_ROOT / "parser_study" /
                                 "sdd_demo.py")],
            capture_output=True, text=True, encoding="utf-8",
            cwd=PROJECT_ROOT)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Result: 16.5 (FLOAT)", result.stdout)
        self.assertIn("Result tree: ((a - b) - c)", result.stdout)


if __name__ == "__main__":
    unittest.main()
