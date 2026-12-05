"""Machine-independent optimization of three-address code (Phase 6).

The optimizer improves the TAC from Phase 5 without changing what the
program does.  It applies the optimizations listed in spec section 28.5
repeatedly, until the code stops changing:

Local (inside one basic block)
    * **constant folding**        ``t1 = 2 * 3``          -> ``t1 = 6``
    * **constant propagation**    ``a = 5; b = a + 1``    -> ``b = 6``
    * **copy propagation**        ``t1 = a; b = t1 + 1``  -> ``b = a + 1``
    * **common sub-expression elimination** (value numbering, i.e. the DAG
      of the block)               ``t1 = a*b; t2 = a*b``  -> ``t2 = t1``
    * **algebraic simplification** ``x + 0``, ``x * 1``, ``x / 1`` -> ``x``
    * **strength reduction**      ``x * 2``               -> ``x + x``
    * **constant branches**       ``if 1 < 2 goto L``     -> ``goto L``

Global (whole function)
    * **dead code elimination** - liveness analysis on the flow graph
      removes assignments whose value is never used;
    * **unreachable code elimination** - blocks no path can reach;
    * **jump optimization** - jumps to the next instruction, jumps to
      jumps, conditional jumps over a goto, unused labels;
    * **copy coalescing** - ``t2 = sum + i; sum = t2`` -> ``sum = sum + i``;
    * **loop-invariant code motion** - a computation inside a loop whose
      operands never change in the loop is moved to a new *preheader*
      block that runs once before the loop (loops are found with
      dominators and back edges);
    * **strength reduction of induction variables** - in a loop where
      ``i`` only changes by ``i = i + c``, ``t = i * k`` becomes one
      multiplication before the loop plus ``t = t + c*k`` each iteration.

Safety rules: an instruction that can fail at run time (division or
modulus by a value that might be zero, array access, ``CHAR(x)``) is never
removed or moved, so runtime errors still happen exactly as before.  Calls,
INPUT and PRINT are never removed.  A call may change global variables, so
facts about globals are forgotten after every call.
"""

from __future__ import annotations

import copy
from collections import Counter
from dataclasses import dataclass, field, replace
from typing import Dict, List, Optional, Set

from .flowgraph import (CONDITIONAL_JUMPS, JUMPS, PURE_OPS, BasicBlock,
                        build_blocks, defined_var, flatten, liveness,
                        natural_loops, operand_fields, reachable, used_vars)
from .flowgraph import instr_uses as _instr_uses
from .tac import (BINARY_OPS, CONVERSIONS, NEGATED_RELOP, RELATIONAL_OPS,
                  Const, Instr, TACFunction, TACProgram, Var, format_tac)
from .tac_interpreter import PyppRuntimeError, arithmetic, compare, \
    convert, wrap_int

MAX_ROUNDS = 20

#: Optimization names, in the order they are reported.
NAMES = [
    "constant folding", "constant propagation", "copy propagation",
    "common subexpression elimination", "algebraic simplification",
    "strength reduction", "copy coalescing", "dead code elimination",
    "unreachable code elimination", "jump optimization",
    "loop-invariant code motion",
]

#: Pure operations whose result can be reused (value numbering / CSE).
CSE_OPS = frozenset(BINARY_OPS | RELATIONAL_OPS | set(CONVERSIONS)
                    | {"concat", "neg", "not", "load"})


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------

@dataclass
class OptimizationReport:
    counts: Counter = field(default_factory=Counter)
    before: Dict[str, int] = field(default_factory=dict)
    after: Dict[str, int] = field(default_factory=dict)
    rounds: int = 0

    def total_before(self) -> int:
        return sum(self.before.values())

    def total_after(self) -> int:
        return sum(self.after.values())

    def format(self) -> str:
        lines = ["Optimizations applied:"]
        for name in NAMES:
            lines.append(f"  {name:<34} {self.counts.get(name, 0):>4}")
        lines.append("")
        lines.append(f"  {'function':<20}{'before':>8}{'after':>8}")
        for name in self.before:
            shown = "main" if name.startswith("$") else name
            lines.append(f"  {shown:<20}{self.before[name]:>8}"
                         f"{self.after[name]:>8}")
        before, after = self.total_before(), self.total_after()
        saved = 100 * (before - after) / before if before else 0
        lines.append(f"  {'total':<20}{before:>8}{after:>8}"
                     f"   ({saved:.0f}% fewer instructions)")
        return "\n".join(lines)


