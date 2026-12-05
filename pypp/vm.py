"""Simulator for the Python++ target machine (Phase 7).

Executes the code produced by :mod:`pypp.codegen` instruction by
instruction: eight registers ``R0``-``R7``, ``SP``/``FP``, comparison
flags, and a byte-addressed memory (a dictionary from address to value).

Runtime errors (spec 20.1) are detected by the machine itself - ``DIV`` /
``MOD`` by zero, ``BOUND`` (array index out of range), ``ITOC`` outside
0..127, invalid ``IN`` input - and reported with the source line of the
instruction, using the same messages as the TAC interpreter, so both can
be compared in tests.

Reading memory that was never written, or a register that was never set,
is an *internal* error: it would mean the code generator is wrong.
"""

from __future__ import annotations

from typing import Callable, Dict, List, Optional

from .codegen import (GLOBAL_BASE, SLOT, STACK_TOP, Imm, Mem, MInstr, Reg,
                      TargetProgram)
from .tac_interpreter import (DEFAULT_MAX_DEPTH, InputReader,
                              PyppRuntimeError, arithmetic, convert,
                              format_value, wrap_int)

DEFAULT_MAX_STEPS = 20_000_000

_ARITH = {"ADD": ("add", "INT"), "SUB": ("sub", "INT"),
          "MUL": ("mul", "INT"), "DIV": ("div", "INT"),
          "MOD": ("mod", "INT"), "FADD": ("add", "FLOAT"),
          "FSUB": ("sub", "FLOAT"), "FMUL": ("mul", "FLOAT"),
          "FDIV": ("div", "FLOAT")}
_TESTS = {"E": lambda f: f == 0, "NE": lambda f: f != 0,
          "L": lambda f: f < 0, "LE": lambda f: f <= 0,
          "G": lambda f: f > 0, "GE": lambda f: f >= 0}


class MachineError(Exception):
    """An internal error of the simulated machine (a code-generator bug)."""


