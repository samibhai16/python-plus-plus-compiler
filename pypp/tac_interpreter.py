"""An interpreter for three-address code (verification tool for Phase 5).

Running the TAC directly shows that the generated code *means* the same as
the source program: the tests run every example program from the
specification and compare the output with the output printed there.
Phase 6 uses it too, to check that optimization does not change results.
(Phase 7 adds a separate simulator for the target machine code.)

Runtime semantics follow the specification v1.1:

* INT arithmetic is 32-bit two's complement (wraps around on overflow);
  ``/`` truncates toward zero and ``%`` takes the sign of the left operand.
* Division or modulus by zero, an array index out of range, invalid input
  and ``CHAR(x)`` outside 0..127 are runtime errors (spec 20.1).
* ``PRINT`` formats values as in spec 6.3; ``INPUT`` reads values as in
  spec 16.2 (STRING reads the rest of the current line).
"""

from __future__ import annotations

import math
import re
from typing import Callable, Dict, List, Optional

from .tac import (DEFAULTS, Const, Instr, TACFunction, TACProgram, Var,
                  VarInfo)

INT_MIN, INT_MAX = -2 ** 31, 2 ** 31 - 1
DEFAULT_MAX_STEPS = 5_000_000
DEFAULT_MAX_DEPTH = 1000


class PyppRuntimeError(Exception):
    """A runtime error of the Python++ program (spec 20.2 format)."""

    def __init__(self, message: str, line: int = 0) -> None:
        super().__init__(message)
        self.message = message
        self.line = line

    def __str__(self) -> str:
        where = f" line {self.line}:" if self.line else ""
        return f"[Runtime Error]{where} {self.message}"


# ---------------------------------------------------------------------------
# Values
# ---------------------------------------------------------------------------

def wrap_int(value: int) -> int:
    """Wrap to a signed 32-bit integer."""
    return (value - INT_MIN) % 2 ** 32 + INT_MIN


def format_float(value: float) -> str:
    """Shortest decimal form with at least one digit after the point."""
    if math.isinf(value) or math.isnan(value):
        return str(value)
    text = repr(value)
    if "e" in text or "E" in text:
        text = format(value, "f").rstrip("0")
        if text.endswith("."):
            text += "0"
    return text


def format_value(value, type_name: Optional[str]) -> str:
    """How PRINT shows a value (spec 6.3)."""
    if type_name == "BOOL" or isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if type_name == "FLOAT" or isinstance(value, float):
        return format_float(float(value))
    return str(value)


# ---------------------------------------------------------------------------
# Input (spec 16.2)
# ---------------------------------------------------------------------------

_INT_RE = re.compile(r"[+-]?\d+")
_FLOAT_RE = re.compile(r"[+-]?\d+(\.\d+)?")


class InputReader:
    """Reads values for INPUT from a line source.

    ``readline`` returns the next line (``""`` at end of input), like
    ``sys.stdin.readline``; lines are only requested when needed, so the
    program's prompts can appear before the user types.
    """

    def __init__(self, readline: Callable[[], str]) -> None:
        self._readline = readline
        self._line: Optional[str] = None
        self._pos = 0

    @classmethod
    def from_text(cls, text: str) -> "InputReader":
        lines = iter(text.splitlines(keepends=True))
        return cls(lambda: next(lines, ""))

    def _load_line(self, wanted: str, line: int) -> None:
        raw = self._readline()
        if raw == "":
            raise PyppRuntimeError(f"INPUT expected a {wanted} value but "
                                   f"there is no more input", line)
        self._line = raw.rstrip("\r\n")
        self._pos = 0

    def _token(self, wanted: str, line: int) -> str:
        while True:
            if self._line is None:
                self._load_line(wanted, line)
            text, pos = self._line, self._pos
            while pos < len(text) and text[pos].isspace():
                pos += 1
            if pos >= len(text):
                self._line = None
                continue
            end = pos
            while end < len(text) and not text[end].isspace():
                end += 1
            self._pos = end
            return text[pos:end]

    def read(self, type_name: str, line: int = 0):
        if type_name == "STRING":
            rest = "" if self._line is None else self._line[self._pos:]
            if rest.strip() == "":
                self._load_line("STRING", line)
                rest = self._line
            self._line = None
            return rest.strip()
        if type_name == "CHAR":
            token = self._token("CHAR", line)
            self._pos -= len(token) - 1           # take one character only
            return token[0]
        token = self._token(type_name, line)
        if type_name == "INT":
            if not _INT_RE.fullmatch(token):
                raise PyppRuntimeError(f"invalid input for INT: '{token}'",
                                       line)
            value = int(token)
            if not INT_MIN <= value <= INT_MAX:
                raise PyppRuntimeError(f"INT input out of range: {token}",
                                       line)
            return value
        if type_name == "FLOAT":
            if not _FLOAT_RE.fullmatch(token):
                raise PyppRuntimeError(f"invalid input for FLOAT: '{token}'",
                                       line)
            return float(token)
        if type_name == "BOOL":
            if token not in ("TRUE", "FALSE"):
                raise PyppRuntimeError(f"invalid input for BOOL: '{token}' "
                                       f"(expected TRUE or FALSE)", line)
            return token == "TRUE"
        raise PyppRuntimeError(f"cannot read a value of type {type_name}",
                               line)


