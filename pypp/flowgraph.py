"""Basic blocks, flow graphs and DAGs for three-address code (Phase 6).

**Basic block** - a maximal straight-line piece of code: control enters
only at its first instruction and leaves only at its last one.  Blocks are
found with the *leader* algorithm:

1. the first instruction is a leader;
2. every label (jump target) is a leader;
3. every instruction right after a jump or return is a leader.

Each block runs from one leader up to (not including) the next one.

**Flow graph** - the blocks are nodes; there is an edge B1 -> B2 if control
can go from the end of B1 to the start of B2 (a jump or falling through).

**DAG** of a block - a directed acyclic graph where leaves are the initial
values of variables (``b0``) or constants and interior nodes are
operators.  Identical sub-expressions share one node, which is how common
sub-expressions are found; the identifiers attached to a node are the
variables holding that value at the end of the block.

Also provides the operand / definition helpers the optimizer uses.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set

from .tac import (BINARY_OPS, CONVERSIONS, RELATIONAL_OPS, SYMBOLS,
                  Instr, Var)

JUMPS = frozenset({"goto", "ifrel", "iftrue", "iffalse"})
CONDITIONAL_JUMPS = frozenset({"ifrel", "iftrue", "iffalse"})

#: Instructions that compute a value from their operands and nothing else.
PURE_OPS = frozenset(BINARY_OPS | RELATIONAL_OPS | set(CONVERSIONS)
                     | {"concat", "neg", "not", "copy"})


# ---------------------------------------------------------------------------
# Operand helpers
# ---------------------------------------------------------------------------

def operand_fields(instr: Instr) -> List[str]:
    """Names of the instruction fields that hold *read* operands."""
    op = instr.op
    if op in ("copy", "neg", "not", "param", "print", "return",
              "iftrue", "iffalse") or op in CONVERSIONS:
        return ["arg1"]
    if op in BINARY_OPS or op in RELATIONAL_OPS or op in ("concat",
                                                         "ifrel"):
        return ["arg1", "arg2"]
    if op == "load":
        return ["arg2"]                   # arg1 is the array itself
    if op == "store":
        return ["arg1", "arg2"]           # index and value
    return []


def used_vars(instr: Instr) -> List[Var]:
    """Scalar variables read by the instruction."""
    return [v for f in operand_fields(instr)
            if isinstance(v := getattr(instr, f), Var)]


def defined_var(instr: Instr) -> Optional[Var]:
    """The scalar variable written by the instruction, if any."""
    if instr.op in PURE_OPS or instr.op in ("load", "read"):
        return instr.result
    if instr.op == "call":
        return instr.result
    return None


# ---------------------------------------------------------------------------
# Basic blocks and the flow graph
# ---------------------------------------------------------------------------

@dataclass
class BasicBlock:
    index: int
    instrs: List[Instr]
    succ: List[int] = field(default_factory=list)
    pred: List[int] = field(default_factory=list)

    @property
    def labels(self) -> List[str]:
        labels = []
        for instr in self.instrs:
            if instr.op != "label":
                break
            labels.append(instr.result)
        return labels

    @property
    def last(self) -> Optional[Instr]:
        real = [i for i in self.instrs if i.op != "label"]
        return real[-1] if real else None

    @property
    def falls_through(self) -> bool:
        last = self.last
        return last is None or last.op not in ("goto", "return")

    @property
    def name(self) -> str:
        return f"B{self.index}"


def find_leaders(code: List[Instr]) -> List[int]:
    leaders = {0} if code else set()
    for i, instr in enumerate(code):
        if instr.op == "label":
            leaders.add(i)
        if (instr.op in JUMPS or instr.op == "return") and i + 1 < len(code):
            leaders.add(i + 1)
    # consecutive labels belong to one block
    result = []
    for i in sorted(leaders):
        if result and i == result[-1] + 1 and code[i - 1].op == "label" \
                and code[i].op == "label":
            continue
        result.append(i)
    return result


def build_blocks(code: List[Instr]) -> List[BasicBlock]:
    """Partition ``code`` into basic blocks and connect the flow graph."""
    leaders = find_leaders(code)
    blocks = [BasicBlock(n, code[start:end])
              for n, (start, end) in enumerate(
                  zip(leaders, leaders[1:] + [len(code)]))]
    label_block: Dict[str, int] = {}
    for block in blocks:
        for label in block.labels:
            label_block[label] = block.index
    for block in blocks:
        last = block.last
        targets = []
        if last is not None and last.op in JUMPS:
            targets.append(label_block[last.result])
        if block.falls_through and block.index + 1 < len(blocks):
            targets.append(block.index + 1)
        for t in targets:
            if t not in block.succ:
                block.succ.append(t)
                blocks[t].pred.append(block.index)
    return blocks


def flatten(blocks: List[BasicBlock]) -> List[Instr]:
    return [instr for block in blocks for instr in block.instrs]


def reachable(blocks: List[BasicBlock]) -> Set[int]:
    seen: Set[int] = set()
    stack = [0] if blocks else []
    while stack:
        n = stack.pop()
        if n in seen:
            continue
        seen.add(n)
        stack.extend(blocks[n].succ)
    return seen


def instr_uses(instr: Instr, global_names: Set[str]) -> Set[str]:
    """Variables an instruction may read (calls/returns read globals)."""
    names = {v.name for v in used_vars(instr)}
    if instr.op in ("call", "return"):
        names |= global_names      # callee / caller may read globals
    return names


def liveness(blocks: List[BasicBlock],
             global_names: Set[str]) -> Dict[int, Set[str]]:
    """Live-variable analysis; returns ``live_out`` of every block.

    ``live_in(B) = use(B) U (live_out(B) - def(B))`` and
    ``live_out(B) = U live_in(S)`` over successors S, iterated until
    nothing changes.  Global variables are live when a function ends.
    """
    use: Dict[int, Set[str]] = {}
    define: Dict[int, Set[str]] = {}
    for block in blocks:
        u: Set[str] = set()
        d: Set[str] = set()
        for instr in block.instrs:
            u |= instr_uses(instr, global_names) - d
            target = defined_var(instr)
            if target is not None:
                d.add(target.name)
        use[block.index], define[block.index] = u, d
    live_in = {b.index: set() for b in blocks}
    live_out = {b.index: set() for b in blocks}
    changed = True
    while changed:
        changed = False
        for block in reversed(blocks):
            out = set(global_names) if not block.succ else set()
            for s in block.succ:
                out |= live_in[s]
            new_in = use[block.index] | (out - define[block.index])
            if out != live_out[block.index] or new_in != live_in[block.index]:
                live_out[block.index], live_in[block.index] = out, new_in
                changed = True
    return live_out


def dominators(blocks: List[BasicBlock]) -> Dict[int, Set[int]]:
    """``dom[n]`` = blocks that appear on every path from the entry to n."""
    nodes = sorted(reachable(blocks))
    everything = set(nodes)
    dom = {n: set(everything) for n in nodes}
    if nodes:
        dom[0] = {0}
    changed = True
    while changed:
        changed = False
        for n in nodes:
            if n == 0:
                continue
            preds = [p for p in blocks[n].pred if p in dom]
            new = set.intersection(*(dom[p] for p in preds)) if preds \
                else set()
            new = new | {n}
            if new != dom[n]:
                dom[n] = new
                changed = True
    return dom


def natural_loops(blocks: List[BasicBlock]) -> List[tuple]:
    """``(header, body)`` for every back edge ``t -> h`` (h dominates t)."""
    dom = dominators(blocks)
    loops = []
    for t in dom:
        for h in blocks[t].succ:
            if h in dom.get(t, ()):
                body = {h, t}
                stack = [t]
                while stack:
                    n = stack.pop()
                    for p in blocks[n].pred:
                        if p not in body and p in dom:
                            body.add(p)
                            stack.append(p)
                loops.append((h, body))
    return loops


def format_flow_graph(name: str, code: List[Instr]) -> str:
    blocks = build_blocks(code)
    lines = [f"{name}: {len(blocks)} basic blocks"]
    loops = natural_loops(blocks)
    for block in blocks:
        succ = ", ".join(f"B{s}" for s in block.succ) or "exit"
        pred = ", ".join(f"B{p}" for p in block.pred) or "entry" \
            if block.index == 0 or block.pred else "none (unreachable)"
        lines.append(f"  {block.name}  (pred: {pred}; succ: {succ})")
        for instr in block.instrs:
            text = f"{instr.result}:" if instr.op == "label" \
                else f"    {instr}"
            lines.append(f"    {text}")
    for header, body in loops:
        members = ", ".join(f"B{b}" for b in sorted(body))
        lines.append(f"  loop: header B{header}, blocks {{{members}}}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# DAG of a basic block
# ---------------------------------------------------------------------------

@dataclass
class DAGNode:
    id: int
    label: str                       # operator, constant, or 'x0'
    children: List[int] = field(default_factory=list)
    ids: List[str] = field(default_factory=list)   # attached variables


@dataclass
class DAG:
    nodes: List[DAGNode] = field(default_factory=list)
    effects: List[str] = field(default_factory=list)   # other instructions

    @property
    def shared(self) -> List[DAGNode]:
        """Interior nodes used more than once (common sub-expressions)."""
        counts: Dict[int, int] = {}
        for node in self.nodes:
            for c in node.children:
                counts[c] = counts.get(c, 0) + 1
        return [n for n in self.nodes if n.children and
                counts.get(n.id, 0) > 1]


def build_dag(instrs: List[Instr]) -> DAG:
    """Build the DAG of one basic block (spec 28.5)."""
    dag = DAG()
    current: Dict[str, int] = {}          # variable -> node holding value
    lookup: Dict[tuple, int] = {}         # (label, children) -> node

    def leaf(operand) -> int:
        if isinstance(operand, Var):
            if operand.name in current:
                return current[operand.name]
            key = ("leaf", operand.name + "0")
        else:
            key = ("leaf", str(operand))
        if key not in lookup:
            node = DAGNode(len(dag.nodes), key[1])
            dag.nodes.append(node)
            lookup[key] = node.id
        return lookup[key]

    def attach(name: str, node_id: int) -> None:
        old = current.get(name)
        if old is not None and name in dag.nodes[old].ids:
            dag.nodes[old].ids.remove(name)
        current[name] = node_id
        dag.nodes[node_id].ids.append(name)

    for instr in instrs:
        if instr.op == "label":
            continue
        if instr.op == "copy":
            attach(instr.result.name, leaf(instr.arg1))
            continue
        if instr.op in PURE_OPS or instr.op == "load":
            if instr.op == "load":
                children = [leaf(instr.arg1), leaf(instr.arg2)]
                label = "=[]"
            else:
                children = [leaf(getattr(instr, f))
                            for f in operand_fields(instr)]
                label = SYMBOLS.get(instr.op) or CONVERSIONS.get(instr.op) \
                    or instr.op
            if instr.op in ("add", "mul", "eq", "ne"):
                children = sorted(children)
            key = (label, tuple(children))
            if key not in lookup:
                node = DAGNode(len(dag.nodes), label, list(children))
                dag.nodes.append(node)
                lookup[key] = node.id
            attach(instr.result.name, lookup[key])
            continue
        if instr.op in ("store", "call", "read"):
            # These change memory: later array loads must not be shared.
            for k in [k for k in lookup if k[0] == "=[]"]:
                del lookup[k]
            if instr.op == "store":
                for child in ([instr.arg1, instr.arg2]):
                    leaf(child)
            if instr.op in ("call", "read") and instr.result is not None:
                node = DAGNode(len(dag.nodes), str(instr).split(" = ")[-1])
                dag.nodes.append(node)
                attach(instr.result.name, node.id)
                continue
        dag.effects.append(str(instr))
    return dag


def format_dag(dag: DAG) -> List[str]:
    lines = []
    for node in dag.nodes:
        if node.children:
            kids = ", ".join(f"n{c}" for c in node.children)
            text = f"n{node.id}: {node.label} ({kids})"
        else:
            text = f"n{node.id}: {node.label}"
        if node.ids:
            text += f"   [{', '.join(node.ids)}]"
        lines.append(text)
    for effect in dag.effects:
        lines.append(f"then: {effect}")
    shared = dag.shared
    if shared:
        lines.append("shared (common sub-expressions): "
                     + ", ".join(f"n{n.id}" for n in shared))
    return lines


def format_dags(name: str, code: List[Instr]) -> str:
    lines = [f"{name}:"]
    for block in build_blocks(code):
        lines.append(f"  {block.name}:")
        lines += [f"    {line}" for line in format_dag(build_dag(block.instrs))]
    return "\n".join(lines)
