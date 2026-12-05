"""Web interface for the Python++ compiler.

Run locally with:
    python -m streamlit run app.py

The page does not change the compiler. It saves the code typed in the
browser to a temporary .pypp file and runs ``main.py`` on it (the same
command you would type in a terminal), then shows the output of each phase.
Each run has a time limit, so a program with an infinite loop cannot freeze
the website.

Layout
    Header   - title, subtitle and badges (shown on every page)
    Pages    - Compiler, Parsing techniques, About (navigation bar at the top)
    Sidebar  - the compiler settings (only on the Compiler page)
    Footer   - project name and "Built with Streamlit"

Colours and fonts for light and dark mode are set in .streamlit/config.toml.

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

# Compiler options shown as checkboxes, grouped by compiler phase.
# Each entry is (command-line option, label, checked by default).
PHASE_GROUPS = {
    "Front end (phases 2-4)": [
        ("--tokens", "Tokens", True),
        ("--ast", "Abstract syntax tree", True),
        ("--symbols", "Symbol table", True),
    ],
    "Intermediate code (phase 5)": [
        ("--tac", "Three-address code", True),
        ("--quads", "Quadruples", False),
        ("--triples", "Triples", False),
        ("--indirect", "Indirect triples", False),
    ],
    "Optimization (phase 6)": [
        ("--blocks", "Basic blocks / flow graph", False),
        ("--dag", "DAGs", False),
        ("--opt", "Optimized TAC", True),
    ],
    "Code generation (phase 7)": [
        ("--asm", "Target code", True),
    ],
}

# How the compiled program is run: label -> extra option ("" = do not run)
RUN_MODES = {
    "Run target code": "--run",
    "Run TAC interpreter": "--run-tac",
    "Do not run": "",
}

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

# All custom CSS is kept here. Colours come from the theme in
# .streamlit/config.toml, so these rules only use neutral greys and work in
# both light and dark mode.
CUSTOM_CSS = """
<style>
/* Code editor: use the monospace code font. */
.st-key-code textarea {
    font-family: "Source Code Pro", monospace;
    font-size: 0.9rem;
}
/* Small grey heading above each group of phase checkboxes. */
.group-title {
    font-size: 0.8rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    opacity: 0.65;
    margin: 0.6rem 0 0.1rem 0;
}
/* Footer at the bottom of every page. */
.footer {
    margin-top: 3rem;
    padding-top: 1rem;
    border-top: 1px solid rgba(128, 128, 128, 0.25);
    text-align: center;
    font-size: 0.85rem;
    opacity: 0.7;
}
</style>
"""


# --------------------------------------------------------------------------
# Running the compiler (unchanged behaviour: main.py in a subprocess)
# --------------------------------------------------------------------------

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


# --------------------------------------------------------------------------
# Reading the compiler output
# --------------------------------------------------------------------------

def split_sections(output: str) -> list[tuple[str, str]]:
    """Split the compiler output at its '=== title ===' headings."""
    parts = re.split(r"^=== (.+?) ===$", output, flags=re.MULTILINE)
    sections = []
    if parts[0].strip():
        sections.append(("Messages", parts[0].strip()))
    for title, body in zip(parts[1::2], parts[2::2]):
        sections.append((title, body.strip("\n")))
    return sections


def parse_summary(output: str) -> dict[str, int] | None:
    """Read the numbers from the 'Summary:' line printed by main.py.

    Example line:
      Summary: 8 tokens, 0 lexical error(s), 0 syntax error(s),
      0 semantic error(s), 0 warning(s), 2 TAC instructions
      (2 after optimization), 9 target instructions

    The TAC and target numbers are missing when the program has errors.
    Returns None when there is no Summary line.
    """
    match = re.search(r"^Summary: (.*)$", output, flags=re.MULTILINE)
    if not match:
        return None
    line = match.group(1)

    def number(pattern: str) -> int | None:
        found = re.search(pattern, line)
        return int(found.group(1)) if found else None

    return {
        "tokens": number(r"(\d+) tokens"),
        "errors": sum(number(rf"(\d+) {kind} error") or 0
                      for kind in ("lexical", "syntax", "semantic")),
        "warnings": number(r"(\d+) warning"),
        "tac": number(r"(\d+) TAC instructions"),
        "tac_opt": number(r"\((\d+) after optimization\)"),
        "target": number(r"(\d+) target instructions"),
    }


def error_lines(output: str) -> list[str]:
    """Return the '[... Error] ...' messages from the output."""
    return re.findall(r"^\[[A-Za-z ]*Error\].*$", output, flags=re.MULTILINE)


def example_files() -> dict[str, str]:
    files = sorted(EXAMPLES_DIR.glob("*.pypp"))
    return {f.name: f.read_text(encoding="utf-8") for f in files}


# --------------------------------------------------------------------------
# Parts of the page
# --------------------------------------------------------------------------

def show_header() -> None:
    """Title, subtitle and badges at the top of every page."""
    st.title("Python++ Compiler")
    st.caption("All seven phases of a compiler, from source code to target "
               "code for a simulated register machine.")
    with st.container(horizontal=True, gap="small"):
        st.badge("7 phases", icon=":material/layers:", color="primary")
        st.badge("CS 4031 Compiler Construction", icon=":material/school:",
                 color="violet")
        st.badge("Pure Python compiler", icon=":material/code:", color="gray")


def show_footer() -> None:
    st.markdown('<div class="footer">Python++ Compiler · CS 4031 Compiler '
                'Construction · Built with Streamlit</div>',
                unsafe_allow_html=True)


def sidebar_settings(examples: dict[str, str]) -> tuple[list[str], str]:
    """Draw the compiler settings in the sidebar.

    Returns the list of command-line options and the program input.
    """
    sb = st.sidebar
    sb.header("Settings")

    # 1. Example picker: loading an example replaces the editor text.
    names = list(examples)
    default = names.index("hello.pypp") if "hello.pypp" in names else 0
    chosen = sb.selectbox("Example program", names, index=default)
    if st.session_state.get("loaded_example") != chosen:
        st.session_state["code"] = examples[chosen]
        st.session_state["loaded_example"] = chosen
        st.session_state.pop("result", None)  # old result is for old code

    # 2. Phase checkboxes, grouped by phase.
    sb.subheader("Phases to show")
    options = []
    for group, phases in PHASE_GROUPS.items():
        sb.markdown(f'<div class="group-title">{group}</div>',
                    unsafe_allow_html=True)
        for flag, label, on in phases:
            if sb.checkbox(label, value=on, key=flag, help=f"Option {flag}"):
                options.append(flag)

    # 3. Run mode, optimization switch and program input.
    sb.subheader("Run")
    mode = sb.radio("Run the program", list(RUN_MODES),
                    help="--run uses the target machine, --run-tac the "
                         "TAC interpreter.")
    if RUN_MODES[mode]:
        options.append(RUN_MODES[mode])
    if sb.checkbox("Skip optimization (--no-opt)"):
        options.append("--no-opt")
    input_data = sb.text_area(
        "Program input (one value per line)", height=110,
        disabled=not RUN_MODES[mode],
        help="Values read by INPUT statements.")

    # 4. Appearance. Streamlit has no command to change the theme from
    #    Python, so the switch lives in Streamlit's own main menu.
    sb.divider()
    current = "Dark" if st.context.theme.type == "dark" else "Light"
    sb.caption(f":material/contrast: **{current} mode.** To switch, open "
               "the **⋮** menu at the top right and choose **Light**, "
               "**Dark** or **System**.")
    return options, input_data


def show_status(exit_code: int | None, output: str) -> None:
    """Coloured status bar for the result of a run."""
    if exit_code == 0:
        st.success("Compiled successfully.", icon=":material/check_circle:")
    elif exit_code == 1:
        st.error("Lexical, syntax or semantic errors found.",
                 icon=":material/error:")
    elif exit_code == 3:
        st.error("Runtime error while running the program.",
                 icon=":material/bug_report:")
    elif exit_code is None:
        st.warning(f"Stopped by the time limit ({TIME_LIMIT} seconds).",
                   icon=":material/timer_off:")
    else:
        st.error(f"The compiler stopped with exit code {exit_code}.",
                 icon=":material/error:")

    # List the error messages right under the status bar.
    errors = error_lines(output)
    if errors:
        st.code("\n".join(errors), language=None)
    if exit_code == 3 and "no more input" in output:
        st.info("This program reads input: type the values in "
                "**Program input** in the sidebar and compile again.",
                icon=":material/keyboard:")


def show_summary(summary: dict[str, int] | None) -> None:
    """Row of numbers taken from the 'Summary:' line."""
    if summary is None:
        return

    def shown(value: int | None) -> str:
        return "–" if value is None else str(value)  # "–" = not produced

    cols = st.columns(5)
    cols[0].metric("Tokens", shown(summary["tokens"]), border=True)
    cols[1].metric("Errors", shown(summary["errors"]), border=True,
                   help=f"Warnings: {shown(summary['warnings'])}")
    cols[2].metric("TAC instructions", shown(summary["tac"]), border=True)
    cols[3].metric("After optimization", shown(summary["tac_opt"]),
                   border=True)
    cols[4].metric("Target instructions", shown(summary["target"]),
                   border=True)


def show_result(result: dict) -> None:
    """Status bar, summary row, one tab per phase and a download button."""
    output, exit_code = result["output"], result["exit_code"]
    st.subheader("Result")
    show_status(exit_code, output)
    show_summary(parse_summary(output))
    st.code(result["command"], language="bash")

    sections = split_sections(output)
    if len(sections) > 1:
        tabs = st.tabs([title for title, _ in sections])
        for tab, (_, body) in zip(tabs, sections):
            tab.code(body or "(empty)", language=None)
    else:
        st.code(output or "(no output)", language=None)

    st.download_button(
        "Download output", data=output, file_name="pypp_output.txt",
        mime="text/plain", icon=":material/download:",
        on_click="ignore")  # do not rerun the page when downloading


# --------------------------------------------------------------------------
# Pages
# --------------------------------------------------------------------------

def compiler_page() -> None:
    examples = example_files()
    options, input_data = sidebar_settings(examples)

    code = st.text_area("Python++ source code", key="code", height=400)

    if st.button("Compile", type="primary", icon=":material/play_arrow:"):
        if not code.strip():
            st.warning("Type or load a program first.")
        elif len(code) > MAX_CODE_SIZE:
            st.error(f"The program is too long (limit {MAX_CODE_SIZE} "
                     "characters).")
        else:
            if not options:
                st.info("No phase selected: the compiler shows all main "
                        "phases.")
            with st.spinner("Compiling..."):
                output, exit_code = compile_code(code, options, input_data)
            # Keep the result so it stays visible when other widgets are used.
            st.session_state["result"] = {
                "output": output,
                "exit_code": exit_code,
                "command": "python main.py program.pypp " + " ".join(options),
            }

    if "result" in st.session_state:
        show_result(st.session_state["result"])


def study_page() -> None:
    st.subheader("Parsing techniques")
    st.write("Demonstrations of the parsing methods, using grammars G1 and "
             "G2 from the language specification.")
    demo = st.selectbox("Demonstration", list(STUDY_DEMOS))
    if st.button("Run demonstration", type="primary",
                 icon=":material/play_arrow:"):
        with st.spinner("Running..."):
            output, _ = run_python(STUDY_DEMOS[demo])
        st.code("python " + " ".join(STUDY_DEMOS[demo]), language="bash")
        st.code(output, language=None)


def about_page() -> None:
    readme = PROJECT_ROOT / "README.md"
    if readme.exists():
        text = readme.read_text(encoding="utf-8")
        # The page header already shows the title, so skip the README's
        # first "# Python++ Compiler" line.
        if text.startswith("# "):
            text = text.split("\n", 1)[1]
        st.markdown(text)


# --------------------------------------------------------------------------
# Main: page setup, navigation, header, the chosen page, footer
# --------------------------------------------------------------------------

st.set_page_config(page_title="Python++ Compiler", page_icon=":material/memory:",
                   layout="wide")
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

page = st.navigation(
    [st.Page(compiler_page, title="Compiler", icon=":material/terminal:",
             default=True),
     st.Page(study_page, title="Parsing techniques",
             icon=":material/account_tree:", url_path="parsing-techniques"),
     st.Page(about_page, title="About", icon=":material/info:",
             url_path="about")],
    position="top")

show_header()
page.run()
show_footer()