@dataclass
class OptimizationResult:
    program: TACProgram
    report: OptimizationReport


def _count(code: List[Instr]) -> int:
    return sum(1 for i in code if i.op != "label")


# ---------------------------------------------------------------------------
# Folding and simplification of one instruction
# ---------------------------------------------------------------------------

def _is_const(x, value=None) -> bool:
    if not isinstance(x, Const):
        return False
    if value is None:
        return True
    return not isinstance(x.value, bool) and x.value == value


def _fold(instr: Instr) -> Optional[Const]:
    """Value of an instruction whose operands are all constants."""
    try:
        a = instr.arg1.value if isinstance(instr.arg1, Const) else None
        b = instr.arg2.value if isinstance(instr.arg2, Const) else None
        op = instr.op
        if op in BINARY_OPS:
            return Const(arithmetic(op, a, b, instr.type), instr.type)
        if op in RELATIONAL_OPS:
            return Const(compare(op, a, b), "BOOL")
        if op == "concat":
            return Const(a + b, "STRING")
        if op == "neg":
            return Const(wrap_int(-a) if instr.type == "INT" else -a,
                         instr.type)
        if op == "not":
            return Const(not a, "BOOL")
        if op in CONVERSIONS:
            return Const(convert(op, a), instr.type)
    except PyppRuntimeError:
        return None                      # e.g. 5 / 0: keep the runtime error
    return None


def _as_copy(instr: Instr, value) -> Instr:
    return Instr("copy", value, result=instr.result, type=instr.type,
                 line=instr.line)


def simplify(instr: Instr, counts: Counter) -> Optional[Instr]:
    """Constant folding, algebraic simplification, strength reduction.

    Returns the (possibly new) instruction, or ``None`` if it disappears
    (a conditional jump whose condition is known to be FALSE).
    """
    op = instr.op
    fields_ = operand_fields(instr)
    all_const = fields_ and all(isinstance(getattr(instr, f), Const)
                                for f in fields_)
    # ---- constant branches ----
    if op in CONDITIONAL_JUMPS and all_const:
        if op == "ifrel":
            taken = compare(instr.relop, instr.arg1.value, instr.arg2.value)
        else:
            taken = bool(instr.arg1.value) == (op == "iftrue")
        counts["constant folding"] += 1
        return Instr("goto", result=instr.result, line=instr.line) \
            if taken else None
    # ---- constant folding ----
    if op != "copy" and op in PURE_OPS and all_const:
        value = _fold(instr)
        if value is not None:
            counts["constant folding"] += 1
            return _as_copy(instr, value)
        return instr
    a, b, t = instr.arg1, instr.arg2, instr.type
    # ---- algebraic identities ----
    if op == "add" and (_is_const(b, 0) or _is_const(a, 0)):
        counts["algebraic simplification"] += 1
        return _as_copy(instr, a if _is_const(b, 0) else b)
    if op == "sub" and _is_const(b, 0):
        counts["algebraic simplification"] += 1
        return _as_copy(instr, a)
    if op == "sub" and t == "INT" and isinstance(a, Var) and a == b:
        counts["algebraic simplification"] += 1
        return _as_copy(instr, Const(0, "INT"))
    if op == "mul" and (_is_const(b, 1) or _is_const(a, 1)):
        counts["algebraic simplification"] += 1
        return _as_copy(instr, a if _is_const(b, 1) else b)
    if op == "mul" and t == "INT" and (_is_const(b, 0) or _is_const(a, 0)):
        counts["algebraic simplification"] += 1
        return _as_copy(instr, Const(0, "INT"))
    if op == "div" and _is_const(b, 1):
        counts["algebraic simplification"] += 1
        return _as_copy(instr, a)
    if op == "mod" and t == "INT" and _is_const(b, 1):
        counts["algebraic simplification"] += 1
        return _as_copy(instr, Const(0, "INT"))
    if op == "concat" and (_is_const(b) and b.value == ""
                           or _is_const(a) and a.value == ""):
        counts["algebraic simplification"] += 1
        return _as_copy(instr, a if _is_const(b) and b.value == "" else b)
    # ---- strength reduction: x * 2 -> x + x ----
    if op == "mul" and (_is_const(b, 2) or _is_const(a, 2)):
        x = a if _is_const(b, 2) else b
        counts["strength reduction"] += 1
        return replace(instr, op="add", arg1=x, arg2=x)
    return instr


# ---------------------------------------------------------------------------
# Local optimization of one basic block
# ---------------------------------------------------------------------------

