"""Tests for target code generation and the machine simulator (Phase 7).

The generated machine code must behave exactly like the TAC it came from:
same output, same runtime errors (same message and source line).  This is
checked on every example program and on hundreds of random programs, with
and without optimization.  Further tests check the structure of the code:
calling convention, frame layout, register usage and spilling.

Run from the project root:

    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import random
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Tuple

from spec_examples import PROJECT_ROOT, spec_valid_programs
from test_optimizer import RandomProgram
from pypp.codegen import (GLOBAL_BASE, Imm, Mem, Reg, TargetProgram,
                          format_target, generate_target)
from pypp.optimizer import optimize
from pypp.semantic import check
from pypp.tac import TACProgram
from pypp.tac_generator import generate_tac
from pypp.tac_interpreter import PyppRuntimeError, TACInterpreter
from pypp.vm import MachineError, VirtualMachine

INPUTS = {"10": "Bilal Ahmed\n20 1.75\n",
          "11": "Sara Khan\n90\n80\n105\n70\n60\n40\n"}


def compile_tac(source: str) -> TACProgram:
    result = check(source)
    assert not result.has_errors, source
    return generate_tac(result.parse.program)


def compile_target(source: str, optimized: bool = True) -> TargetProgram:
    tac = compile_tac(source)
    return generate_target(optimize(tac).program if optimized else tac)


def wrap(body: str, before: str = "") -> str:
    return f"{before}\nSTART\n{body}\nSTOP\n"


def run_vm(program: TargetProgram, data: str = "") -> Tuple[str, str]:
    vm = VirtualMachine(program, data, max_steps=2_000_000)
    try:
        return vm.run(), ""
    except PyppRuntimeError as error:
        return vm.output, str(error)


def run_tac(program: TACProgram, data: str = "") -> Tuple[str, str]:
    interpreter = TACInterpreter(program, data, max_steps=2_000_000)
    try:
        return interpreter.run(), ""
    except PyppRuntimeError as error:
        return "".join(interpreter._output), str(error)


# ---------------------------------------------------------------------------
# Behaviour: target code == TAC
# ---------------------------------------------------------------------------

class TestEquivalence(unittest.TestCase):
    def test_examples(self):
        for path in sorted((PROJECT_ROOT / "examples").glob("*.pypp")):
            data = INPUTS.get(path.name[:2], "")
            tac = compile_tac(path.read_text(encoding="utf-8"))
            expected = run_tac(tac, data)
            for optimized in (False, True):
                with self.subTest(file=path.name, optimized=optimized):
                    code = generate_target(optimize(tac).program
                                           if optimized else tac)
                    self.assertEqual(run_vm(code, data), expected)

    def test_spec_outputs(self):
        programs = {name.split()[0]: src
                    for name, src in spec_valid_programs().items()}
        self.assertEqual(run_vm(compile_target(programs["26.1"]))[0],
                         "Hello, World!\n")
        self.assertIn("5! = 120\n",
                      run_vm(compile_target(programs["26.8"]))[0])
        self.assertIn("Average = 79.2\n",
                      run_vm(compile_target(programs["26.9"]))[0])

    def test_random_programs(self):
        generator = RandomProgram(random.Random(7031))
        errors = 0
        for n in range(250):
            source = generator.program()
            tac = compile_tac(source)
            expected = run_tac(tac)
            errors += bool(expected[1])
            for optimized in (False, True):
                with self.subTest(program=n, optimized=optimized):
                    code = generate_target(optimize(tac).program
                                           if optimized else tac)
                    self.assertEqual(run_vm(code), expected, f"\n{source}")
        self.assertGreater(errors, 10)     # runtime errors were exercised


# ---------------------------------------------------------------------------
# Runtime errors detected by the machine
# ---------------------------------------------------------------------------

class TestRuntimeErrors(unittest.TestCase):
    def check_error(self, source: str, fragment: str, data: str = "",
                    line: int = None):
        for optimized in (False, True):
            with self.subTest(optimized=optimized):
                output, error = run_vm(compile_target(source, optimized),
                                       data)
                self.assertIn(fragment, error)
                if line is not None:
                    self.assertIn(f"line {line}:", error)

    def test_errors(self):
        self.check_error(wrap("INT d = 0;\nPRINT(7 / d);"), "division by zero",
                         line=4)
        self.check_error(wrap("INT d = 0;\nPRINT(7 % d);"), "modulus by zero")
        self.check_error(wrap("FLOAT z = 0.0;\nPRINT(1.0 / z);"),
                         "division by zero")
        self.check_error(wrap("INT a[3]; INT i = 3;\na[i] = 1;"),
                         "array index 3 is out of range for 'a' (valid 0..2)",
                         line=4)
        self.check_error(wrap("INT n = 300;\nPRINT(CHAR(n));"),
                         "must be in 0..127")
        self.check_error(wrap("INT x; INPUT(x); PRINT(x);"),
                         "invalid input for INT: 'oops'", "oops\n")
        self.check_error("FUNC INT f(INT n) { RETURN f(n + 1); }\n"
                         "START PRINT(f(0)); STOP", "too many nested calls")

    def test_output_before_error_is_kept(self):
        output, error = run_vm(compile_target(
            wrap("PRINT(\"before\");\nINT d = 0;\nPRINT(1 / d);")))
        self.assertEqual(output, "before\n")
        self.assertIn("division by zero", error)

    def test_step_limit(self):
        vm = VirtualMachine(compile_target(wrap("WHILE (TRUE) { }")),
                            max_steps=500)
        with self.assertRaises(PyppRuntimeError):
            vm.run()


# ---------------------------------------------------------------------------
# Structure of the generated code
# ---------------------------------------------------------------------------

def listing(program: TargetProgram) -> str:
    return format_target(program)


class TestCodeStructure(unittest.TestCase):
    def test_entry_prologue_epilogue(self):
        program = compile_target(wrap("PRINT(1);"))
        ops = [i.op for i in program.code if i.op != "LABEL"]
        self.assertEqual(ops[:2], ["CALL", "HALT"])
        text = listing(program)
        self.assertIn("main:", text)
        for line in ("PUSH   FP", "MOV    FP, SP", "MOV    SP, FP",
                     "POP    FP", "RET"):
            self.assertIn(line, text)

    def test_calling_convention_and_frame(self):
        program = compile_target(
            "FUNC INT sub3(INT a, INT b, INT c) { RETURN a - b - c; }\n"
            "START\nINT x; INPUT(x);\nPRINT(sub3(x, 2, 3));\nSTOP", True)
        frame = next(f for f in program.frames if f.name == "sub3")
        # parameter i of n is at FP + 16 + 8*(n-1-i)
        self.assertEqual([frame.slots[p] for p in frame.params],
                         [32, 24, 16])
        text = listing(program)
        self.assertEqual(text.count("PUSH   "), 3 + 2)   # 3 args + 2 x FP
        self.assertIn("CALL   F_sub3", text)
        self.assertIn("ADD    SP, #24", text)            # 3 arguments
        self.assertIn("MOV    R0", text)                 # result in R0
        self.assertEqual(run_vm(program, "10\n"), ("5\n", ""))

    def test_globals_use_data_area(self):
        program = compile_target("INT g = 7;\nFLOAT h = 1.5;\n"
                                 "FUNC VOID show() { PRINT(g, h); }\n"
                                 "START g += 1; show(); STOP")
        self.assertEqual(program.globals, {"g": 0, "h": 4})
        text = listing(program)
        self.assertIn("[G+0]", text)
        self.assertIn("[G+4]", text)
        self.assertEqual(run_vm(program), ("81.5\n", ""))

    def test_locals_have_negative_offsets_and_arrays_are_scaled(self):
        program = compile_target(wrap("FLOAT v[3]; INT i; INPUT(i);\n"
                                      "v[i] = 2.5;\nPRINT(v[i]);"), False)
        main = next(f for f in program.frames if f.name == "main")
        self.assertTrue(all(offset < 0 for offset in main.slots.values()))
        text = listing(program)
        self.assertIn("MUL    ", text)                   # index * 8 bytes
        self.assertIn("index * 8 bytes", text)
        self.assertRegex(text, r"\[FP-\d+\+R\d\]")       # indexed address
        self.assertIn("BOUND", text)
        self.assertEqual(run_vm(program, "2\n"), ("2.5\n", ""))

    def test_only_eight_general_registers(self):
        program = compile_target(next(
            s for n, s in spec_valid_programs().items()
            if n.startswith("26.11")))
        used = set()
        for instr in program.code:
            for operand in instr.operands:
                if isinstance(operand, Reg):
                    used.add(operand.name)
                if isinstance(operand, Mem) and operand.index:
                    used.add(operand.index)
        self.assertTrue(used <= {f"R{i}" for i in range(8)} | {"SP", "FP"},
                        used)

    def test_register_reuse_avoids_redundant_loads(self):
        program = compile_target(wrap("INT a, b; INPUT(a, b);\n"
                                      "PRINT(a + b, a - b, a * b);"))
        # a and b are read once each from memory (by IN), then kept in
        # registers: no LOAD is needed at all.
        self.assertEqual(program.count("LOAD"), 0)
        self.assertEqual(run_vm(program, "7 3\n"), ("10421\n", ""))

    def test_spilling_when_registers_run_out(self):
        names = [f"s{i}" for i in range(12)]
        decls = "\n".join(f"INT {n} = a * {i + 2} + b;"
                          for i, n in enumerate(names))
        source = wrap(f"INT a, b; INPUT(a, b);\n{decls}\n"
                      f"PRINT({', \" \", '.join(names)});")
        program = compile_target(source)
        text = listing(program)
        spilled = re.findall(r"STORE  R\d, \[FP-\d+\]\s+; (s\d+)", text)
        self.assertTrue(spilled, text)           # some values were spilled
        expected = " ".join(str(3 * (i + 2) + 1) for i in range(12)) + "\n"
        self.assertEqual(run_vm(program, "3 1\n"), (expected, ""))

    def test_dead_values_are_not_stored(self):
        program = compile_target(wrap("INT a; INPUT(a);\n"
                                      "INT t = a + 1;\nPRINT(t * 2);"))
        self.assertEqual(program.count("STORE"), 0)

    def test_values_saved_across_calls(self):
        source = ("INT g = 0;\nFUNC INT bump() { g += 1; RETURN g; }\n"
                  "START\nINT x; INPUT(x);\nINT y = x * 3;\n"
                  "INT r = bump();\nPRINT(x, \" \", y, \" \", r, \" \", g);\n"
                  "STOP")
        program = compile_target(source)
        self.assertEqual(run_vm(program, "5\n"), ("5 15 1 1\n", ""))

    def test_operand_formats(self):
        self.assertEqual(str(Imm(5, "INT")), "#5")
        self.assertEqual(str(Imm("a", "CHAR")), "#'a'")
        self.assertEqual(str(Imm(True, "BOOL")), "#TRUE")
        self.assertEqual(str(Mem("FP", -12)), "[FP-12]")
        self.assertEqual(str(Mem("G", 4)), "[G+4]")
        self.assertEqual(str(Mem("FP", -40, "R3")), "[FP-40+R3]")
        self.assertEqual(GLOBAL_BASE, 4096)

    def test_machine_detects_internal_errors(self):
        from pypp.codegen import MInstr
        bad = TargetProgram([MInstr("LOAD", [Reg("R1"), Mem("G", 0)]),
                             MInstr("HALT")], {}, {}, [])
        with self.assertRaises(MachineError):
            VirtualMachine(bad).run()


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------

class TestMainScript(unittest.TestCase):
    def run_main(self, *args, stdin=None):
        return subprocess.run([sys.executable, str(PROJECT_ROOT / "main.py"),
                               *args], input=stdin, capture_output=True,
                              text=True, encoding="utf-8", cwd=PROJECT_ROOT)

    def test_asm_and_output_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "prog.asm"
            result = self.run_main(str(PROJECT_ROOT / "examples" /
                                       "08_functions.pypp"), "--asm",
                                   "-o", str(out))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Phase 7: Target code", result.stdout)
            self.assertIn("CALL   F_factorial", result.stdout)
            saved = out.read_text(encoding="utf-8")
        self.assertIn("F_factorial:", saved)

    def test_run_on_target_machine_and_tac(self):
        path = str(PROJECT_ROOT / "examples" / "10_input_output.pypp")
        data = "Ana\n30 1.6\n"
        machine = self.run_main(path, "--run", stdin=data)
        tac = self.run_main(path, "--run-tac", stdin=data)
        self.assertIn("Program output (target machine)", machine.stdout)
        self.assertIn("Program output (TAC interpreter)", tac.stdout)
        self.assertEqual(machine.stdout.split("===")[-1],
                         tac.stdout.split("===")[-1])
        self.assertIn("Next year you will be 31 years old.", machine.stdout)

    def test_runtime_error_exit_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.pypp"
            path.write_text(wrap("INT a[2]; INT i = 5;\na[i] = 1;"),
                            encoding="utf-8")
            result = self.run_main(str(path), "--run")
        self.assertEqual(result.returncode, 3)
        self.assertIn("[Runtime Error] line 4: array index 5 is out of range",
                      result.stdout)


if __name__ == "__main__":
    unittest.main()