# ---------------------------------------------------------------------------
# The interpreter
# ---------------------------------------------------------------------------

class _Frame:
    def __init__(self, func: TACFunction, labels: Dict[str, int],
                 result: Optional[Var]) -> None:
        self.func = func
        self.labels = labels
        self.result = result            # where the caller wants the value
        self.pc = 0
        self.values: Dict[str, object] = {}
        for name, info in func.locals.items():
            self.values[name] = _initial(info)


def _initial(info: VarInfo):
    if info.is_array:
        return [DEFAULTS[info.type]] * info.size
    return DEFAULTS[info.type]


class TACInterpreter:
    """Executes a :class:`TACProgram`.

    ``input_text`` (or a ``readline`` callable) supplies INPUT;
    ``write`` receives the printed text (default: collected and returned
    by :meth:`run`).
    """

    def __init__(self, program: TACProgram, input_text: str = "",
                 readline: Optional[Callable[[], str]] = None,
                 write: Optional[Callable[[str], None]] = None,
                 max_steps: int = DEFAULT_MAX_STEPS,
                 max_depth: int = DEFAULT_MAX_DEPTH) -> None:
        self.program = program
        self.reader = InputReader(readline) if readline is not None \
            else InputReader.from_text(input_text)
        self._output: List[str] = []
        self._write = write or self._output.append
        self.max_steps = max_steps
        self.max_depth = max_depth
        self.steps = 0
        self.globals: Dict[str, object] = {
            name: _initial(info) for name, info in program.globals.items()}
        self._labels = {f.name: {i.result: n for n, i in enumerate(f.code)
                                 if i.op == "label"}
                        for f in program.functions}
        self._functions = {f.name: f for f in program.functions}

    # ----- operands ---------------------------------------------------------

    def _value(self, frame: _Frame, operand):
        if isinstance(operand, Const):
            return operand.value
        if operand.name in frame.values:
            return frame.values[operand.name]
        return self.globals[operand.name]

    def _store(self, frame: _Frame, var: Var, value) -> None:
        if var.name in frame.values or var.temp or \
                var.name not in self.globals:
            frame.values[var.name] = value
        else:
            self.globals[var.name] = value

    def _array(self, frame: _Frame, var: Var) -> list:
        return frame.values[var.name] if var.name in frame.values \
            else self.globals[var.name]

    # ----- execution --------------------------------------------------------

    def run(self) -> str:
        """Run the main program; return everything it printed."""
        main = self.program.main
        stack = [_Frame(main, self._labels[main.name], None)]
        pending_args: List[object] = []
        while stack:
            frame = stack[-1]
            if frame.pc >= len(frame.func.code):
                stack.pop()                     # end of main (or VOID func)
                continue
            instr = frame.func.code[frame.pc]
            frame.pc += 1
            self.steps += 1
            if self.steps > self.max_steps:
                raise PyppRuntimeError(
                    f"step limit of {self.max_steps} exceeded (infinite "
                    f"loop?)", instr.line)
            op = instr.op
            if op == "label":
                continue
            if op == "param":
                pending_args.append(self._value(frame, instr.arg1))
            elif op == "call":
                count = instr.arg2
                args = pending_args[len(pending_args) - count:]
                del pending_args[len(pending_args) - count:]
                if len(stack) >= self.max_depth:
                    raise PyppRuntimeError(
                        f"too many nested calls (more than {self.max_depth};"
                        f" infinite recursion?)", instr.line)
                callee = self._functions[instr.arg1]
                new = _Frame(callee, self._labels[callee.name],
                             instr.result)
                for param, value in zip(callee.params, args):
                    new.values[param.name] = value
                stack.append(new)
            elif op == "return":
                value = None if instr.arg1 is None \
                    else self._value(frame, instr.arg1)
                stack.pop()
                if frame.result is not None and stack:
                    self._store(stack[-1], frame.result, value)
            else:
                self._execute(frame, instr)
        return "".join(self._output)

    def _execute(self, frame: _Frame, instr: Instr) -> None:
        op = instr.op
        if op == "copy":
            self._store(frame, instr.result, self._value(frame, instr.arg1))
        elif op in ("add", "sub", "mul", "div", "mod"):
            a = self._value(frame, instr.arg1)
            b = self._value(frame, instr.arg2)
            self._store(frame, instr.result,
                        arithmetic(op, a, b, instr.type, instr.line))
        elif op == "concat":
            self._store(frame, instr.result,
                        self._value(frame, instr.arg1)
                        + self._value(frame, instr.arg2))
        elif op in ("lt", "le", "gt", "ge", "eq", "ne"):
            self._store(frame, instr.result,
                        compare(op, self._value(frame, instr.arg1),
                                self._value(frame, instr.arg2)))
        elif op == "neg":
            a = self._value(frame, instr.arg1)
            self._store(frame, instr.result,
                        wrap_int(-a) if instr.type == "INT" else -a)
        elif op == "not":
            self._store(frame, instr.result,
                        not self._value(frame, instr.arg1))
        elif op in ("itof", "ftoi", "ctoi", "btoi", "itoc"):
            self._store(frame, instr.result,
                        convert(op, self._value(frame, instr.arg1),
                                instr.line))
        elif op == "load":
            array = self._array(frame, instr.arg1)
            index = self._value(frame, instr.arg2)
            self._check_index(array, index, instr.arg1.name, instr.line)
            self._store(frame, instr.result, array[index])
        elif op == "store":
            array = self._array(frame, instr.result)
            index = self._value(frame, instr.arg1)
            self._check_index(array, index, instr.result.name, instr.line)
            array[index] = self._value(frame, instr.arg2)
        elif op == "goto":
            frame.pc = frame.labels[instr.result]
        elif op == "ifrel":
            if compare(instr.relop, self._value(frame, instr.arg1),
                       self._value(frame, instr.arg2)):
                frame.pc = frame.labels[instr.result]
        elif op == "iftrue":
            if self._value(frame, instr.arg1):
                frame.pc = frame.labels[instr.result]
        elif op == "iffalse":
            if not self._value(frame, instr.arg1):
                frame.pc = frame.labels[instr.result]
        elif op == "read":
            self._store(frame, instr.result,
                        self.reader.read(instr.type, instr.line))
        elif op == "print":
            self._write(format_value(self._value(frame, instr.arg1),
                                     instr.type))
        elif op == "println":
            self._write("\n")
        else:
            raise PyppRuntimeError(f"unknown TAC instruction '{op}'",
                                   instr.line)

    @staticmethod
    def _check_index(array: list, index: int, name: str, line: int) -> None:
        if not 0 <= index < len(array):
            raise PyppRuntimeError(
                f"array index {index} is out of range for '{name}' (valid "
                f"0..{len(array) - 1})", line)