def _okey(x) -> tuple:
    if isinstance(x, Const):
        return ("c", x.type, repr(x.value))
    if isinstance(x, Var):
        return ("v", x.name)
    return ("-",)


def _expr_key(instr: Instr) -> tuple:
    if instr.op == "load":
        return ("load", instr.type, ("v", instr.arg1.name),
                _okey(instr.arg2))
    a, b = _okey(instr.arg1), _okey(instr.arg2)
    if instr.op in ("add", "mul", "eq", "ne") and b < a:
        a, b = b, a
    return (instr.op, instr.type, a, b)


def _key_names(key: tuple) -> Set[str]:
    return {part[1] for part in key[2:] if part[0] == "v"}


def optimize_block(instrs: List[Instr], global_names: Set[str],
                   counts: Counter) -> List[Instr]:
    """Constant/copy propagation, folding and CSE within one block."""
    consts: Dict[str, Const] = {}
    copies: Dict[str, Var] = {}
    exprs: Dict[tuple, Var] = {}
    out: List[Instr] = []

    def resolve(x):
        if isinstance(x, Var):
            if x.name in consts:
                counts["constant propagation"] += 1
                return consts[x.name]
            if x.name in copies:
                counts["copy propagation"] += 1
                return copies[x.name]
        return x

    def kill(name: str) -> None:
        consts.pop(name, None)
        copies.pop(name, None)
        for k in [k for k, v in copies.items() if v.name == name]:
            del copies[k]
        for k in [k for k, v in exprs.items()
                  if v.name == name or name in _key_names(k)]:
            del exprs[k]

    def kill_loads(array: Optional[str] = None) -> None:
        for k in [k for k in exprs if k[0] == "load" and
                  (array is None or k[2][1] == array)]:
            del exprs[k]

    for original in instrs:
        instr = copy.copy(original)
        for f in operand_fields(instr):
            setattr(instr, f, resolve(getattr(instr, f)))
        instr = simplify(instr, counts)
        if instr is None:
            continue
        if instr.op in CSE_OPS and instr.result is not None:
            key = _expr_key(instr)
            holder = exprs.get(key)
            if holder is not None:
                counts["common subexpression elimination"] += 1
                instr = _as_copy(instr, holder)
        # ----- effects on what we know -----
        if instr.op == "call":
            for g in global_names:
                kill(g)
            kill_loads()
        elif instr.op == "store":
            kill_loads(instr.result.name)
        target = defined_var(instr)
        if target is not None:
            if instr.op == "copy" and isinstance(instr.arg1, Var) and \
                    instr.arg1.name == target.name:
                continue                                  # x = x
            kill(target.name)
            if instr.op == "copy":
                source = instr.arg1
                if isinstance(source, Const):
                    consts[target.name] = source
                elif source.temp and not target.temp:
                    # x = t: later uses of the temporary t read x instead,
                    # so t keeps a single use and 't = ...; x = t' can be
                    # coalesced into 'x = ...'.
                    copies[source.name] = target
                else:
                    copies[target.name] = source
            elif instr.op in CSE_OPS:
                key = _expr_key(instr)
                if target.name not in _key_names(key):
                    exprs[key] = target
        out.append(instr)
    return out


# ---------------------------------------------------------------------------
# Jump optimization (peephole on the linear code)
# ---------------------------------------------------------------------------

def _labels_following(code: List[Instr], i: int) -> Set[str]:
    labels = set()
    j = i + 1
    while j < len(code) and code[j].op == "label":
        labels.add(code[j].result)
        j += 1
    return labels


def _invert(instr: Instr, target: str) -> Instr:
    if instr.op == "ifrel":
        return replace(instr, relop=NEGATED_RELOP[instr.relop],
                       result=target)
    return replace(instr, op="iffalse" if instr.op == "iftrue" else "iftrue",
                   result=target)


