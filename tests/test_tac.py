"""Tests for three-address code generation (Phase 5).

Two kinds of checks:

* the *shape* of the generated TAC for small snippets (jumping code,
  loops, SWITCH, calls, arrays, renaming, triples);
* the *meaning* of the TAC: every example program is executed with the TAC
  interpreter and its output is compared with the output printed in the
  specification.

Run from the project root:

    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import List

from spec_examples import (PROJECT_ROOT, SPEC_PATH, spec_invalid_programs,
                           spec_valid_programs)
from pypp.semantic import check
from pypp.tac import (Const, TACProgram, Var, format_indirect_triples,
                      format_quadruples, format_tac, to_triples)
from pypp.tac_generator import generate_tac
from pypp.tac_interpreter import (InputReader, PyppRuntimeError,
                                  format_float, run_tac, wrap_int)


def compile_tac(source: str) -> TACProgram:
    result = check(source)
    assert not result.has_errors, [str(e) for e in
                                   result.parse.syntax_errors +
                                   (result.semantic.errors
                                    if result.semantic else [])]
    return generate_tac(result.parse.program)


def wrap(body: str, before: str = "") -> str:
    return f"{before}\nSTART\n{body}\nSTOP\n"


def main_code(source: str) -> List[str]:
    """Main-program TAC as a list of instruction strings."""
    return [str(i) for i in compile_tac(source).main.code]


def run(source: str, input_text: str = "") -> str:
    return run_tac(compile_tac(source), input_text)


# ---------------------------------------------------------------------------
# Shape of the generated code
# ---------------------------------------------------------------------------

class TestCodeShape(unittest.TestCase):
    def test_spec_for_loop_example(self):
        # The example of spec section 28.4 (plus the declaration of n).
        code = main_code(wrap(
            "INT n = 10;\nINT sum = 0;\n"
            "FOR (INT i = 1; i <= n; i += 1) {\n"
            "    IF (i % 2 == 0) { sum += i; }\n}\nPRINT(sum);"))
        self.assertEqual(code, [
            "n = 10", "sum = 0", "i = 1",
            "L1:", "if i > n goto L3",
            "t1 = i % 2", "if t1 != 0 goto L4",
            "t2 = sum + i", "sum = t2",
            "L4:",
            "L2:", "t3 = i + 1", "i = t3", "goto L1",
            "L3:", "print sum", "println"])

    def test_expression_temporaries(self):
        code = main_code(wrap("INT a = 1, b = 2, c = 3, x;\n"
                              "x = a + b * c;\nPRINT(x);"))
        self.assertEqual(code[4:7], ["t1 = b * c", "t2 = a + t1", "x = t2"])
        self.assertEqual(code[3], "x = 0")          # default value

    def test_short_circuit_and(self):
        code = main_code(wrap("INT a = 1, b = 2, x = 0; BOOL c = TRUE;\n"
                              "IF (a < b AND c) { x = 1; }\nPRINT(x);"))
        self.assertEqual(code[4:8], ["if a >= b goto L1", "ifFalse c goto L1",
                                     "x = 1", "L1:"])

    def test_short_circuit_or_and_not(self):
        code = main_code(wrap("INT a = 1, b = 2, x = 0; BOOL c = TRUE;\n"
                              "IF (a < b OR NOT c) { x = 1; }\nPRINT(x);"))
        self.assertEqual(code[4:9], ["if a < b goto L2", "if c goto L1",
                                     "L2:", "x = 1", "L1:"])

    def test_if_else_chain(self):
        code = main_code(wrap("INT m = 70;\nIF (m >= 85) { PRINT(1); } "
                              "ELSE IF (m >= 70) { PRINT(2); } "
                              "ELSE { PRINT(3); }"))
        self.assertEqual(code, [
            "m = 70", "if m < 85 goto L1", "print 1", "println", "goto L2",
            "L1:", "if m < 70 goto L3", "print 2", "println", "goto L4",
            "L3:", "print 3", "println", "L4:", "L2:"])

    def test_boolean_value_uses_jumping_code(self):
        code = main_code(wrap("INT a = 1; BOOL b = a > 0 AND a < 9;\n"
                              "PRINT(b);"))
        self.assertEqual(code[1:9], [
            "if a <= 0 goto L1", "if a >= 9 goto L1", "t1 = TRUE",
            "goto L2", "L1:", "t1 = FALSE", "L2:", "b = t1"])

    def test_relational_value(self):
        self.assertIn("t1 = a < 2", main_code(wrap(
            "INT a = 1; BOOL b = a < 2; PRINT(b);")))

    def test_while_and_do_while(self):
        code = main_code(wrap("INT n = 3;\nWHILE (n > 0) { n -= 1; }\n"
                              "DO { n += 1; } WHILE (n < 2);\nPRINT(n);"))
        self.assertEqual(code, [
            "n = 3", "L1:", "if n <= 0 goto L2", "t1 = n - 1", "n = t1",
            "goto L1", "L2:", "L3:", "t2 = n + 1", "n = t2", "L4:",
            "if n < 2 goto L3", "L5:", "print n", "println"])

    def test_break_and_continue_targets(self):
        code = main_code(wrap("FOR (INT i = 0; i < 9; i += 1) {\n"
                              "  IF (i == 2) { CONTINUE; }\n"
                              "  IF (i == 5) { BREAK; }\n  PRINT(i);\n}"))
        self.assertIn("goto L2", code)              # CONTINUE -> update
        self.assertIn("goto L3", code)              # BREAK -> exit
        self.assertEqual(code[code.index("L2:") + 1], "t1 = i + 1")

    def test_switch(self):
        code = main_code(wrap("INT d = 2;\nSWITCH (d) {\n"
                              "  CASE 1: { PRINT(1); }\n"
                              "  CASE 2: { PRINT(2); BREAK; }\n"
                              "  DEFAULT: { PRINT(0); }\n}"))
        self.assertEqual(code, [
            "d = 2", "t1 = d",
            "if t1 == 1 goto L2", "if t1 == 2 goto L3", "goto L4",
            "L2:", "print 1", "println", "goto L1",
            "L3:", "print 2", "println", "goto L1", "goto L1",
            "L4:", "print 0", "println", "L1:"])

    def test_function_call_and_return(self):
        program = compile_tac("FUNC INT add(INT a, INT b) { RETURN a + b; }\n"
                              "START PRINT(add(2, 3 * 4)); STOP")
        self.assertEqual([str(i) for i in program.function("add").code],
                         ["t1 = a + b", "return t1"])
        self.assertEqual([str(i) for i in program.main.code], [
            "t1 = 3 * 4", "param 2", "param t1", "t2 = call add, 2",
            "print t2", "println"])

    def test_void_function_gets_return(self):
        program = compile_tac("FUNC VOID hi() { PRINT(\"hi\"); }\n"
                              "START hi(); STOP")
        self.assertEqual([str(i) for i in program.function("hi").code],
                         ['print "hi"', "println", "return"])
        self.assertEqual([str(i) for i in program.main.code],
                         ["call hi, 0"])

    def test_arrays(self):
        code = main_code(wrap("INT a[3] = {7, 8};\nINT i = 1;\n"
                              "a[i + 1] = a[0] * 2;\na[i] += 5;\n"
                              "PRINT(a[2]);"))
        self.assertEqual(code[:3], ["a[0] = 7", "a[1] = 8", "a[2] = 0"])
        self.assertIn("t2 = a[0]", code)
        self.assertIn("a[t1] = t3", code)
        self.assertIn("t4 = a[i]", code)

    def test_input_into_array_element(self):
        code = main_code(wrap("INT m[2]; INPUT(m[1]); PRINT(m[1]);"))
        self.assertEqual(code[2:4], ["read t1", "m[1] = t1"])

    def test_conversions(self):
        code = main_code(wrap("INT i = 3; FLOAT f = i;\n"
                              "PRINT(INT(f), CHAR(65), INT('A'), INT(TRUE), "
                              "f + i);"))
        for expected in ("t1 = (float) i", "t2 = (int) f", "t3 = (char) 65",
                         "t4 = (int) 'A'", "t5 = (int) TRUE",
                         "t6 = (float) i", "t7 = f + t6"):
            self.assertIn(expected, code)

    def test_string_concat(self):
        self.assertIn('t1 = concat s, "!"',
                      main_code(wrap('STRING s = "a"; PRINT(s + "!");')))

    def test_shadowed_variables_get_unique_names(self):
        program = compile_tac("INT x = 1;\nSTART\nINT y = x;\n"
                              "IF (y > 0) { INT x = 2; PRINT(x); }\n"
                              "PRINT(x, y);\nSTOP")
        code = [str(i) for i in program.main.code]
        self.assertIn("x_1 = 2", code)
        self.assertIn("print x_1", code)
        self.assertIn("print x", code)
        self.assertIn("x_1", program.main.locals)

    def test_globals_initialised_at_start_of_main(self):
        program = compile_tac("INT g = 5;\nFLOAT h;\n"
                              "FUNC INT getG() { RETURN g; }\n"
                              "START PRINT(getG(), h); STOP")
        self.assertEqual([str(i) for i in program.main.code][:2],
                         ["g = 5", "h = 0.0"])
        self.assertEqual(set(program.globals), {"g", "h"})

    def test_every_example_produces_tac(self):
        for path in sorted((PROJECT_ROOT / "examples").glob("*.pypp")):
            with self.subTest(file=path.name):
                program = compile_tac(path.read_text(encoding="utf-8"))
                self.assertGreater(program.instruction_count(), 0)
                text = format_tac(program)
                self.assertIn("main:", text)


# ---------------------------------------------------------------------------
# Quadruples, triples, indirect triples
# ---------------------------------------------------------------------------

class TestRepresentations(unittest.TestCase):
    def test_quadruples(self):
        program = compile_tac(wrap("INT a = 1, b = 2, c = 3, x;\n"
                                   "x = a + b * c;\nPRINT(x);"))
        quads = [i.quad() for i in program.main.code]
        self.assertIn(("*", "b", "c", "t1"), quads)
        self.assertIn(("+", "a", "t1", "t2"), quads)
        self.assertIn(("=", "t2", "", "x"), quads)

    def test_triples(self):
        program = compile_tac(wrap("INT a = 1, b = 2, c = 3, x;\n"
                                   "x = a + b * c;\nPRINT(x);"))
        triples = [(t.op, t.arg1, t.arg2)
                   for t in to_triples(program.main)]
        start = triples.index(("*", "b", "c"))
        self.assertEqual(triples[start:start + 3], [
            ("*", "b", "c"), ("+", "a", f"({start})"),
            ("=", "x", f"({start + 1})")])

    def test_triple_jumps_point_to_triple_numbers(self):
        program = compile_tac(wrap("INT n = 2;\nWHILE (n > 0) { n -= 1; }"))
        triples = [(t.op, t.arg1, t.arg2) for t in to_triples(program.main)]
        # (0) = n 2 ; (1) if<= n 0 -> (5) ; (2) - n 1 ; (3) = n (2) ;
        # (4) goto (1)
        self.assertEqual(triples, [
            ("=", "n", "2"), ("if<=", "n", "0 -> (5)"), ("-", "n", "1"),
            ("=", "n", "(2)"), ("goto", "(1)", "")])

    def test_indirect_triples_and_quad_table_render(self):
        program = compile_tac(wrap("PRINT(1 + 2);"))
        text = format_indirect_triples(program)
        self.assertIn("stmt", text)
        self.assertIn("100   (0)", text)
        self.assertIn("result", format_quadruples(program))


# ---------------------------------------------------------------------------
# Meaning of the code: run it
# ---------------------------------------------------------------------------

def spec_expected_outputs():
    """``Output:`` blocks printed after programs in spec section 26."""
    text = SPEC_PATH.read_text(encoding="utf-8")
    section = text[text.index("## 26. Valid Example Programs"):
                   text.index("## 27. Invalid Programs")]
    outputs = {}
    parts = re.split(r"^### (26\.\d+) ", section, flags=re.MULTILINE)
    for number, body in zip(parts[1::2], parts[2::2]):
        match = re.search(r"^Output:\n```\n(.*?)```", body,
                          re.MULTILINE | re.DOTALL)
        if match:
            outputs[number] = match.group(1)
    return outputs


class TestExecution(unittest.TestCase):
    def programs(self):
        return {name.split()[0]: src
                for name, src in spec_valid_programs().items()}

    def test_outputs_printed_in_the_specification(self):
        expected = spec_expected_outputs()
        self.assertEqual(sorted(expected),
                         ["26.1", "26.2", "26.3", "26.5", "26.6", "26.8"])
        programs = self.programs()
        for number, output in expected.items():
            with self.subTest(program=number):
                self.assertEqual(run(programs[number]), output)

    def test_program_4_arithmetic(self):
        self.assertEqual(run(self.programs()["26.4"]), (
            "a + b = 22\na - b = 12\na * b = 85\na / b = 3\na % b = 2\n"
            "FLOAT(a) / b = 3.4\n2 + 3 * 4 = 14\n(2 + 3) * 4 = 20\n"
            "-a + b = -12\nArea = 19.6349375\nArea (truncated) = 19\n"
            "ASCII of 'A' = 65\n"))

    def test_program_7_loops(self):
        powers = "".join(f"power of two: {2 ** k}\n" for k in range(7))
        self.assertEqual(run(self.programs()["26.7"]), (
            "Sum of 1..10 = 55\nk = 10\nk = 5\nk = 0\n" + powers +
            "Digits: 5\nCount = 1\nCount = 2\nCount = 3\n"
            "odd: 1\nodd: 3\nodd: 5\nodd: 7\n"))

    def test_program_9_arrays(self):
        self.assertEqual(run(self.programs()["26.9"]), (
            "Total   = 396\nAverage = 79.2\nHighest = 95\n"
            "Updated scores[3] = 65\ntemps[0] = 36.6, temps[1] = 0.0\n"
            "Third vowel: i\n"))

    def test_program_10_matches_spec_sample_run(self):
        output = run(self.programs()["26.10"], "Bilal Ahmed\n20 1.75\n")
        self.assertEqual(output, (
            "Enter your name:\nEnter your age and height in metres:\n\n"
            "Hello Bilal Ahmed!\nNext year you will be 21 years old.\n"
            "Your height in cm is 175.0\n"))

    def test_program_11_student_results(self):
        output = run(self.programs()["26.11"],
                     "Sara Khan\n90\n80\n105\n70\n60\n40\n")
        self.assertEqual(output.count("Invalid! Enter marks between 0 and "
                                      "100:"), 1)
        for line in ("Student : Sara Khan", "Total   : 340 / 500",
                     "Average : 68.0", "Grade   : C",
                     "Passed  : 4 of 5 subjects", "Remark  : Satisfactory"):
            self.assertIn(line + "\n", output)

    def test_semantics_details(self):
        self.assertEqual(run(wrap("PRINT(-7 / 2, -7 % 3, 7.0 / 2, 1 / 3.0);")),
                         "-3-13.50.3333333333333333\n")
        self.assertEqual(run(wrap("INT big = 2147483647; big += 1; "
                                  "PRINT(big);")), "-2147483648\n")
        self.assertEqual(run(wrap("PRINT(INT(-3.9), INT(3.9), FLOAT(7));")),
                         "-337.0\n")
        self.assertEqual(run(wrap('STRING s = "ab"; s += "c"; '
                                  'PRINT(s, s == "abc", \'a\' < \'b\');')),
                         "abcTRUETRUE\n")
        self.assertEqual(run(wrap("PRINT();")), "\n")

    def test_short_circuit_skips_second_operand(self):
        source = ("INT calls = 0;\n"
                  "FUNC BOOL touch() { calls += 1; RETURN TRUE; }\n"
                  "START\nBOOL r = FALSE AND touch();\n"
                  "BOOL s = TRUE OR touch();\nBOOL u = TRUE AND touch();\n"
                  "PRINT(calls, r, s, u);\nSTOP")
        self.assertEqual(run(source), "1FALSETRUETRUE\n")

    def test_recursion_and_mutual_recursion(self):
        source = ("FUNC INT fib(INT n) { IF (n < 2) { RETURN n; } "
                  "RETURN fib(n - 1) + fib(n - 2); }\n"
                  "FUNC BOOL even(INT n) { IF (n == 0) { RETURN TRUE; } "
                  "RETURN odd(n - 1); }\n"
                  "FUNC BOOL odd(INT n) { IF (n == 0) { RETURN FALSE; } "
                  "RETURN even(n - 1); }\n"
                  "START PRINT(fib(15), even(10), odd(7)); STOP")
        self.assertEqual(run(source), "610TRUETRUE\n")

    def test_parameters_are_passed_by_value(self):
        source = ("FUNC VOID change(INT x) { x = 99; }\n"
                  "START INT v = 1; change(v); PRINT(v); STOP")
        self.assertEqual(run(source), "1\n")

    def test_shadowing_runs_correctly(self):
        source = ("INT x = 1;\nFUNC INT readX() { RETURN x; }\nSTART\n"
                  "IF (TRUE) { INT x = 2; PRINT(x, readX()); }\n"
                  "PRINT(x);\nSTOP")
        self.assertEqual(run(source), "21\n1\n")

    def test_switch_and_loops_run(self):
        source = wrap("FOR (INT i = 0; i < 4; i += 1) {\n"
                      "  SWITCH (i) {\n"
                      "    CASE 0: { PRINT(\"zero\"); }\n"
                      "    CASE 1: { CONTINUE; }\n"
                      "    CASE 3: { BREAK; }\n"
                      "    DEFAULT: { PRINT(\"other \", i); }\n"
                      "  }\n  PRINT(\"after \", i);\n}")
        self.assertEqual(run(source), "zero\nafter 0\nother 2\nafter 2\n"
                                      "after 3\n")


# ---------------------------------------------------------------------------
# Runtime errors and input
# ---------------------------------------------------------------------------

class TestRuntime(unittest.TestCase):
    def assertRuntimeError(self, source: str, fragment: str,
                           input_text: str = "", line: int = None):
        with self.assertRaises(PyppRuntimeError) as ctx:
            run(source, input_text)
        self.assertIn(fragment, str(ctx.exception))
        if line is not None:
            self.assertEqual(ctx.exception.line, line)

    def test_division_by_zero(self):
        self.assertRuntimeError(wrap("INT d = 0;\nPRINT(5 / d);"),
                                "division by zero", line=4)
        self.assertRuntimeError(wrap("INT d = 0;\nPRINT(5 % d);"),
                                "modulus by zero")

    def test_array_index_out_of_range(self):
        self.assertRuntimeError(wrap("INT a[3]; INT i = 3;\nPRINT(a[i]);"),
                                "array index 3 is out of range for 'a'",
                                line=4)

    def test_char_out_of_range(self):
        self.assertRuntimeError(wrap("INT n = 200; PRINT(CHAR(n));"),
                                "must be in 0..127")

    def test_invalid_and_missing_input(self):
        self.assertRuntimeError(wrap("INT a; INPUT(a); PRINT(a);"),
                                "invalid input for INT: 'abc'", "abc\n")
        self.assertRuntimeError(wrap("INT a; INPUT(a); PRINT(a);"),
                                "no more input")

    def test_infinite_loop_and_recursion_limits(self):
        from pypp.tac_interpreter import TACInterpreter
        program = compile_tac(wrap("WHILE (TRUE) { }"))
        with self.assertRaises(PyppRuntimeError) as ctx:
            TACInterpreter(program, max_steps=1000).run()
        self.assertIn("step limit", str(ctx.exception))
        self.assertRuntimeError(
            "FUNC INT f(INT n) { RETURN f(n + 1); }\nSTART PRINT(f(0)); STOP",
            "too many nested calls")

    def test_input_reader(self):
        reader = InputReader.from_text("42 3.5 x TRUE rest of line\n"
                                       "next line\n")
        self.assertEqual(reader.read("INT"), 42)
        self.assertEqual(reader.read("FLOAT"), 3.5)
        self.assertEqual(reader.read("CHAR"), "x")
        self.assertEqual(reader.read("BOOL"), True)
        self.assertEqual(reader.read("STRING"), "rest of line")
        self.assertEqual(reader.read("STRING"), "next line")
        self.assertEqual(InputReader.from_text("5\n").read("FLOAT"), 5.0)

    def test_value_helpers(self):
        self.assertEqual(wrap_int(2 ** 31), -2 ** 31)
        self.assertEqual(format_float(15.0), "15.0")
        self.assertEqual(format_float(1e20), "100000000000000000000.0")
        self.assertEqual(str(Const("it's", "CHAR")), "'it\\'s'")
        self.assertEqual(str(Var("t1", "INT", temp=True)), "t1")


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------

class TestMainScript(unittest.TestCase):
    def run_main(self, *args):
        return subprocess.run([sys.executable, str(PROJECT_ROOT / "main.py"),
                               *args], capture_output=True, text=True,
                              encoding="utf-8", cwd=PROJECT_ROOT)

    def test_tac_option(self):
        result = self.run_main(str(PROJECT_ROOT / "examples" /
                                   "08_functions.pypp"), "--tac")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Phase 5: Three-address code", result.stdout)
        self.assertIn("t2 = call factorial, 1", result.stdout)

    def test_run_with_input_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / "in.txt"
            data.write_text("Bilal Ahmed\n20 1.75\n", encoding="utf-8")
            result = self.run_main(str(PROJECT_ROOT / "examples" /
                                       "10_input_output.pypp"), "--run",
                                   "--input", str(data))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Hello Bilal Ahmed!", result.stdout)

    def test_run_reads_stdin(self):
        result = subprocess.run(
            [sys.executable, str(PROJECT_ROOT / "main.py"),
             str(PROJECT_ROOT / "examples" / "10_input_output.pypp"),
             "--run"], input="Ana\n30 1.6\n", capture_output=True,
            text=True, encoding="utf-8", cwd=PROJECT_ROOT)
        self.assertIn("Next year you will be 31 years old.", result.stdout)

    def test_runtime_error_exit_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "div.pypp"
            path.write_text(wrap("INT d = 0;\nPRINT(1 / d);"),
                            encoding="utf-8")
            result = self.run_main(str(path), "--run")
        self.assertEqual(result.returncode, 3)
        self.assertIn("[Runtime Error] line 4: division by zero",
                      result.stdout)

    def test_semantic_errors_prevent_tac_and_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.pypp"
            path.write_text(spec_invalid_programs()["M1"], encoding="utf-8")
            result = self.run_main(str(path), "--tac", "--run")
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("Three-address code", result.stdout)
        self.assertIn("was not run", result.stdout)


if __name__ == "__main__":
    unittest.main()
