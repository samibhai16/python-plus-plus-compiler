"""Web interface for the Python++ compiler.

Run locally with:
    streamlit run app.py

The page does not change the compiler. It saves the code typed in the
browser to a temporary .pypp file and runs ``main.py`` on it (the same
command you would type in a terminal), then shows the output of each phase.
Each run has a time limit, so a program with an infinite loop cannot freeze
the website.

External library: Streamlit (https://streamlit.io) is used only for this
web page.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent
EXAMPLES_DIR = PROJECT_ROOT / "examples"
TIME_LIMIT = 15        # seconds allowed for one compiler run
MAX_CODE_SIZE = 50_000  # characters

# Compiler options shown as checkboxes: (option, label, checked by default)
PHASE_OPTIONS = [
    ("--tokens", "Phase 2 - Tokens", True),
    ("--ast", "Phase 3/4 - AST", True),
    ("--symbols", "Phase 4 - Symbol table", True),
    ("--tac", "Phase 5 - Three-address code", True),
    ("--quads", "Phase 5 - Quadruples", False),
    ("--triples", "Phase 5 - Triples", False),
    ("--indirect", "Phase 5 - Indirect triples", False),
    ("--blocks", "Phase 6 - Basic blocks / flow graph", False),
    ("--dag", "Phase 6 - DAGs", False),
    ("--opt", "Phase 6 - Optimized TAC", True),
    ("--asm", "Phase 7 - Target code", True),
]

# Parsing-technique demonstrations: label -> command arguments
STUDY_DEMOS = {
    "FIRST / FOLLOW sets and LL(1) check": ["parser_study/first_follow.py"],
    "LL(1) table and predictive parse trace": ["parser_study/ll1_table.py"],
    "LR(0), SLR(1), CLR(1), LALR(1) tables": ["parser_study/lr_tables.py"],
    "Dangling-else grammar under LR methods":
        ["parser_study/lr_tables.py", "--grammar", "dangling-else"],
    "Python++ grammar G1 under all LR methods":
        ["parser_study/lr_tables.py", "--grammar", "g1", "--summary"],
    "S-attributed and L-attributed definitions": ["parser_study/sdd_demo.py"],
}


def run_python(args: list[str]) -> tuple[str, int | None]:
    """Run a Python script of the project and return (output, exit code).

    The exit code is None when the run was stopped by the time limit.
    """
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    try:
        done = subprocess.run(
            [sys.executable, *args], cwd=PROJECT_ROOT, env=env,
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=TIME_LIMIT, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return (f"Stopped: the run took longer than {TIME_LIMIT} seconds "
                "(is there an infinite loop?)."), None
    return done.stdout + done.stderr, done.returncode


def compile_code(code: str, options: list[str], input_data: str) -> tuple[str, int | None]:
    """Save the code and its input to temporary files and run main.py."""
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "program.pypp"
        source.write_text(code, encoding="utf-8")
        args = ["main.py", str(source), *options]
        if "--run" in options or "--run-tac" in options:
            data = Path(tmp) / "input.txt"
            data.write_text(input_data, encoding="utf-8")
            args += ["--input", str(data)]
        output, code_ = run_python(args)
        # Show "program.pypp" instead of the long temporary path.
        return output.replace(str(source), "program.pypp"), code_


def split_sections(output: str) -> list[tuple[str, str]]:
    """Split the compiler output at its '=== title ===' headings."""
    parts = re.split(r"^=== (.+?) ===$", output, flags=re.MULTILINE)
    sections = []
    if parts[0].strip():
        sections.append(("Messages", parts[0].strip()))
    for title, body in zip(parts[1::2], parts[2::2]):
        sections.append((title, body.strip("\n")))
    return sections


def example_files() -> dict[str, str]:
    files = sorted(EXAMPLES_DIR.glob("*.pypp"))
    return {f.name: f.read_text(encoding="utf-8") for f in files}


# --------------------------------------------------------------------------
# Page
# --------------------------------------------------------------------------

st.set_page_config(page_title="Python++ Compiler", layout="wide")
st.title("Python++ Compiler")
st.caption("CS 4031 Compiler Construction - all seven phases, from source "
           "code to target code for a simulated register machine.")

compiler_tab, study_tab, about_tab = st.tabs(
    ["Compiler", "Parsing techniques", "About"])

with compiler_tab:
    examples = example_files()
    names = list(examples)
    default = names.index("hello.pypp") if "hello.pypp" in names else 0
    chosen = st.selectbox("Load an example program", names, index=default)

    # Replace the editor text when a different example is picked.
    if st.session_state.get("loaded_example") != chosen:
        st.session_state["code"] = examples[chosen]
        st.session_state["loaded_example"] = chosen

    left, right = st.columns([3, 2])
    with left:
        code = st.text_area("Python++ source code", key="code", height=380)
    with right:
        st.markdown("**Phases to show**")
        options = []
        cols = st.columns(2)
        for i, (flag, label, on) in enumerate(PHASE_OPTIONS):
            if cols[i % 2].checkbox(label, value=on, key=flag):
                options.append(flag)
        mode = st.radio(
            "Run the program",
            ["Do not run", "Run target code (--run)",
             "Run TAC interpreter (--run-tac)"], index=1)
        no_opt = st.checkbox("Skip optimization (--no-opt)")
        input_data = st.text_area(
            "Input for INPUT statements (one value per line)", height=100)

    if mode.startswith("Run target"):
        options.append("--run")
    elif mode.startswith("Run TAC"):
        options.append("--run-tac")
    if no_opt:
        options.append("--no-opt")

    if st.button("Compile", type="primary"):
        if not code.strip():
            st.warning("Type or load a program first.")
        elif len(code) > MAX_CODE_SIZE:
            st.error(f"The program is too long (limit {MAX_CODE_SIZE} characters).")
        else:
            if not options:
                st.info("No phase selected: the compiler shows all main phases.")
            with st.spinner("Compiling..."):
                output, exit_code = compile_code(code, options, input_data)
            st.code("python main.py program.pypp " + " ".join(options),
                    language="bash")
            if exit_code == 0:
                st.success("Compiled successfully.")
            elif exit_code == 1:
                st.error("Lexical, syntax or semantic errors found - see "
                         "Messages / Summary below.")
            elif exit_code == 3:
                st.error("Runtime error while running the program.")
            elif exit_code is None:
                st.error("The run was stopped by the time limit.")
            else:
                st.error(f"The compiler stopped with exit code {exit_code}.")

            sections = split_sections(output)
            if len(sections) > 1:
                tabs = st.tabs([title for title, _ in sections])
                for tab, (_, body) in zip(tabs, sections):
                    tab.code(body or "(empty)", language=None)
            else:
                st.code(output or "(no output)", language=None)
            with st.expander("Full output as text"):
                st.code(output, language=None)

with study_tab:
    st.write("Demonstrations of the parsing methods, using grammars G1 and "
             "G2 from the language specification.")
    demo = st.selectbox("Demonstration", list(STUDY_DEMOS))
    if st.button("Run demonstration"):
        with st.spinner("Running..."):
            output, _ = run_python(STUDY_DEMOS[demo])
        st.code("python " + " ".join(STUDY_DEMOS[demo]), language="bash")
        st.code(output, language=None)

with about_tab:
    readme = PROJECT_ROOT / "README.md"
    if readme.exists():
        st.markdown(readme.read_text(encoding="utf-8"))