def optimize_jumps(code: List[Instr], counts: Counter) -> List[Instr]:
    changed = True
    while changed:
        changed = False
        # 1. code after goto/return up to the next label is unreachable
        out, dead = [], False
        for instr in code:
            if instr.op == "label":
                dead = False
            if dead:
                counts["unreachable code elimination"] += 1
                changed = True
                continue
            out.append(instr)
            if instr.op in ("goto", "return"):
                dead = True
        code = out
        # 2. jump threading: a jump to a 'goto M' goes straight to M
        position = {i.result: n for n, i in enumerate(code)
                    if i.op == "label"}

        def final_target(label: str) -> str:
            seen = set()
            while label not in seen:
                seen.add(label)
                n = position[label]
                while n < len(code) and code[n].op == "label":
                    n += 1
                if n < len(code) and code[n].op == "goto":
                    label = code[n].result
                else:
                    break
            return label

        for n, instr in enumerate(code):
            if instr.op in JUMPS:
                target = final_target(instr.result)
                if target != instr.result:
                    code[n] = replace(instr, result=target)
                    counts["jump optimization"] += 1
                    changed = True
        # 3. jumps to the very next instruction; conditional jump over goto
        out = []
        n = 0
        while n < len(code):
            instr = code[n]
            if instr.op in JUMPS and \
                    instr.result in _labels_following(code, n):
                counts["jump optimization"] += 1
                changed = True
                n += 1
                continue
            if instr.op in CONDITIONAL_JUMPS and n + 1 < len(code) and \
                    code[n + 1].op == "goto" and \
                    instr.result in _labels_following(code, n + 1):
                out.append(_invert(instr, code[n + 1].result))
                counts["jump optimization"] += 1
                changed = True
                n += 2
                continue
            out.append(instr)
            n += 1
        code = out
        # 4. labels nobody jumps to
        used = {i.result for i in code if i.op in JUMPS}
        out = [i for i in code if i.op != "label" or i.result in used]
        if len(out) != len(code):
            changed = True
        code = out
    return code


# ---------------------------------------------------------------------------
# Copy coalescing:  t = <expr>; x = t   ->   x = <expr>
# ---------------------------------------------------------------------------

def coalesce_copies(code: List[Instr], counts: Counter) -> List[Instr]:
    uses: Counter = Counter()
    defs: Counter = Counter()
    for instr in code:
        for v in used_vars(instr):
            uses[v.name] += 1
        target = defined_var(instr)
        if target is not None:
            defs[target.name] += 1
    out: List[Instr] = []
    n = 0
    while n < len(code):
        instr = code[n]
        target = defined_var(instr)
        if target is not None and target.temp and n + 1 < len(code):
            nxt = code[n + 1]
            if nxt.op == "copy" and isinstance(nxt.arg1, Var) and \
                    nxt.arg1.name == target.name and \
                    uses[target.name] == 1 and defs[target.name] == 1:
                out.append(replace(instr, result=nxt.result))
                counts["copy coalescing"] += 1
                n += 2
                continue
        out.append(instr)
        n += 1
    return out


# ---------------------------------------------------------------------------
# Dead code elimination with liveness analysis
# ---------------------------------------------------------------------------

def _can_remove(instr: Instr) -> bool:
    """Pure and unable to fail at run time."""
    if instr.op in ("div", "mod"):
        return isinstance(instr.arg2, Const) and instr.arg2.value != 0
    if instr.op == "itoc":
        return False
    return instr.op in PURE_OPS



def eliminate_dead_code(code: List[Instr], global_names: Set[str],
                        counts: Counter) -> List[Instr]:
    blocks = build_blocks(code)
    alive = reachable(blocks)
    removed = [b for b in blocks if b.index not in alive]
    for block in removed:
        counts["unreachable code elimination"] += sum(
            1 for i in block.instrs if i.op != "label")
    if removed:
        code = [i for b in blocks if b.index in alive for i in b.instrs]
        blocks = build_blocks(code)

    live_out = liveness(blocks, global_names)
    result: List[Instr] = []
    for block in blocks:
        live = set(live_out[block.index])
        kept: List[Instr] = []
        for instr in reversed(block.instrs):
            target = defined_var(instr)
            if target is not None and target.name not in live:
                if _can_remove(instr):
                    counts["dead code elimination"] += 1
                    continue
                if instr.op == "call":
                    instr = replace(instr, result=None)   # keep the call
            if target is not None:
                live.discard(target.name)
            live |= _instr_uses(instr, global_names)
            kept.append(instr)
        result.extend(reversed(kept))
    return result


# ---------------------------------------------------------------------------
# Loop-invariant code motion
# ---------------------------------------------------------------------------

class _LabelMaker:
    def __init__(self) -> None:
        self.count = 0

    def new(self) -> str:
        self.count += 1
        return f"P{self.count}"