class VirtualMachine:
    def __init__(self, program: TargetProgram, input_text: str = "",
                 readline: Optional[Callable[[], str]] = None,
                 write: Optional[Callable[[str], None]] = None,
                 max_steps: int = DEFAULT_MAX_STEPS,
                 max_depth: int = DEFAULT_MAX_DEPTH) -> None:
        self.program = program
        self.code: List[MInstr] = program.code
        self.labels = {i.operands[0]: n for n, i in enumerate(self.code)
                       if i.op == "LABEL"}
        self.reader = InputReader(readline) if readline is not None \
            else InputReader.from_text(input_text)
        self._output: List[str] = []
        self._write = write or self._output.append
        self.max_steps = max_steps
        self.max_depth = max_depth
        self.regs: Dict[str, object] = {f"R{i}": None for i in range(8)}
        self.regs["SP"] = STACK_TOP
        self.regs["FP"] = STACK_TOP
        self.memory: Dict[int, object] = {}
        self.flags = 0
        self.steps = 0
        self.depth = 0
        self.line = 0

    # ----- operands -----------------------------------------------------

    def _address(self, mem: Mem) -> int:
        base = self.regs["FP"] if mem.base == "FP" else GLOBAL_BASE
        address = base + mem.offset
        if mem.index:
            address += self._reg(mem.index)
        return address

    def _reg(self, name: str):
        value = self.regs[name]
        if value is None:
            raise MachineError(f"register {name} read before being set "
                               f"(line {self.line})")
        return value

    def _value(self, operand):
        if isinstance(operand, Imm):
            return operand.value
        if isinstance(operand, Reg):
            return self._reg(operand.name)
        if isinstance(operand, Mem):
            return self._read(self._address(operand))
        raise MachineError(f"bad operand {operand!r}")

    def _read(self, address: int):
        try:
            return self.memory[address]
        except KeyError:
            raise MachineError(f"read of uninitialised memory at address "
                               f"{address} (line {self.line})") from None

    # ----- execution ------------------------------------------------------

    def run(self) -> str:
        pc = 0
        code = self.code
        while True:
            if pc >= len(code):
                raise MachineError("program counter ran off the end")
            instr = code[pc]
            pc += 1
            op = instr.op
            if op == "LABEL":
                continue
            self.steps += 1
            self.line = instr.line
            if self.steps > self.max_steps:
                raise PyppRuntimeError(
                    f"step limit of {self.max_steps} exceeded (infinite "
                    f"loop?)", instr.line)
            ops = instr.operands
            if op == "HALT":
                return "".join(self._output)
            if op == "MOV":
                self.regs[ops[0].name] = self._value(ops[1])
            elif op == "LOAD":
                self.regs[ops[0].name] = self._read(self._address(ops[1]))
            elif op == "STORE":
                self.memory[self._address(ops[1])] = self._value(ops[0])
            elif op in _ARITH:
                target = ops[0].name
                if target in ("SP", "FP"):          # stack arithmetic
                    delta = self._value(ops[1])
                    self.regs[target] += delta if op == "ADD" else -delta
                else:
                    name, type_name = _ARITH[op]
                    self.regs[target] = arithmetic(
                        name, self._reg(target), self._value(ops[1]),
                        type_name, instr.line)
            elif op == "CONCAT":
                target = ops[0].name
                self.regs[target] = self._reg(target) + self._value(ops[1])
            elif op == "NEG":
                self.regs[ops[0].name] = wrap_int(-self._reg(ops[0].name))
            elif op == "FNEG":
                self.regs[ops[0].name] = -self._reg(ops[0].name)
            elif op == "NOT":
                self.regs[ops[0].name] = not self._reg(ops[0].name)
            elif op in ("ITOF", "FTOI", "CTOI", "BTOI", "ITOC"):
                self.regs[ops[0].name] = convert(
                    op.lower(), self._reg(ops[0].name), instr.line)
            elif op == "CMP":
                a, b = self._value(ops[0]), self._value(ops[1])
                self.flags = (a > b) - (a < b)
            elif op == "JMP":
                pc = self.labels[ops[0]]
            elif op[0] == "J" and op[1:] in _TESTS:
                if _TESTS[op[1:]](self.flags):
                    pc = self.labels[ops[0]]
            elif op.startswith("SET") and op[3:] in _TESTS:
                self.regs[ops[0].name] = _TESTS[op[3:]](self.flags)
            elif op == "PUSH":
                value = self._value(ops[0])
                self.regs["SP"] -= SLOT
                self.memory[self.regs["SP"]] = value
            elif op == "POP":
                self.regs[ops[0].name] = self._read(self.regs["SP"])
                self.regs["SP"] += SLOT
            elif op == "CALL":
                if self.depth >= self.max_depth:
                    raise PyppRuntimeError(
                        f"too many nested calls (more than {self.max_depth};"
                        f" infinite recursion?)", instr.line)
                self.depth += 1
                self.regs["SP"] -= SLOT
                self.memory[self.regs["SP"]] = pc
                pc = self.labels[ops[0]]
            elif op == "RET":
                pc = self._read(self.regs["SP"])
                self.regs["SP"] += SLOT
                self.depth -= 1
            elif op == "BOUND":
                index, size = self._value(ops[0]), self._value(ops[1])
                if not 0 <= index < size:
                    raise PyppRuntimeError(
                        f"array index {index} is out of range for "
                        f"'{ops[2]}' (valid 0..{size - 1})", instr.line)
            elif op == "IN":
                self.regs[ops[0].name] = self.reader.read(ops[1], instr.line)
            elif op == "OUT":
                self._write(format_value(self._value(ops[0]), ops[1]))
            elif op == "OUTNL":
                self._write("\n")
            else:
                raise MachineError(f"unknown instruction {op}")

    @property
    def output(self) -> str:
        return "".join(self._output)


def run_target(program: TargetProgram, input_text: str = "") -> str:
    """Run target code and return what it printed."""
    return VirtualMachine(program, input_text).run()