# ---------------------------------------------------------------------------
# Operations shared with the optimizer and the target-machine simulator
# ---------------------------------------------------------------------------

def arithmetic(op: str, a, b, type_name: Optional[str], line: int = 0):
    """``a op b`` with Python++ semantics (raises on division by zero)."""
    if op in ("div", "mod") and b == 0:
        raise PyppRuntimeError("division by zero" if op == "div"
                               else "modulus by zero", line)
    if type_name == "INT":
        if op == "add":
            return wrap_int(a + b)
        if op == "sub":
            return wrap_int(a - b)
        if op == "mul":
            return wrap_int(a * b)
        if op == "div":
            q = abs(a) // abs(b)
            return wrap_int(q if (a >= 0) == (b >= 0) else -q)
        r = abs(a) % abs(b)
        return r if a >= 0 else -r
    a, b = float(a), float(b)
    if op == "add":
        return a + b
    if op == "sub":
        return a - b
    if op == "mul":
        return a * b
    return a / b


def compare(relop: str, a, b) -> bool:
    if relop == "lt":
        return a < b
    if relop == "le":
        return a <= b
    if relop == "gt":
        return a > b
    if relop == "ge":
        return a >= b
    if relop == "eq":
        return a == b
    return a != b


def convert(op: str, value, line: int = 0):
    if op == "itof":
        return float(value)
    if op == "ftoi":
        return wrap_int(math.trunc(value))
    if op == "ctoi":
        return ord(value)
    if op == "btoi":
        return 1 if value else 0
    if not 0 <= value <= 127:                       # itoc
        raise PyppRuntimeError(f"CHAR({value}): value must be in 0..127",
                               line)
    return chr(value)


def run_tac(program: TACProgram, input_text: str = "") -> str:
    """Run a TAC program and return its output."""
    return TACInterpreter(program, input_text).run()