def _hoist_one_loop(code: List[Instr], labels: _LabelMaker,
                    counts: Counter, global_names: Set[str]
                    ) -> Optional[List[Instr]]:
    """Hoist invariants out of the first loop that has any; else None."""
    blocks = build_blocks(code)
    defs: Counter = Counter()
    for instr in code:
        target = defined_var(instr)
        if target is not None:
            defs[target.name] += 1
    loops = sorted(natural_loops(blocks), key=lambda hb: len(hb[1]))
    for header, body in loops:
        head = blocks[header]
        if not head.labels:
            continue
        before = header - 1
        if before >= 0 and before in body and blocks[before].falls_through:
            continue        # a preheader would run on every iteration
        defined_in_loop = {defined_var(i).name for b in body
                           for i in blocks[b].instrs
                           if defined_var(i) is not None}
        if any(i.op == "call" for b in body for i in blocks[b].instrs):
            # A called function may change any global variable.
            defined_in_loop |= global_names
        invariant: List[Instr] = []
        invariant_names: Set[str] = set()
        changed = True
        while changed:
            changed = False
            for b in sorted(body):
                for instr in blocks[b].instrs:
                    target = defined_var(instr)
                    if target is None or instr in invariant or \
                            not target.temp or defs[target.name] != 1 or \
                            not _can_remove(instr):
                        continue
                    if all(v.name not in defined_in_loop or
                           v.name in invariant_names
                           for v in used_vars(instr)):
                        invariant.append(instr)
                        invariant_names.add(target.name)
                        changed = True
        if not invariant:
            continue
        hoisted = [i for i in flatten(blocks) if any(i is h for h in
                                                     invariant)]
        pre = labels.new()
        header_labels = set(head.labels)
        new_code: List[Instr] = []
        for block in blocks:
            if block.index == header:
                new_code.append(Instr("label", result=pre))
                new_code.extend(hoisted)
            for instr in block.instrs:
                if any(instr is h for h in invariant):
                    continue
                if block.index not in body and instr.op in JUMPS and \
                        instr.result in header_labels:
                    instr = replace(instr, result=pre)
                new_code.append(instr)
        counts["loop-invariant code motion"] += len(hoisted)
        return new_code
    return None


def hoist_loop_invariants(code: List[Instr], labels: _LabelMaker,
                          counts: Counter, global_names: Set[str]
                          ) -> List[Instr]:
    for _ in range(MAX_ROUNDS):
        new = _hoist_one_loop(code, labels, counts, global_names)
        if new is None:
            break
        code = new
    return code


# ---------------------------------------------------------------------------
# Strength reduction of induction variables
# ---------------------------------------------------------------------------
#
# A *basic induction variable* i changes in a loop only by i = i + c (or
# i = i - c) with a constant c.  A temporary computed as t = i * k (k
# constant) then also changes by a constant amount, so the multiplication
# can be replaced by an addition:
#
#     preheader:  t = i * k                 (once, before the loop)
#     loop:       ... uses of t ...         (the old  t = i * k  is gone)
#                 i = i + c
#                 t = t + c*k               (added right after i's update)
#
# This keeps t == i * k at every point.  For safety the old value of t must
# not be needed after i changes: every use of t must be in the same basic
# block as its definition, before any update of i.

def _reduce_one_loop(code: List[Instr], labels: _LabelMaker, counts: Counter,
                     global_names: Set[str]) -> Optional[List[Instr]]:
    blocks = build_blocks(code)
    defs: Counter = Counter()
    for instr in code:
        target = defined_var(instr)
        if target is not None:
            defs[target.name] += 1
    for header, body in sorted(natural_loops(blocks),
                               key=lambda hb: len(hb[1])):
        head = blocks[header]
        before = header - 1
        if not head.labels or (before >= 0 and before in body and
                               blocks[before].falls_through):
            continue
        loop_instrs = [i for b in sorted(body) for i in blocks[b].instrs]
        has_call = any(i.op == "call" for i in loop_instrs)
        loop_defs: Counter = Counter()
        for instr in loop_instrs:
            target = defined_var(instr)
            if target is not None:
                loop_defs[target.name] += 1
        # basic induction variables:  i = i +/- c   (the only def of i)
        updates: Dict[str, tuple] = {}
        for instr in loop_instrs:
            if instr.op in ("add", "sub") and instr.type == "INT" and \
                    isinstance(instr.arg1, Var) and \
                    instr.result.name == instr.arg1.name and \
                    isinstance(instr.arg2, Const) and \
                    loop_defs[instr.result.name] == 1 and \
                    not (has_call and instr.result.name in global_names):
                step = instr.arg2.value if instr.op == "add" \
                    else -instr.arg2.value
                updates[instr.result.name] = (instr, step)
        for b in sorted(body):
            block = blocks[b]
            for pos, instr in enumerate(block.instrs):
                if instr.op != "mul" or instr.type != "INT" or \
                        not instr.result.temp or \
                        defs[instr.result.name] != 1:
                    continue
                a, k = instr.arg1, instr.arg2
                if isinstance(a, Const):
                    a, k = k, a
                if not (isinstance(a, Var) and a.name in updates and
                        isinstance(k, Const)):
                    continue
                if not _uses_stay_local(code, block, pos, a.name):
                    continue
                update, step = updates[a.name]
                return _apply_reduction(blocks, header, body, instr, update,
                                        step * k.value, labels, counts)
    return None


