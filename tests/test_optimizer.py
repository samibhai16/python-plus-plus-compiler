"""Tests for basic blocks, DAGs and the optimizer (Phase 6).

The most important property of an optimizer is that it does not change
what a program does.  Besides checking each optimization on small
examples, these tests run the example programs and several hundred
randomly generated programs before and after optimization and require
identical output (and identical runtime errors).

Run from the project root:

    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import random
import subprocess
import sys
import unittest
from typing import List, Tuple

from spec_examples import PROJECT_ROOT, spec_valid_programs
from pypp.flowgraph import (build_blocks, build_dag, dominators, find_leaders,
                            format_dag, natural_loops)
from pypp.optimizer import optimize
from pypp.semantic import check
from pypp.tac import TACProgram
from pypp.tac_generator import generate_tac
from pypp.tac_interpreter import PyppRuntimeError, TACInterpreter


def compile_tac(source: str) -> TACProgram:
    result = check(source)
    assert not result.has_errors, (
        [str(e) for e in result.parse.syntax_errors + result.parse.
         lexical_errors] + [str(e) for e in (result.semantic.errors
                                             if result.semantic else [])])
    return generate_tac(result.parse.program)


def wrap(body: str, before: str = "") -> str:
    return f"{before}\nSTART\n{body}\nSTOP\n"


def optimized_main(source: str) -> List[str]:
    return [str(i) for i in optimize(compile_tac(source)).program.main.code]


def execute(program: TACProgram, input_text: str = "") -> Tuple[str, str]:
    """(output, runtime error or '')."""
    interpreter = TACInterpreter(program, input_text, max_steps=200_000)
    try:
        return interpreter.run(), ""
    except PyppRuntimeError as error:
        return "".join(interpreter._output), str(error)


# ---------------------------------------------------------------------------
# Basic blocks, flow graph, DAG
# ---------------------------------------------------------------------------

class TestFlowGraph(unittest.TestCase):
    SOURCE = wrap("INT i = 0, s = 0;\n"
                  "WHILE (i < 3) {\n  IF (i % 2 == 0) { s += i; }\n"
                  "  i += 1;\n}\nPRINT(s);")

    def test_leaders_and_blocks(self):
        code = compile_tac(self.SOURCE).main.code
        leaders = find_leaders(code)
        self.assertEqual(leaders[0], 0)
        for i in leaders[1:]:
            previous = code[i - 1]
            self.assertTrue(code[i].op == "label" or previous.op in
                            ("goto", "ifrel", "iftrue", "iffalse"))
        blocks = build_blocks(code)
        self.assertEqual(sum(len(b.instrs) for b in blocks), len(code))
        # every jump target is the first instruction of some block
        targets = {i.result for i in code if i.op in ("goto", "ifrel")}
        firsts = {lab for b in blocks for lab in b.labels}
        self.assertTrue(targets <= firsts)

    def test_edges_dominators_and_loop(self):
        blocks = build_blocks(compile_tac(self.SOURCE).main.code)
        for b in blocks:
            for s in b.succ:
                self.assertIn(b.index, blocks[s].pred)
        dom = dominators(blocks)
        self.assertTrue(all(0 in d for d in dom.values()))
        loops = natural_loops(blocks)
        self.assertEqual(len(loops), 1)
        header, body = loops[0]
        self.assertIn("L1", blocks[header].labels)
        self.assertGreaterEqual(len(body), 3)

    def test_dag_shares_common_subexpression(self):
        code = compile_tac(wrap("INT a = 1, b = 2, x, y;\n"
                                "x = a * b + 1;\ny = a * b - 1;\n"
                                "PRINT(x, y);")).main.code
        dag = build_dag(code)
        mul = [n for n in dag.nodes if n.label == "*"]
        self.assertEqual(len(mul), 1)            # a*b computed once
        self.assertIn(mul[0], dag.shared)
        text = "\n".join(format_dag(dag))
        self.assertIn("* (n0, n1)   [t1, t3]", text)   # one node, two temps
        self.assertIn("shared (common sub-expressions)", text)

    def test_dag_identifier_moves_to_latest_value(self):
        code = compile_tac(wrap("INT x = 1;\nx = x + 1;\nPRINT(x);")).main.code
        dag = build_dag(code)
        holders = [n for n in dag.nodes if "x" in n.ids]
        self.assertEqual(len(holders), 1)
        self.assertEqual(holders[0].label, "+")


# ---------------------------------------------------------------------------
# Individual optimizations
# ---------------------------------------------------------------------------

class TestOptimizations(unittest.TestCase):
    def counts(self, source: str):
        return optimize(compile_tac(source)).report.counts

    def test_constant_folding(self):
        self.assertEqual(optimized_main(wrap("PRINT(2 * 3 + 4, 7 / 2, "
                                             "\"a\" + \"b\", 1 < 2);")),
                         ["print 10", "print 3", 'print "ab"', "print TRUE",
                          "println"])

    def test_constant_propagation_and_dead_code(self):
        self.assertEqual(optimized_main(wrap("INT a = 5;\nINT b = a + 1;\n"
                                             "PRINT(b);")),
                         ["print 6", "println"])

    def test_int_to_float_constant_is_folded(self):
        self.assertEqual(optimized_main(wrap("FLOAT f = 1;\nPRINT(f / 2);")),
                         ["print 0.5", "println"])

    def test_copy_coalescing(self):
        code = optimized_main(wrap("INT n; INPUT(n); INT s = 0;\n"
                                   "FOR (INT i = 0; i < n; i += 1) "
                                   "{ s += i; }\nPRINT(s);"))
        self.assertIn("s = s + i", code)
        self.assertIn("i = i + 1", code)

    def test_common_subexpression_elimination(self):
        code = optimized_main(wrap("INT a, b; INPUT(a, b);\n"
                                   "INT x = a * b + a * b;\nPRINT(x);"))
        self.assertEqual(sum("a * b" in line for line in code), 1)
        self.assertTrue(self.counts(wrap(
            "INT a, b; INPUT(a, b); PRINT(a * b + a * b);"))[
                "common subexpression elimination"] >= 1)

    def test_cse_respects_redefinition(self):
        code = optimized_main(wrap("INT a, b; INPUT(a, b);\n"
                                   "INT x = a * b;\na = a + 1;\n"
                                   "INT y = a * b;\nPRINT(x, y);"))
        self.assertEqual(sum("* b" in line for line in code), 2)

    def test_algebraic_simplification_and_strength_reduction(self):
        code = optimized_main(wrap("INT a; INPUT(a);\n"
                                   "PRINT(a + 0, a * 1, a / 1, a - 0, a * 2,"
                                   " a - a, a * 0);"))
        self.assertEqual(code, ["read a", "print a", "print a", "print a",
                                "print a", "t5 = a + a", "print t5",
                                "print 0", "print 0", "println"])

    def test_unreachable_code(self):
        code = optimized_main(wrap("IF (FALSE) { PRINT(\"never\"); }\n"
                                   "WHILE (FALSE) { PRINT(\"no\"); }\n"
                                   "PRINT(\"yes\");"))
        self.assertEqual(code, ['print "yes"', "println"])
        program = optimize(compile_tac(
            "FUNC VOID f() { RETURN; PRINT(\"after\"); }\n"
            "START f(); STOP")).program
        self.assertEqual([str(i) for i in program.function("f").code],
                         ["return"])

    def test_dead_assignments(self):
        code = optimized_main(wrap("INT a; INPUT(a);\nINT unused = a * 3;\n"
                                   "INT b = a + 1;\nb = a + 2;\nPRINT(b);"))
        self.assertNotIn("unused", " ".join(code))
        self.assertEqual(sum(line.startswith("b =") or "a + 1" in line
                             for line in code), 1)

    def test_jump_optimization(self):
        code = optimized_main(wrap("INT a; INPUT(a);\n"
                                   "IF (a > 0) { PRINT(1); } ELSE "
                                   "{ PRINT(2); }"))
        for n, line in enumerate(code[:-1]):
            if line.startswith("goto "):
                self.assertNotEqual(code[n + 1], line[5:] + ":")
        labels = {line[:-1] for line in code if line.endswith(":")}
        targets = {line.split()[-1] for line in code if "goto" in line}
        self.assertEqual(labels, targets)       # no unused labels

    def test_loop_invariant_code_motion(self):
        source = wrap("INT n; INPUT(n);\nINT i = 0, s = 0;\n"
                      "WHILE (i < n * 3) {\n  s += n * 5;\n  i += 1;\n}\n"
                      "PRINT(s);")
        code = optimized_main(source)
        loop_start = code.index("L1:")
        before = code[:loop_start]
        self.assertTrue(any("n * 3" in line for line in before), code)
        self.assertTrue(any("n * 5" in line for line in before), code)
        self.assertFalse(any("n *" in line for line in code[loop_start:]))
        self.assertEqual(self.counts(source)["loop-invariant code motion"], 2)
        for value in ("0", "4"):
            self.assertEqual(execute(optimize(compile_tac(source)).program,
                                     value),
                             execute(compile_tac(source), value))

    def test_induction_variable_strength_reduction(self):
        source = wrap("INT n; INPUT(n);\n"
                      "FOR (INT i = 0; i < n; i += 1) "
                      "{ PRINT(i * 4, \" \", i * 3); }\n"
                      "INT j = 10;\n"
                      "WHILE (j > 0) { PRINT(j * 5); j -= 3; }")
        code = optimized_main(source)
        loop_body = code[code.index("L1:"):]
        self.assertFalse(any(" * " in line for line in loop_body), code)
        self.assertIn("t1 = t1 + 4", code)       # i += 1  ->  t1 += 4
        self.assertIn("t4 = t4 - 15", code)      # j -= 3  ->  t4 -= 15
        self.assertEqual(self.counts(source)["strength reduction"], 3)
        tac = compile_tac(source)
        optimized = optimize(tac).program
        for data in ("0", "1", "6", "-2"):
            self.assertEqual(execute(optimized, data), execute(tac, data))

    def test_no_reduction_of_global_changed_by_call(self):
        source = ("INT g = 0;\nFUNC VOID touch() { g += 100; }\n"
                  "START\nWHILE (g < 300) { PRINT(g * 3); touch(); "
                  "g += 1; }\nSTOP")
        code = [str(i) for i in optimize(compile_tac(source)).program
                .main.code]
        self.assertTrue(any("g * 3" in line for line in code), code)
        self.assertEqual(execute(optimize(compile_tac(source)).program),
                         execute(compile_tac(source)))

    def test_variant_computation_is_not_hoisted(self):
        code = optimized_main(wrap("INT n; INPUT(n);\n"
                                   "FOR (INT i = 0; i < 3; i += 1) "
                                   "{ PRINT(i * n); }"))
        loop_start = code.index(next(c for c in code if c.endswith(":")))
        self.assertTrue(any("i * n" in line
                            for line in code[loop_start:]))

    def test_runtime_errors_are_preserved(self):
        for body in ("INT z = 0;\nINT q = 5 / z;\nPRINT(1);",
                     "INT z = 0;\nPRINT(5 % z);",
                     "INT a[2]; INT i = 7;\nINT dead = a[i];\nPRINT(1);",
                     "INT big = 300;\nCHAR c = CHAR(big);\nPRINT(1);",
                     "INT z = 0; FOR (INT i = 0; i < 2; i += 1) "
                     "{ PRINT(10 / z); }"):
            with self.subTest(body=body):
                source = wrap(body)
                original = execute(compile_tac(source))
                self.assertTrue(original[1], "expected a runtime error")
                self.assertEqual(execute(optimize(
                    compile_tac(source)).program), original)

    def test_calls_kill_facts_about_globals(self):
        source = ("INT g = 1;\nFUNC VOID bump() { g += 10; }\n"
                  "START\nINT a = g;\nbump();\nINT b = g;\n"
                  "PRINT(a, \" \", b);\nSTOP")
        self.assertEqual(execute(optimize(compile_tac(source)).program),
                         ("1 11\n", ""))

    def test_array_store_kills_loads(self):
        source = wrap("INT a[3] = {1, 2, 3};\nINT x = a[1];\na[1] = 9;\n"
                      "INT y = a[1];\nPRINT(x, y);")
        self.assertEqual(execute(optimize(compile_tac(source)).program),
                         ("29\n", ""))     # x = old a[1] = 2, y = 9

    def test_report(self):
        result = optimize(compile_tac(spec_valid_programs()[
            "26.7 FOR, WHILE and DO-WHILE (with BREAK / CONTINUE)"]))
        report = result.report
        self.assertLess(report.total_after(), report.total_before())
        text = report.format()
        self.assertIn("copy coalescing", text)
        self.assertIn("fewer instructions", text)

    def test_original_program_not_modified(self):
        tac = compile_tac(wrap("PRINT(2 + 3);"))
        before = [str(i) for i in tac.main.code]
        optimize(tac)
        self.assertEqual([str(i) for i in tac.main.code], before)


# ---------------------------------------------------------------------------
# Equivalence: examples and random programs
# ---------------------------------------------------------------------------

INPUTS = {"10": "Bilal Ahmed\n20 1.75\n",
          "11": "Sara Khan\n90\n80\n105\n70\n60\n40\n"}


class TestEquivalence(unittest.TestCase):
    def test_examples_same_output_and_smaller(self):
        for path in sorted((PROJECT_ROOT / "examples").glob("*.pypp")):
            with self.subTest(file=path.name):
                tac = compile_tac(path.read_text(encoding="utf-8"))
                result = optimize(tac)
                data = INPUTS.get(path.name[:2], "")
                self.assertEqual(execute(result.program, data),
                                 execute(tac, data))
                self.assertLessEqual(result.report.total_after(),
                                     result.report.total_before())

    def test_random_programs(self):
        generator = RandomProgram(random.Random(6031))
        for n in range(300):
            source = generator.program()
            with self.subTest(program=n):
                tac = compile_tac(source)
                optimized = optimize(tac).program
                self.assertEqual(execute(optimized), execute(tac),
                                 f"\n{source}")


class RandomProgram:
    """Generates small valid Python++ programs for differential testing."""

    VARS = ["a", "b", "c"]

    def __init__(self, rng: random.Random) -> None:
        self.rng = rng
        self.loop_depth = 0

    def expr(self, depth: int = 0) -> str:
        r = self.rng
        if depth > 2 or r.random() < 0.3:
            return r.choice(self.VARS + ["g", str(r.randint(0, 9)),
                                         "f(a)", "arr[(b % 4 + 4) % 4]"])
        if r.random() < 0.1:
            return f"-({self.expr(depth + 1)})"
        op = r.choice(["+", "-", "*", "/", "%", "+", "*"])
        right = self.expr(depth + 1)
        # Usually protect the divisor so it is never zero; a divisor made
        # only of constants is always protected (a constant zero would be a
        # compile-time error, spec 20.3 rule 18).
        if op in "/%" and (r.random() < 0.8 or
                           not any(ch.isalpha() for ch in right)):
            right = f"({right} % 5 + 6)"
        return f"({self.expr(depth + 1)} {op} {right})"

    def cond(self, depth: int = 0) -> str:
        r = self.rng
        if depth < 2 and r.random() < 0.3:
            joiner = r.choice(["AND", "OR"])
            return f"{self.cond(depth + 1)} {joiner} {self.cond(depth + 1)}"
        if depth < 2 and r.random() < 0.1:
            return f"NOT ({self.cond(depth + 1)})"
        return f"{self.expr(1)} {r.choice(['<', '<=', '>', '>=', '==', '!='])}" \
               f" {self.expr(1)}"

    def stmts(self, count: int, depth: int) -> str:
        return "\n".join(self.stmt(depth) for _ in range(count))

    def stmt(self, depth: int) -> str:
        r = self.rng
        choice = r.random()
        if depth < 2 and choice < 0.15:
            return (f"IF ({self.cond()}) {{\n{self.stmts(2, depth + 1)}\n}} "
                    f"ELSE {{\n{self.stmts(1, depth + 1)}\n}}")
        if depth < 2 and choice < 0.27:
            var = f"k{depth}"
            return (f"FOR (INT {var} = 0; {var} < {r.randint(1, 4)}; "
                    f"{var} += 1) {{\n{self.stmts(2, depth + 1)}\n}}")
        if choice < 0.35:
            return "bump();"
        if choice < 0.45:
            return f"arr[({self.expr(1)} % 4 + 4) % 4] = {self.expr()};"
        if choice < 0.6:
            return f"PRINT({self.expr()}, \" \", {self.expr()});"
        var = r.choice(self.VARS)
        op = r.choice(["=", "+=", "-=", "*="])
        return f"{var} {op} {self.expr()};"

    def program(self) -> str:
        r = self.rng
        inits = ", ".join(f"{v} = {r.randint(-5, 9)}" for v in self.VARS)
        return ("INT g = 3;\nINT arr[4] = {1, 2, 3, 4};\n"
                "FUNC INT f(INT x) { RETURN x * 2 + g; }\n"
                "FUNC VOID bump() { g += 1; arr[0] = arr[0] + g; }\n"
                f"START\nINT {inits};\n{self.stmts(6, 0)}\n"
                "PRINT(a, \" \", b, \" \", c, \" \", g, \" \", arr[0]);\n"
                "STOP\n")


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------

class TestMainScript(unittest.TestCase):
    def run_main(self, *args):
        return subprocess.run([sys.executable, str(PROJECT_ROOT / "main.py"),
                               *args], capture_output=True, text=True,
                              encoding="utf-8", cwd=PROJECT_ROOT)

    def test_opt_blocks_dag(self):
        path = str(PROJECT_ROOT / "examples" / "07_loops.pypp")
        result = self.run_main(path, "--opt", "--blocks", "--dag")
        self.assertEqual(result.returncode, 0, result.stderr)
        for text in ("Phase 6: Optimized three-address code",
                     "Optimizations applied:", "basic blocks",
                     "loop: header", "Phase 6: DAG", "sum = sum + i"):
            self.assertIn(text, result.stdout)

    def test_run_optimized_and_unoptimized(self):
        path = str(PROJECT_ROOT / "examples" / "08_functions.pypp")
        fast = self.run_main(path, "--run")
        slow = self.run_main(path, "--run", "--no-opt")
        output = "5! = 120"
        self.assertIn(output, fast.stdout)
        self.assertEqual(fast.stdout.split("=== Program output")[1],
                         slow.stdout.split("=== Program output")[1])


if __name__ == "__main__":
    unittest.main()
