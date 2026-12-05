"""Three-address code (TAC) - the intermediate representation (Phase 5).

Three-address code is a list of simple instructions, each with at most
one operator and three "addresses" (two operands and a result), e.g.::

    t1 = b * c
    t2 = a + t1
    x = t2
    if x > 10 goto L1

It sits between the AST and machine code: it is machine-independent (so
Phase 6 can optimize it) yet close enough to assembly that Phase 7 can
translate it instruction by instruction.

This module defines the operands, the instruction set of spec 28.4, the
program structure, and the three classical representations:

* **quadruples**       ``(op, arg1, arg2, result)``
* **triples**          ``(op, arg1, arg2)`` - results are referred to by
                       the number of the triple that computes them
* **indirect triples** a list of pointers into the triple table, so
                       instructions can be reordered without renumbering
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Union

#: Internal name of the main program (cannot clash with a Python++ name).
MAIN = "$main"

#: Default value of each type (spec 6.1).
DEFAULTS = {"INT": 0, "FLOAT": 0.0, "CHAR": "\0", "STRING": "",
            "BOOL": False}

_ESCAPES = {"\n": "\\n", "\t": "\\t", "\r": "\\r", "\0": "\\0",
            "\\": "\\\\"}


# ---------------------------------------------------------------------------
# Operands
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Const:
    """A constant operand such as ``5``, ``2.5``, ``'a'``, ``"hi"``."""

    value: Any
    type: str

    def __str__(self) -> str:
        if self.type == "BOOL":
            return "TRUE" if self.value else "FALSE"
        if self.type in ("CHAR", "STRING"):
            quote = "'" if self.type == "CHAR" else '"'
            body = "".join(_ESCAPES.get(ch, "\\" + ch if ch == quote else ch)
                           for ch in str(self.value))
            return quote + body + quote
        return repr(self.value)


@dataclass(frozen=True)
class Var:
    """A named location: a program variable, an array, or a temporary."""

    name: str
    type: str
    temp: bool = False

    def __str__(self) -> str:
        return self.name


Operand = Union[Const, Var]


def default_const(type_name: str) -> Const:
    return Const(DEFAULTS[type_name], type_name)


# ---------------------------------------------------------------------------
# Instructions
# ---------------------------------------------------------------------------

#: Arithmetic / relational operator symbols used when printing.
SYMBOLS = {
    "add": "+", "sub": "-", "mul": "*", "div": "/", "mod": "%",
    "lt": "<", "le": "<=", "gt": ">", "ge": ">=", "eq": "==", "ne": "!=",
}
BINARY_OPS = frozenset({"add", "sub", "mul", "div", "mod"})
RELATIONAL_OPS = frozenset({"lt", "le", "gt", "ge", "eq", "ne"})
CONVERSIONS = {"itof": "(float)", "ftoi": "(int)", "ctoi": "(int)",
               "btoi": "(int)", "itoc": "(char)"}
NEGATED_RELOP = {"lt": "ge", "ge": "lt", "le": "gt", "gt": "le",
                 "eq": "ne", "ne": "eq"}
RELOP_OF_SYMBOL = {v: k for k, v in SYMBOLS.items() if k in RELATIONAL_OPS}


@dataclass
class Instr:
    """One TAC instruction (stored in quadruple form).

    ===========  ===========================  =============================
    op           meaning                      printed as
    ===========  ===========================  =============================
    copy         result = arg1                ``x = y``
    add..mod     result = arg1 op arg2        ``x = y + z``
    concat       STRING concatenation         ``x = concat y, z``
    lt..ne       relational value             ``x = y < z``
    neg / not    unary                        ``x = -y`` / ``x = not y``
    itof ...     conversions                  ``x = (float) y``
    load         indexed load                 ``x = a[i]``
    store        indexed store                ``a[i] = y``
    goto         jump                         ``goto L``
    ifrel        conditional jump             ``if a < b goto L``
    iftrue       jump if BOOL is TRUE         ``if x goto L``
    iffalse      jump if BOOL is FALSE        ``ifFalse x goto L``
    label        jump target                  ``L:``
    param        pass an argument             ``param x``
    call         call function                ``x = call f, n``
    return       return (value optional)      ``return x``
    read         INPUT one value              ``read x``
    print        PRINT one value              ``print x``
    println      end of a PRINT statement     ``println``
    ===========  ===========================  =============================

    For ``store`` the array is in ``result``, the index in ``arg1`` and the
    value in ``arg2``.  Jumps keep their target label in ``result``.
    ``type`` is the type of the value computed (or printed / read);
    ``relop`` is the comparison of an ``ifrel``; ``line`` is the source
    line, used for runtime error messages.
    """

    op: str
    arg1: Optional[Union[Operand, str, int]] = None
    arg2: Optional[Union[Operand, int]] = None
    result: Optional[Union[Var, str]] = None
    type: Optional[str] = None
    relop: Optional[str] = None
    line: int = 0

    @property
    def is_jump(self) -> bool:
        return self.op in ("goto", "ifrel", "iftrue", "iffalse")

    def __str__(self) -> str:
        op, a, b, r = self.op, self.arg1, self.arg2, self.result
        if op == "copy":
            return f"{r} = {a}"
        if op in BINARY_OPS or op in RELATIONAL_OPS:
            return f"{r} = {a} {SYMBOLS[op]} {b}"
        if op == "concat":
            return f"{r} = concat {a}, {b}"
        if op == "neg":
            return f"{r} = -{a}"
        if op == "not":
            return f"{r} = not {a}"
        if op in CONVERSIONS:
            return f"{r} = {CONVERSIONS[op]} {a}"
        if op == "load":
            return f"{r} = {a}[{b}]"
        if op == "store":
            return f"{r}[{a}] = {b}"
        if op == "goto":
            return f"goto {r}"
        if op == "ifrel":
            return f"if {a} {SYMBOLS[self.relop]} {b} goto {r}"
        if op == "iftrue":
            return f"if {a} goto {r}"
        if op == "iffalse":
            return f"ifFalse {a} goto {r}"
        if op == "label":
            return f"{r}:"
        if op == "param":
            return f"param {a}"
        if op == "call":
            call = f"call {a}, {b}"
            return f"{r} = {call}" if r is not None else call
        if op == "return":
            return "return" if a is None else f"return {a}"
        if op == "read":
            return f"read {r}"
        if op == "print":
            return f"print {a}"
        if op == "println":
            return "println"
        raise ValueError(f"unknown TAC op {op!r}")

    # ----- quadruple view -------------------------------------------------

    def quad(self) -> tuple:
        """``(op, arg1, arg2, result)`` with readable operator names."""
        def s(x):
            return "" if x is None else str(x)
        op = self.op
        if op in SYMBOLS:
            op = SYMBOLS[op]
        elif op == "ifrel":
            op = f"if{SYMBOLS[self.relop]}"
        elif op == "copy":
            op = "="
        elif op == "load":
            op = "=[]"
        elif op == "store":
            op = "[]="
        elif op in CONVERSIONS:
            op = CONVERSIONS[op]
        elif op == "neg":
            op = "minus"
        return (op, s(self.arg1), s(self.arg2), s(self.result))


@dataclass
class VarInfo:
    """Storage information about one TAC variable."""

    type: str
    size: Optional[int] = None        # number of elements for arrays

    @property
    def is_array(self) -> bool:
        return self.size is not None


@dataclass
class TACFunction:
    name: str                          # MAIN for the main program
    return_type: str
    params: List[Var] = field(default_factory=list)
    locals: Dict[str, VarInfo] = field(default_factory=dict)
    code: List[Instr] = field(default_factory=list)

    @property
    def is_main(self) -> bool:
        return self.name == MAIN

    @property
    def title(self) -> str:
        if self.is_main:
            return "main"
        params = ", ".join(f"{p.name}: {p.type}" for p in self.params)
        return f"func {self.name}({params}) : {self.return_type}"


@dataclass
class TACProgram:
    globals: Dict[str, VarInfo] = field(default_factory=dict)
    functions: List[TACFunction] = field(default_factory=list)

    @property
    def main(self) -> TACFunction:
        return next(f for f in self.functions if f.is_main)

    def function(self, name: str) -> TACFunction:
        return next(f for f in self.functions if f.name == name)

    def instruction_count(self) -> int:
        return sum(1 for f in self.functions for i in f.code
                   if i.op != "label")


# ---------------------------------------------------------------------------
# Text formats
# ---------------------------------------------------------------------------

def _describe_storage(name: str, info: VarInfo) -> str:
    return f"{name}: {info.type}[{info.size}]" if info.is_array \
        else f"{name}: {info.type}"


def format_tac(program: TACProgram) -> str:
    """Readable listing: labels at the left margin, code indented."""
    lines: List[str] = []
    if program.globals:
        lines.append("globals: " + ", ".join(
            _describe_storage(n, i) for n, i in program.globals.items()))
        lines.append("")
    for func in program.functions:
        lines.append("main:" if func.is_main else func.title)
        for instr in func.code:
            if instr.op == "label":
                lines.append(f"{instr.result}:")
            else:
                lines.append(f"        {instr}")
        lines.append(f"end {'main' if func.is_main else func.name}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _table(rows: List[tuple], headers: tuple) -> List[str]:
    widths = [len(h) for h in headers]
    for row in rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(str(cell)))
    out = ["  ".join(h.ljust(w) for h, w in zip(headers, widths)).rstrip()]
    out.append("-" * len(out[0]))
    out += ["  ".join(str(c).ljust(w) for c, w in zip(row, widths)).rstrip()
            for row in rows]
    return out


def format_quadruples(program: TACProgram) -> str:
    """Every function as a quadruple table (labels shown as rows too)."""
    lines: List[str] = []
    for func in program.functions:
        lines.append(f"{func.title}")
        rows = [(i, *instr.quad()) for i, instr in enumerate(func.code)]
        lines += _table(rows, ("#", "op", "arg1", "arg2", "result"))
        lines.append("")
    return "\n".join(lines)


# ----- triples ---------------------------------------------------------------

@dataclass
class Triple:
    op: str
    arg1: str = ""
    arg2: str = ""


def to_triples(func: TACFunction) -> List[Triple]:
    """Convert a function's quadruples into triples.

    * A temporary is replaced by ``(n)``, the triple that computes it.
    * An operation whose result is a named variable becomes two triples:
      the operation, then ``= x (n)``.
    * Labels disappear; jumps point to triple numbers instead.
    """
    triples: List[Triple] = []
    temp_ref: Dict[str, str] = {}
    pending_jumps: List[tuple] = []          # (triple index, label)
    label_at: Dict[str, int] = {}

    def ref(x) -> str:
        if x is None:
            return ""
        if isinstance(x, Var) and x.temp:
            return temp_ref.get(x.name, x.name)
        return str(x)

    for instr in func.code:
        if instr.op == "label":
            label_at[instr.result] = len(triples)
            continue
        op, a1, a2, res = instr.quad()
        if instr.is_jump:
            if instr.op == "goto":
                triples.append(Triple("goto", ""))
            else:
                triples.append(Triple(op, ref(instr.arg1), ref(instr.arg2)))
            pending_jumps.append((len(triples) - 1, instr.result))
            continue
        if instr.op == "store":
            triples.append(Triple("[]=", str(instr.result), ref(instr.arg1)))
            triples.append(Triple("=", f"({len(triples) - 1})",
                                  ref(instr.arg2)))
            continue
        if instr.op in ("param", "print", "return"):
            triples.append(Triple(instr.op, ref(instr.arg1)))
            continue
        if instr.op == "println":
            triples.append(Triple("println"))
            continue
        if instr.op == "read":
            target = instr.result
            triples.append(Triple("read", "" if target.temp else str(target)))
            if target.temp:
                temp_ref[target.name] = f"({len(triples) - 1})"
            continue
        if instr.op == "copy":
            if instr.result.temp:
                temp_ref[instr.result.name] = ref(instr.arg1)
                continue
            triples.append(Triple("=", str(instr.result), ref(instr.arg1)))
            continue
        if instr.op == "call":
            triples.append(Triple("call", str(instr.arg1), str(instr.arg2)))
        else:
            triples.append(Triple(op, ref(instr.arg1), ref(instr.arg2)))
        index = len(triples) - 1
        target = instr.result
        if target is None:
            continue
        if target.temp:
            temp_ref[target.name] = f"({index})"
        else:
            triples.append(Triple("=", str(target), f"({index})"))
    end = len(triples)
    for index, label in pending_jumps:
        target = label_at.get(label, end)
        t = triples[index]
        if t.op == "goto":
            t.arg1 = f"({target})"
        else:
            t.arg2 = f"{t.arg2} -> ({target})" if t.arg2 else f"({target})"
    return triples


def format_triples(program: TACProgram) -> str:
    lines: List[str] = []
    for func in program.functions:
        lines.append(func.title)
        rows = [(f"({i})", t.op, t.arg1, t.arg2)
                for i, t in enumerate(to_triples(func))]
        lines += _table(rows, ("#", "op", "arg1", "arg2"))
        lines.append("")
    return "\n".join(lines)


def format_indirect_triples(program: TACProgram, base: int = 100) -> str:
    """Statement list (pointers) + triple table for every function."""
    lines: List[str] = []
    offset = base
    for func in program.functions:
        triples = to_triples(func)
        lines.append(func.title)
        pointers = [(offset + i, f"({i})") for i in range(len(triples))]
        rows = [(f"({i})", t.op, t.arg1, t.arg2)
                for i, t in enumerate(triples)]
        left = _table(pointers, ("stmt", "points to"))
        right = _table(rows, ("#", "op", "arg1", "arg2"))
        width = max(len(s) for s in left)
        for i in range(max(len(left), len(right))):
            l_part = left[i] if i < len(left) else ""
            r_part = right[i] if i < len(right) else ""
            lines.append(f"{l_part.ljust(width)}    {r_part}".rstrip())
        lines.append("")
        offset += len(triples)
    return "\n".join(lines)