def _uses_stay_local(code: List[Instr], block: BasicBlock, pos: int,
                     induction: str) -> bool:
    """All uses of the temp are later in ``block``, before ``induction``
    is assigned again."""
    temp = block.instrs[pos].result.name
    total = sum(1 for i in code for v in used_vars(i) if v.name == temp)
    seen = 0
    for instr in block.instrs[pos + 1:]:
        seen += sum(1 for v in used_vars(instr) if v.name == temp)
        target = defined_var(instr)
        if target is not None and target.name == induction:
            break
    return seen == total


def _apply_reduction(blocks: List[BasicBlock], header: int, body: Set[int],
                     mul: Instr, update: Instr, delta: int,
                     labels: _LabelMaker, counts: Counter) -> List[Instr]:
    temp = mul.result
    pre = labels.new()
    header_labels = set(blocks[header].labels)
    new_code: List[Instr] = []
    for block in blocks:
        if block.index == header:
            new_code.append(Instr("label", result=pre))
            new_code.append(copy.copy(mul))         # t = i * k, once
        for instr in block.instrs:
            if instr is mul:
                continue
            if block.index not in body and instr.op in JUMPS and \
                    instr.result in header_labels:
                instr = replace(instr, result=pre)
            new_code.append(instr)
            if instr is update:
                op = "add" if delta >= 0 else "sub"
                new_code.append(Instr(op, temp, Const(abs(delta), "INT"),
                                      temp, type="INT", line=update.line))
    counts["strength reduction"] += 1
    return new_code


def reduce_induction_variables(code: List[Instr], labels: _LabelMaker,
                               counts: Counter,
                               global_names: Set[str]) -> List[Instr]:
    for _ in range(MAX_ROUNDS):
        new = _reduce_one_loop(code, labels, counts, global_names)
        if new is None:
            break
        code = new
    return code


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

def _listing(code: List[Instr]) -> List[str]:
    return [str(i) for i in code]


def optimize_function(func: TACFunction, global_names: Set[str],
                      counts: Counter, labels: _LabelMaker) -> int:
    """Optimize one function in place; return the number of rounds."""
    code = [copy.copy(i) for i in func.code]
    rounds = 0
    for rounds in range(1, MAX_ROUNDS + 1):
        before = _listing(code)
        code = optimize_jumps(code, counts)
        blocks = build_blocks(code)
        for block in blocks:
            block.instrs = optimize_block(block.instrs, global_names, counts)
        code = flatten(blocks)
        code = coalesce_copies(code, counts)
        code = eliminate_dead_code(code, global_names, counts)
        code = hoist_loop_invariants(code, labels, counts, global_names)
        code = reduce_induction_variables(code, labels, counts, global_names)
        code = optimize_jumps(code, counts)
        if _listing(code) == before:
            break
    func.code = code
    # Forget variables that no longer appear anywhere.
    still_used = {v.name for i in code for v in used_vars(i)} | \
        {d.name for i in code if (d := defined_var(i)) is not None} | \
        {i.result.name for i in code if i.op == "store"} | \
        {i.arg1.name for i in code if i.op == "load"}
    func.locals = {n: info for n, info in func.locals.items()
                   if n in still_used}
    return rounds


def optimize(program: TACProgram) -> OptimizationResult:
    """Return an optimized copy of ``program`` and a report."""
    optimized = copy.deepcopy(program)
    report = OptimizationReport()
    global_names = {n for n, info in program.globals.items()
                    if not info.is_array}
    labels = _LabelMaker()
    for func in optimized.functions:
        report.before[func.name] = _count(func.code)
        rounds = optimize_function(func, global_names, report.counts, labels)
        report.rounds = max(report.rounds, rounds)
        report.after[func.name] = _count(func.code)
    return OptimizationResult(optimized, report)


def format_optimized(result: OptimizationResult) -> str:
    return format_tac(result.program) + "\n" + result.report.format()
