"""Target code generation for a simulated register machine (Phase 7).

The target machine (spec 28.6)
------------------------------
* Eight general registers ``R0``-``R7`` plus the stack pointer ``SP`` and
  the frame pointer ``FP``.  A register holds one value of any Python++
  type; the operation decides how it is treated (``ADD`` = INT,
  ``FADD`` = FLOAT ...).
* Byte-addressed memory.  Globals live in a data area starting at address
  ``G`` (4096); every call gets a *stack frame*; the stack grows downward
  from address 1048576 and every ``PUSH`` uses an 8-byte slot.
* Sizes follow spec 6.1: INT 4, FLOAT 8, CHAR 1, BOOL 1, STRING 8 bytes
  (a reference).  Array element ``k`` is at ``base + k * size``.

Addressing modes: ``#5`` (immediate), ``R1`` (register),
``[FP-12]`` (frame-relative), ``[G+4]`` (global),
``[FP-40+R3]`` (frame-relative plus an index register, for arrays).

Instruction set::

    MOV  Rd, src          LOAD Rd, mem        STORE Rs, mem
    ADD/SUB/MUL/DIV/MOD   Rd, src    (INT, 32-bit wrap; DIV truncates)
    FADD/FSUB/FMUL/FDIV   Rd, src    (FLOAT)
    CONCAT Rd, src        (STRING)
    NEG/FNEG/NOT Rd       ITOF/FTOI/CTOI/BTOI/ITOC Rd   (conversions)
    CMP  Ra, src          sets the flags
    JMP L   JE/JNE/JL/JLE/JG/JGE L            (jump on the flags)
    SETE/SETNE/SETL/SETLE/SETG/SETGE Rd       (Rd = BOOL from the flags)
    PUSH src   POP Rd   CALL f   RET
    BOUND src, #n, name   runtime check 0 <= src < n (array index)
    IN Rd, TYPE   OUT src, TYPE   OUTNL       (INPUT / PRINT)
    HALT

``SETcc``, ``CONCAT`` and ``BOUND`` extend the list of spec 28.6; they are
needed for BOOL values, STRING ``+`` and array bounds checking.

Calling convention
------------------
The caller pushes the arguments left to right, executes ``CALL f`` (which
pushes the return address) and afterwards removes the arguments with
``ADD SP, #8*n``.  The callee runs::

    PUSH FP            ; save the caller's frame pointer
    MOV  FP, SP        ; new frame
    SUB  SP, #size     ; room for locals and temporaries
    ...
    MOV  R0, <value>   ; result in R0
    MOV  SP, FP
    POP  FP
    RET

so inside a function: ``[FP]`` = saved FP, ``[FP+8]`` = return address,
parameter *i* of *n* is at ``[FP + 16 + 8*(n-1-i)]``, and locals and
temporaries are at negative offsets ``[FP - k]``.

Code generation algorithm
-------------------------
The simple code generator of the course, one basic block at a time:

* a **register descriptor** records which variables each register holds;
  an **address descriptor** records where the current value of each
  variable is (registers, and whether memory is up to date);
* ``getReg`` picks a register for a result: the register of an operand
  that dies here, otherwise a free register, otherwise one whose values
  are already in memory or dead, otherwise it *spills* (stores) a value;
* liveness information (from Phase 6's flow-graph analysis) tells which
  values are still needed, so dead values are never stored;
* at the end of a block, before a jump and before a call, every changed
  value that is still live (and every changed global) is stored back to
  memory, so each block starts with all values in memory.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Union

from .flowgraph import (build_blocks, defined_var, instr_uses,
                        liveness)
from .tac import (BINARY_OPS, CONVERSIONS, RELATIONAL_OPS, Const, Instr,
                  TACFunction, TACProgram, Var, VarInfo)
from .symbol_table import TYPE_SIZES

GLOBAL_BASE = 4096
STACK_TOP = 1 << 20
SLOT = 8                                   # bytes per stack slot
REGISTERS = ["R1", "R2", "R3", "R4", "R5", "R6", "R7", "R0"]  # R0 last

_INT_OPS = {"add": "ADD", "sub": "SUB", "mul": "MUL", "div": "DIV",
            "mod": "MOD"}
_FLOAT_OPS = {"add": "FADD", "sub": "FSUB", "mul": "FMUL", "div": "FDIV"}
_CONDITION = {"lt": "L", "le": "LE", "gt": "G", "ge": "GE", "eq": "E",
              "ne": "NE"}


# ---------------------------------------------------------------------------
# Target instructions and operands
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Reg:
    name: str

    def __str__(self) -> str:
        return self.name


@dataclass(frozen=True)
class Imm:
    value: object
    type: str

    def __str__(self) -> str:
        return "#" + str(Const(self.value, self.type))


@dataclass(frozen=True)
class Mem:
    base: str                    # "FP" or "G"
    offset: int
    index: Optional[str] = None  # register added to the address

    def __str__(self) -> str:
        sign = "+" if self.offset >= 0 else "-"
        text = f"{self.base}{sign}{abs(self.offset)}"
        if self.index:
            text += f"+{self.index}"
        return f"[{text}]"


Operand = Union[Reg, Imm, Mem, str, int]


@dataclass
class MInstr:
    """One target-machine instruction (``op == 'LABEL'`` for labels)."""

    op: str
    operands: List[Operand] = field(default_factory=list)
    comment: str = ""
    line: int = 0

    def __str__(self) -> str:
        if self.op == "LABEL":
            return f"{self.operands[0]}:"
        text = f"        {self.op:<7}" + ", ".join(str(o) for o in
                                                  self.operands)
        if self.comment:
            text = f"{text:<36}; {self.comment}"
        return text.rstrip()


@dataclass
class FrameInfo:
    name: str
    size: int
    slots: Dict[str, int]        # variable -> FP offset
    params: List[str]


@dataclass
class TargetProgram:
    code: List[MInstr]
    globals: Dict[str, int]                       # name -> G offset
    global_info: Dict[str, VarInfo]
    frames: List[FrameInfo]

    def instruction_count(self) -> int:
        return sum(1 for i in self.code if i.op != "LABEL")

    def count(self, op: str) -> int:
        return sum(1 for i in self.code if i.op == op)


def format_target(program: TargetProgram) -> str:
    lines = ["; Python++ target code - simulated register machine "
             "(R0-R7, SP, FP)"]
    if program.globals:
        lines.append("; data area (G = %d):" % GLOBAL_BASE)
        for name, offset in program.globals.items():
            info = program.global_info[name]
            kind = f"{info.type}[{info.size}]" if info.is_array else info.type
            lines.append(f";   [G+{offset}]  {name} : {kind}")
    for frame in program.frames:
        shown = ", ".join(f"{n}@FP{o:+d}" for n, o in frame.slots.items())
        lines.append(f"; frame {frame.name}: {frame.size} bytes"
                     + (f"  ({shown})" if shown else ""))
    lines.append("")
    lines += [str(i) for i in program.code]
    loads, stores = program.count("LOAD"), program.count("STORE")
    lines.append("")
    lines.append(f"; {program.instruction_count()} instructions "
                 f"({loads} LOAD, {stores} STORE)")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Code generator
# ---------------------------------------------------------------------------

def _size(info: VarInfo) -> int:
    unit = TYPE_SIZES[info.type]
    return unit * info.size if info.is_array else unit


class _FunctionGen:
    """Generates the code of one TAC function."""

    def __init__(self, func: TACFunction, gen: "CodeGenerator") -> None:
        self.func = func
        self.gen = gen
        self.out = gen.code
        self.label_prefix = "main" if func.is_main else func.name
        self.entry = gen.entry_label(func.name)
        # ----- frame layout -----
        self.slots: Dict[str, int] = {}
        self.local_info: Dict[str, VarInfo] = {}
        n = len(func.params)
        for i, p in enumerate(func.params):
            self.slots[p.name] = 16 + SLOT * (n - 1 - i)
            self.local_info[p.name] = VarInfo(p.type)
        offset = 0
        temps: Dict[str, str] = {}
        for instr in func.code:
            for x in (instr.arg1, instr.arg2, instr.result):
                if isinstance(x, Var) and x.temp:
                    temps.setdefault(x.name, x.type)
        variables = dict(func.locals)
        for name, type_name in temps.items():
            variables.setdefault(name, VarInfo(type_name))
        for name, info in variables.items():
            if name in self.slots:
                continue
            offset += _size(info)
            self.slots[name] = -offset
            self.local_info[name] = info
        self.frame_size = offset
        gen.frames.append(FrameInfo("main" if func.is_main else func.name,
                                    offset, dict(self.slots),
                                    [p.name for p in func.params]))
        # ----- descriptors (reset at every block) -----
        self.reg_vars: Dict[str, Set[str]] = {r: set() for r in REGISTERS}
        self.var_regs: Dict[str, Set[str]] = {}
        self.dirty: Set[str] = set()
        self.line = 0

    # ----- helpers ---------------------------------------------------------

    def emit(self, op: str, *operands, comment: str = "") -> None:
        self.out.append(MInstr(op, list(operands), comment, self.line))

    def address(self, name: str, element: int = 0,
                index: Optional[str] = None) -> Mem:
        if name in self.slots:
            info = self.local_info[name]
            unit = TYPE_SIZES[info.type]
            return Mem("FP", self.slots[name] + element * unit, index)
        info = self.gen.program.globals[name]
        unit = TYPE_SIZES[info.type]
        return Mem("G", self.gen.global_offsets[name] + element * unit,
                   index)

    def is_global(self, name: str) -> bool:
        return name not in self.slots

    def tac_label(self, label: str) -> str:
        return f"{self.label_prefix}.{label}"

    # ----- register descriptors -------------------------------------------

    def reset(self) -> None:
        for r in REGISTERS:
            self.reg_vars[r] = set()
        self.var_regs = {}
        self.dirty = set()

    def holder(self, name: str) -> Optional[str]:
        regs = self.var_regs.get(name)
        return next(iter(sorted(regs))) if regs else None

    def store(self, name: str) -> None:
        reg = self.holder(name)
        self.emit("STORE", Reg(reg), self.address(name), comment=name)
        self.dirty.discard(name)

    def detach(self, name: str) -> None:
        for r in self.var_regs.pop(name, set()):
            self.reg_vars[r].discard(name)

    def get_reg(self, locked: Set[str], live: Set[str]) -> str:
        """getReg: a register that may be overwritten now."""
        candidates = [r for r in REGISTERS if r not in locked]
        for r in candidates:                          # 1. empty
            if not self.reg_vars[r]:
                return r
        for r in candidates:                          # 2. only dead values
            if all(v not in live for v in self.reg_vars[r]):
                self._evict(r, live)
                return r
        for r in candidates:                          # 3. values in memory
            if all(v not in self.dirty or len(self.var_regs[v]) > 1
                   for v in self.reg_vars[r]):
                self._evict(r, live)
                return r
        victim = min(candidates, key=lambda r: len(self.reg_vars[r]))
        self._evict(victim, live)                     # 4. spill
        return victim

    def _evict(self, reg: str, live: Set[str]) -> None:
        for name in list(self.reg_vars[reg]):
            if name in self.dirty and name in live and \
                    len(self.var_regs[name]) == 1:
                self.store(name)                      # spill
            self.var_regs[name].discard(reg)
            if not self.var_regs[name]:
                # Either it was just stored, or it is dead: memory is the
                # only (or no longer needed) copy.
                del self.var_regs[name]
                self.dirty.discard(name)
        self.reg_vars[reg] = set()

    def load(self, operand, locked: Set[str], live: Set[str]) -> str:
        """Put an operand into a register (loading it if necessary)."""
        if isinstance(operand, Const):
            reg = self.get_reg(locked, live)
            self.emit("MOV", Reg(reg), Imm(operand.value, operand.type))
            return reg
        reg = self.holder(operand.name)
        if reg is not None:
            return reg
        reg = self.get_reg(locked, live)
        self.emit("LOAD", Reg(reg), self.address(operand.name),
                  comment=operand.name)
        self.reg_vars[reg] = {operand.name}
        self.var_regs[operand.name] = {reg}
        return reg

    def define(self, name: str, reg: str) -> None:
        """``reg`` now holds the (new, unsaved) value of ``name``."""
        self.detach(name)
        for other in list(self.reg_vars[reg]):
            self.var_regs[other].discard(reg)
            if not self.var_regs[other]:
                del self.var_regs[other]
        self.reg_vars[reg] = {name}
        self.var_regs[name] = {reg}
        self.dirty.add(name)

    def source(self, operand, locked: Set[str], live: Set[str]):
        """Second operand: an immediate or a register."""
        if isinstance(operand, Const):
            return Imm(operand.value, operand.type)
        return Reg(self.load(operand, locked, live))

    def flush(self, keep: Set[str]) -> None:
        """Store changed values that are in ``keep`` or global."""
        for name in sorted(self.dirty):
            if name in keep or self.is_global(name):
                if name in self.var_regs:
                    self.store(name)
        self.dirty = {n for n in self.dirty if n in self.var_regs}

    def dest(self, operand, live: Set[str], locked: Set[str],
             result: str) -> str:
        """Register for ``result = operand op ...`` (computed in place).

        The operand's register can be reused when it holds only that
        operand and the operand's value is not needed afterwards - it is
        dead, or it is the variable being overwritten (``i = i + 1``).
        """
        if isinstance(operand, Var):
            reg = self.holder(operand.name)
            if reg is not None and self.reg_vars[reg] == {operand.name} \
                    and (operand.name not in live or
                         operand.name == result):
                return reg
        return self.get_reg(locked, live)

    # ----- function body -----------------------------------------------------

    def generate(self) -> None:
        self.out.append(MInstr("LABEL", [self.entry]))
        self.emit("PUSH", Reg("FP"), comment=f"enter "
                  f"{'main' if self.func.is_main else self.func.name}")
        self.emit("MOV", Reg("FP"), Reg("SP"))
        if self.frame_size:
            self.emit("SUB", Reg("SP"), Imm(self.frame_size, "INT"),
                      comment="locals and temporaries")
        blocks = build_blocks(self.func.code)
        globals_ = self.gen.global_scalars
        live_out = liveness(blocks, globals_)
        for block in blocks:
            self.reset()
            # live-after sets for every instruction (backward scan)
            live = set(live_out[block.index])
            after: List[Set[str]] = [set()] * len(block.instrs)
            for k in range(len(block.instrs) - 1, -1, -1):
                instr = block.instrs[k]
                after[k] = set(live)
                target = defined_var(instr)
                if target is not None:
                    live.discard(target.name)
                live |= instr_uses(instr, globals_)
            block_out = live_out[block.index]
            ended = False
            for instr, live_after in zip(block.instrs, after):
                self.line = instr.line
                ended = self.instruction(instr, live_after, block_out)
            if not ended:
                self.flush(block_out)
        if self.func.is_main or not self.func.code or \
                self.func.code[-1].op != "return":
            self.epilogue()

    def epilogue(self) -> None:
        self.emit("MOV", Reg("SP"), Reg("FP"))
        self.emit("POP", Reg("FP"))
        self.emit("RET")

    # ----- one TAC instruction ------------------------------------------------

    def instruction(self, instr: Instr, live: Set[str],
                    block_out: Set[str]) -> bool:
        """Translate one instruction; return True if it ends the block."""
        op = instr.op
        if op == "label":
            self.out.append(MInstr("LABEL", [self.tac_label(instr.result)]))
            return False
        if op == "copy":
            target = instr.result.name
            if isinstance(instr.arg1, Const):
                reg = self.get_reg(set(), live)
                self.emit("MOV", Reg(reg), Imm(instr.arg1.value,
                                               instr.arg1.type),
                          comment=target)
                self.define(target, reg)
            else:
                reg = self.load(instr.arg1, set(), live | {target})
                self.detach(target)
                self.reg_vars[reg].add(target)
                self.var_regs[target] = {reg}
                self.dirty.add(target)
            return False
        if op in BINARY_OPS or op == "concat":
            ry = self.load(instr.arg1, set(), live | _names(instr))
            rz = self.source(instr.arg2, {ry}, live | _names(instr))
            locked = {ry} | ({rz.name} if isinstance(rz, Reg) else set())
            if isinstance(instr.arg1, Var):
                rx = self.dest(instr.arg1, live, locked, instr.result.name)
            else:
                rx = ry                    # constant was loaded into ry
            if rx != ry:
                self.emit("MOV", Reg(rx), Reg(ry))
            if op == "concat":
                mop = "CONCAT"
            elif instr.type == "FLOAT":
                mop = _FLOAT_OPS[op]
            else:
                mop = _INT_OPS[op]
            self.emit(mop, Reg(rx), rz, comment=str(instr))
            self.define(instr.result.name, rx)
            return False
        if op in ("neg", "not") or op in CONVERSIONS:
            ry = self.load(instr.arg1, set(), live | _names(instr))
            rx = self.dest(instr.arg1, live, {ry}, instr.result.name) \
                if isinstance(instr.arg1, Var) else ry
            if rx != ry:
                self.emit("MOV", Reg(rx), Reg(ry))
            if op == "neg":
                mop = "FNEG" if instr.type == "FLOAT" else "NEG"
            else:
                mop = op.upper()
            self.emit(mop, Reg(rx), comment=str(instr))
            self.define(instr.result.name, rx)
            return False
        if op in RELATIONAL_OPS:
            ra = self.load(instr.arg1, set(), live | _names(instr))
            rb = self.source(instr.arg2, {ra}, live | _names(instr))
            locked = {ra} | ({rb.name} if isinstance(rb, Reg) else set())
            rx = self.get_reg(locked, live)
            self.emit("CMP", Reg(ra), rb, comment=str(instr))
            self.emit("SET" + _CONDITION[op], Reg(rx))
            self.define(instr.result.name, rx)
            return False
        if op == "load":
            mem, locked = self.element(instr.arg1, instr.arg2, live, instr)
            rx = self.get_reg(locked, live)
            self.emit("LOAD", Reg(rx), mem, comment=str(instr))
            self.define(instr.result.name, rx)
            return False
        if op == "store":
            rv = self.load(instr.arg2, set(), live | _names(instr))
            mem, _ = self.element(instr.result, instr.arg1, live, instr,
                                  {rv})
            self.emit("STORE", Reg(rv), mem, comment=str(instr))
            return False
        if op == "read":
            rx = self.get_reg(set(), live)
            self.emit("IN", Reg(rx), instr.type, comment=str(instr))
            self.define(instr.result.name, rx)
            return False
        if op == "print":
            value = self.source(instr.arg1, set(), live | _names(instr))
            self.emit("OUT", value, instr.type)
            return False
        if op == "println":
            self.emit("OUTNL")
            return False
        if op == "param":
            value = self.source(instr.arg1, set(), live | _names(instr))
            self.emit("PUSH", value, comment=f"argument {instr.arg1}")
            return False
        if op == "call":
            # Every register may be changed by the callee, and the callee
            # may read globals: store what is still needed, forget the rest.
            self.flush(live)
            self.reset()
            self.emit("CALL", self.gen.entry_label(instr.arg1))
            if instr.arg2:
                self.emit("ADD", Reg("SP"), Imm(SLOT * instr.arg2, "INT"),
                          comment="remove arguments")
            if instr.result is not None:
                self.define(instr.result.name, "R0")
            return False
        if op == "return":
            if instr.arg1 is not None:
                if isinstance(instr.arg1, Const):
                    self.emit("MOV", Reg("R0"), Imm(instr.arg1.value,
                                                    instr.arg1.type))
                else:
                    reg = self.load(instr.arg1, set(), live)
                    if reg != "R0":
                        self.emit("MOV", Reg("R0"), Reg(reg),
                                  comment="return value")
            self.flush(set())            # changed globals must be saved
            self.epilogue()
            return True
        if op == "goto":
            self.flush(block_out)
            self.emit("JMP", self.tac_label(instr.result))
            return True
        if op == "ifrel":
            ra = self.load(instr.arg1, set(), block_out | _names(instr))
            rb = self.source(instr.arg2, {ra}, block_out | _names(instr))
            self.flush(block_out)
            self.emit("CMP", Reg(ra), rb, comment=str(instr))
            self.emit("J" + _CONDITION[instr.relop],
                      self.tac_label(instr.result))
            return True
        if op in ("iftrue", "iffalse"):
            ra = self.load(instr.arg1, set(), block_out | _names(instr))
            self.flush(block_out)
            self.emit("CMP", Reg(ra), Imm(True, "BOOL"), comment=str(instr))
            self.emit("JE" if op == "iftrue" else "JNE",
                      self.tac_label(instr.result))
            return True
        raise ValueError(f"cannot generate code for TAC op {op!r}")

    def element(self, array: Var, index, live: Set[str], instr: Instr,
                locked: Set[str] = frozenset()):
        """Address of ``array[index]`` with a runtime bounds check."""
        info = self.local_info.get(array.name) or \
            self.gen.program.globals[array.name]
        size = info.size
        unit = TYPE_SIZES[info.type]
        if isinstance(index, Const):
            self.emit("BOUND", Imm(index.value, "INT"), Imm(size, "INT"),
                      array.name)
            return self.address(array.name, index.value), set(locked)
        ri = self.load(index, set(locked), live | _names(instr))
        self.emit("BOUND", Reg(ri), Imm(size, "INT"), array.name)
        if unit == 1:
            return self.address(array.name, 0, ri), set(locked) | {ri}
        rt = self.get_reg(set(locked) | {ri}, live)
        self.emit("MOV", Reg(rt), Reg(ri))
        self.emit("MUL", Reg(rt), Imm(unit, "INT"),
                  comment=f"index * {unit} bytes")
        return self.address(array.name, 0, rt), set(locked) | {ri, rt}


def _names(instr: Instr) -> Set[str]:
    """Variables read by ``instr`` (kept alive while it is translated)."""
    return {x.name for x in (instr.arg1, instr.arg2)
            if isinstance(x, Var)}


class CodeGenerator:
    def __init__(self, program: TACProgram) -> None:
        self.program = program
        self.code: List[MInstr] = []
        self.frames: List[FrameInfo] = []
        self.global_offsets: Dict[str, int] = {}
        offset = 0
        for name, info in program.globals.items():
            self.global_offsets[name] = offset
            offset += _size(info)
        self.global_scalars = {n for n, i in program.globals.items()
                               if not i.is_array}

    @staticmethod
    def entry_label(name: str) -> str:
        return "main" if name.startswith("$") else f"F_{name}"

    def generate(self) -> TargetProgram:
        self.code.append(MInstr("CALL", ["main"], "start the program"))
        self.code.append(MInstr("HALT"))
        for func in self.program.functions:
            _FunctionGen(func, self).generate()
        return TargetProgram(self.code, dict(self.global_offsets),
                             dict(self.program.globals), self.frames)


def generate_target(program: TACProgram) -> TargetProgram:
    """Translate a TAC program into target-machine code."""
    return CodeGenerator(program).generate()
