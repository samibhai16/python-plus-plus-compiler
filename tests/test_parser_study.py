"""Tests for the parsing-technique demonstrations in ``parser_study/``.

Checks textbook results (state counts, which grammars are LR(0) / SLR /
LALR), the FIRST/FOLLOW sets printed in specification section 23, the
LL(1) and LR parsers on real Python++ programs, and the PLY LALR(1) parser
(compared tree-by-tree with the main recursive-descent parser).
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import types
import unittest

from spec_examples import (PROJECT_ROOT, spec_invalid_programs,
                           spec_valid_programs)
from parser_study.grammar import (END, EPSILON, Grammar, builtin_grammar,
                                  load_spec_grammar)
from parser_study.ll1_table import (build_ll1_table, ll1_parse,
                                    tokens_to_terminals)
from parser_study.lr_tables import build_lr_table, lr_parse
from pypp.parser import parse

HAVE_PLY = importlib.util.find_spec("ply") is not None


def example_sources():
    return {p.name: p.read_text(encoding="utf-8")
            for p in sorted((PROJECT_ROOT / "examples").glob("*.pypp"))}


# ---------------------------------------------------------------------------
# Grammars, FIRST and FOLLOW
# ---------------------------------------------------------------------------

class TestGrammar(unittest.TestCase):
    def test_textbook_first_follow(self):
        g = builtin_grammar("expr-ll")
        self.assertEqual(g.first["E"], {"(", "id"})
        self.assertEqual(g.first["E'"], {"+", EPSILON})
        self.assertEqual(g.first["T'"], {"*", EPSILON})
        self.assertEqual(g.follow["E"], {")", END})
        self.assertEqual(g.follow["T"], {"+", ")", END})
        self.assertEqual(g.follow["F"], {"*", "+", ")", END})

    def test_from_text_format(self):
        g = Grammar.from_text("S -> a S b\n   | ε  # comment")
        self.assertEqual([p.rhs for p in g.productions], [("a", "S", "b"), ()])
        self.assertEqual(g.terminals, ["a", "b"])

    def test_spec_grammars_load(self):
        g1, g2 = load_spec_grammar("G1"), load_spec_grammar("G2")
        self.assertEqual(g1.start, "<program>")
        self.assertEqual(len(g1.productions), 130)
        self.assertEqual(len(g2.nonterminals), 68)
        # G1 and G2 use exactly the same terminals (same language tokens).
        self.assertEqual(set(g1.terminals), set(g2.terminals))
        self.assertNotIn("TO", g2.terminals)        # removed in spec v1.1

    def test_g2_sets_match_spec_section_23(self):
        g = load_spec_grammar("G2")
        fx = {"';'", "','", "')'", "']'", "'}'"}
        fs = {"CONST", "INT", "FLOAT", "CHAR", "STRING", "BOOL", "ID", "IF",
              "SWITCH", "FOR", "WHILE", "DO", "INPUT", "PRINT", "RETURN",
              "BREAK", "CONTINUE", "'{'"}
        fe = {"NOT", "'-'", "'+'", "'('", "ID", "INT_LIT", "FLOAT_LIT",
              "CHAR_LIT", "STRING_LIT", "TRUE", "FALSE", "INT", "FLOAT",
              "CHAR"}
        self.assertEqual(g.follow["<expr>"], fx)
        self.assertEqual(g.first["<stmt>"], fs)
        self.assertEqual(g.first["<expr>"], fe)
        self.assertEqual(g.follow["<stmt-list>"], {"STOP", "'}'"})
        self.assertEqual(g.follow["<else-part>"], fs | {"STOP", "'}'"})
        self.assertNotIn("ELSE", g.follow["<else-part>"])   # dangling else
        self.assertEqual(g.follow["<simple-assign>"], {"';'", "')'"})


# ---------------------------------------------------------------------------
# LL(1)
# ---------------------------------------------------------------------------

class TestLL1(unittest.TestCase):
    def test_expression_grammar_table_and_trace(self):
        ll1 = build_ll1_table(builtin_grammar("expr-ll"))
        self.assertTrue(ll1.is_ll1)
        self.assertEqual(str(ll1.entries[("E'", ")")]), "E' -> ε")
        result = ll1_parse(ll1, "id + id * id".split())
        self.assertTrue(result.accepted)
        self.assertEqual(len(result.steps), 17)
        self.assertEqual(result.steps[-1].action, "accept")

    def test_rejects_bad_input(self):
        ll1 = build_ll1_table(builtin_grammar("expr-ll"))
        result = ll1_parse(ll1, "id + * id".split())
        self.assertFalse(result.accepted)
        self.assertIn("M[T, *]", result.error)

    def test_g2_is_ll1_and_g1_is_not(self):
        self.assertTrue(build_ll1_table(load_spec_grammar("G2")).is_ll1)
        self.assertFalse(build_ll1_table(load_spec_grammar("G1")).is_ll1)
        self.assertFalse(build_ll1_table(builtin_grammar("expr")).is_ll1)

    def test_g2_table_accepts_every_example_program(self):
        ll1 = build_ll1_table(load_spec_grammar("G2"))
        for name, source in example_sources().items():
            with self.subTest(file=name):
                symbols, errors = tokens_to_terminals(source)
                self.assertEqual(errors, [])
                result = ll1_parse(ll1, symbols, record_steps=False)
                self.assertTrue(result.accepted, result.error)

    def test_g2_table_rejects_syntax_error_examples(self):
        ll1 = build_ll1_table(load_spec_grammar("G2"))
        for label, source in spec_invalid_programs().items():
            if label.startswith("S"):
                with self.subTest(example=label):
                    symbols, _ = tokens_to_terminals(source)
                    self.assertFalse(
                        ll1_parse(ll1, symbols, record_steps=False).accepted)


# ---------------------------------------------------------------------------
# LR(0), SLR(1), CLR(1), LALR(1)
# ---------------------------------------------------------------------------

class TestLR(unittest.TestCase):
    def counts(self, grammar):
        return {m: (len(t.states), len(t.conflicts)) for m in
                ("lr0", "slr", "clr", "lalr")
                for t in [build_lr_table(grammar, m)]}

    def test_expression_grammar(self):
        # Dragon book: 12 LR(0) states; not LR(0) but SLR(1).
        c = self.counts(builtin_grammar("expr"))
        self.assertEqual(c["lr0"][0], 12)
        self.assertGreater(c["lr0"][1], 0)
        self.assertEqual(c["slr"], (12, 0))
        self.assertEqual(c["clr"], (22, 0))
        self.assertEqual(c["lalr"], (12, 0))

    def test_assign_grammar_is_lalr_but_not_slr(self):
        c = self.counts(builtin_grammar("assign"))
        self.assertEqual(c["slr"], (10, 1))
        self.assertEqual(c["clr"], (14, 0))
        self.assertEqual(c["lalr"], (10, 0))
        conflict = build_lr_table(builtin_grammar("assign"),
                                  "slr").conflicts[0]
        self.assertEqual((conflict.terminal, conflict.kind),
                         ("=", "shift/reduce"))

    def test_lists_grammar_is_lr0(self):
        self.assertEqual(self.counts(builtin_grammar("lists"))["lr0"][1], 0)

    def test_dangling_else_conflicts_everywhere(self):
        c = self.counts(builtin_grammar("dangling-else"))
        for method in ("lr0", "slr", "clr", "lalr"):
            self.assertEqual(c[method][1], 1, method)
        conflict = build_lr_table(builtin_grammar("dangling-else"),
                                  "lalr").conflicts[0]
        self.assertEqual(conflict.terminal, "ELSE")

    def test_shift_reduce_trace(self):
        tbl = build_lr_table(builtin_grammar("expr"), "slr")
        result = lr_parse(tbl, "id + id * id".split())
        self.assertTrue(result.accepted)
        # Reductions = rightmost derivation in reverse.
        self.assertEqual(result.reductions, [
            "F -> id", "T -> F", "E -> T", "F -> id", "T -> F", "F -> id",
            "T -> T * F", "E -> E + T"])
        self.assertFalse(lr_parse(tbl, "id + + id".split()).accepted)

    def test_g1_is_slr_clr_lalr_but_not_lr0(self):
        c = self.counts(load_spec_grammar("G1"))
        self.assertGreater(c["lr0"][1], 0)
        self.assertEqual(c["slr"][1], 0)
        self.assertEqual(c["clr"][1], 0)
        self.assertEqual(c["lalr"][1], 0)
        self.assertEqual(c["slr"][0], c["lalr"][0])
        self.assertGreater(c["clr"][0], c["lalr"][0])

    def test_shared_empty_rule_breaks_slr_but_not_lalr(self):
        # Writing every ε as a shared "<empty>" non-terminal (a common
        # Yacc/PLY habit) merges FOLLOW sets and creates SLR conflicts.
        g1 = load_spec_grammar("G1")
        rules = [(p.lhs, p.rhs or ("<empty>",)) for p in g1.productions]
        variant = Grammar(rules + [("<empty>", ())], start="<program>")
        self.assertEqual(len(build_lr_table(variant, "slr").conflicts), 13)
        self.assertEqual(len(build_lr_table(variant, "lalr").conflicts), 0)

    def test_g1_lalr_accepts_examples_and_rejects_errors(self):
        tbl = build_lr_table(load_spec_grammar("G1"), "lalr")
        for name, source in example_sources().items():
            with self.subTest(file=name):
                symbols, _ = tokens_to_terminals(source)
                self.assertTrue(lr_parse(tbl, symbols,
                                         record_steps=False).accepted)
        for label, source in spec_invalid_programs().items():
            if label.startswith("S"):
                with self.subTest(example=label):
                    symbols, _ = tokens_to_terminals(source)
                    self.assertFalse(lr_parse(tbl, symbols,
                                              record_steps=False).accepted)


# ---------------------------------------------------------------------------
# PLY LALR(1)
# ---------------------------------------------------------------------------

@unittest.skipUnless(HAVE_PLY, "PLY is not installed")
class TestPly(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from parser_study.ply_lalr import ply_parser
        cls.ply = ply_parser
        cls.lalr = ply_parser.build_parser("LALR")

    def test_g1_has_no_conflicts_in_ply(self):
        self.assertEqual(self.lalr.conflicts, [])
        self.assertEqual(self.ply.build_parser("SLR").conflicts, [])

    def test_conflict_log_detects_real_conflicts(self):
        # Sanity check of the conflict counting with an ambiguous grammar.
        import ply.yacc as yacc
        mod = types.ModuleType("ambiguous_demo")
        mod.tokens = ["IF", "ELSE", "OTHER"]

        def p_s(p):
            """s : IF s
                 | IF s ELSE s
                 | OTHER"""

        def p_error(p):
            pass
        mod.p_s, mod.p_error = p_s, p_error
        mod.__file__ = __file__            # PLY needs a source file name
        log = self.ply._ConflictLog()
        yacc.yacc(module=mod, write_tables=False, debug=True,
                  debuglog=self.ply._ConflictLog(), errorlog=log)
        self.assertEqual(log.conflicts, ["1 shift/reduce conflict"])

    def test_build_parser_reports_conflicts_when_present(self):
        # Same code path as the real build, on G1 plus an ambiguous rule.
        import ply.yacc as yacc
        g1_rules = {name: getattr(self.ply, name) for name in dir(self.ply)
                    if name.startswith("p_")}
        mod = types.ModuleType("g1_with_ambiguity")
        mod.__dict__.update(g1_rules)
        mod.tokens, mod.start = self.ply.tokens, "program"
        mod.__file__ = self.ply.__file__

        def p_expr_ambiguous(p):
            "expr : expr PLUS expr"
        mod.p_expr_ambiguous = p_expr_ambiguous
        log = self.ply._ConflictLog()
        yacc.yacc(module=mod, write_tables=False, debug=True,
                  debuglog=self.ply._ConflictLog(), errorlog=log)
        self.assertTrue(log.conflicts)

    def test_ply_lexer_matches_hand_written_lexer(self):
        from parser_study.ply_lalr.ply_lexer import tokenize as ply_tokenize
        from pypp.lexer import Lexer
        for name, source in example_sources().items():
            with self.subTest(file=name):
                ply_tokens, errors = ply_tokenize(source)
                self.assertEqual(errors, [])
                hand = Lexer(source).tokenize()[:-1]
                self.assertEqual([(t.type, t.value) for t in ply_tokens],
                                 [(t.type.value,
                                   t.value if t.value is not None
                                   else t.lexeme) for t in hand])

    def test_same_ast_as_recursive_descent(self):
        programs = dict(spec_valid_programs())
        programs.update({k: v for k, v in spec_invalid_programs().items()
                         if k.startswith("M")})
        for name, source in programs.items():
            with self.subTest(program=name):
                ply_result = self.ply.parse(source, self.lalr)
                rd_result = parse(source)
                self.assertTrue(ply_result.ok, ply_result.syntax_errors)
                self.assertEqual(ply_result.program, rd_result.program)

    def test_syntax_error_examples_rejected(self):
        for label, source in spec_invalid_programs().items():
            if label.startswith("S"):
                with self.subTest(example=label):
                    self.assertFalse(self.ply.parse(source, self.lalr).ok)

    def test_ply_grammar_is_exactly_g1(self):
        from parser_study.ply_lalr import verify
        check = verify.check_grammar(self.lalr)
        self.assertTrue(check.passed, check.failures)
        self.assertEqual(sum(verify.spec_productions().values()), 130)

    def test_ply_automaton_matches_own_lr_tables(self):
        from parser_study.ply_lalr import verify
        check = verify.check_states(self.lalr, self.ply.build_parser("SLR"))
        self.assertTrue(check.passed, check.detail)
        self.assertEqual(len(self.lalr.parser.action), 232)

    def test_error_positions_match_recursive_descent(self):
        from parser_study.ply_lalr import verify
        programs = {k: v for k, v in spec_invalid_programs().items()
                    if k.startswith("S")}
        programs.update(verify.EDGE_CASES)
        for name, source in programs.items():
            with self.subTest(program=name):
                ply = verify.first_ply_error(source, self.lalr)
                self.assertIsNotNone(ply)
                self.assertEqual(ply, verify.first_rd_error(source))

    def test_error_message_has_line_and_column(self):
        result = self.ply.parse("START\nINT x = 10\nPRINT(x);\nSTOP",
                                self.lalr)
        self.assertEqual(result.error_positions[0], (3, 1))
        self.assertEqual(result.syntax_errors[0],
                         "[Syntax Error] line 3, col 1: unexpected PRINT "
                         "'PRINT'")
        eof = self.ply.parse("START\nPRINT(1);", self.lalr)
        self.assertIn("end of file", eof.syntax_errors[0])

    def test_verification_checks_detect_failures(self):
        from parser_study.ply_lalr import verify
        # A valid program given as "invalid" must be reported as a failure.
        check = verify.check_invalid({"ok": "START PRINT(1); STOP"},
                                     self.lalr)
        self.assertFalse(check.passed)
        self.assertIn("accepted by PLY", check.failures[0])

    def test_full_verification_report(self):
        from parser_study.ply_lalr import verify
        report = verify.verify(random_programs=40, mutations=150, seed=9)
        self.assertTrue(report.passed, report.format())
        self.assertEqual(len(report.checks), 9)
        self.assertIn("ALL CHECKS PASSED", report.format())

    def test_command_line(self):
        result = subprocess.run(
            [sys.executable, str(PROJECT_ROOT / "parser_study" / "ply_lalr" /
                                 "ply_parser.py"),
             str(PROJECT_ROOT / "examples" / "hello.pypp")],
            capture_output=True, text=True, encoding="utf-8",
            cwd=PROJECT_ROOT)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("0 conflict(s)", result.stdout)
        self.assertIn("ACCEPTED", result.stdout)


# ---------------------------------------------------------------------------
# Command-line scripts
# ---------------------------------------------------------------------------

class TestScripts(unittest.TestCase):
    def run_script(self, *args):
        return subprocess.run([sys.executable, *args], capture_output=True,
                              text=True, encoding="utf-8", cwd=PROJECT_ROOT)

    def test_scripts_run(self):
        cases = [
            (["parser_study/first_follow.py"], "satisfies the LL(1)"),
            (["parser_study/ll1_table.py"], "ACCEPTED"),
            (["parser_study/ll1_table.py", "--file", "examples/hello.pypp"],
             "ACCEPTED"),
            (["parser_study/lr_tables.py"], "ACCEPTED"),
            (["parser_study/lr_tables.py", "--grammar", "assign", "--method",
              "slr"], "shift/reduce"),
            (["parser_study/lr_tables.py", "--file", "examples/hello.pypp"],
             "ACCEPTED"),
        ]
        if HAVE_PLY:
            cases.append((["parser_study/ply_lalr/verify.py", "--random",
                           "20", "--mutations", "50"], "ALL CHECKS PASSED"))
        for args, expected in cases:
            with self.subTest(args=args):
                result = self.run_script(*args)
                self.assertIn(expected, result.stdout, result.stderr)


if __name__ == "__main__":
    unittest.main()
