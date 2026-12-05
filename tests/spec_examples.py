"""Read example programs directly from the language specification.

Tests use these helpers so the lexer and parser are always checked against
the programs printed in ``docs/Python++_Language_Specification.md``:

* section 26 - valid example programs (26.1 ... 26.11)
* section 27 - invalid programs labelled L1..L6 (lexical), S1..S11
  (syntax) and M1..M15 (semantic)
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Dict

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = PROJECT_ROOT / "docs" / "Python++_Language_Specification.md"

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _spec_text() -> str:
    return SPEC_PATH.read_text(encoding="utf-8")


def _code_block_after(text: str, start: int) -> str:
    """Return the contents of the first ``` code block after ``start``."""
    open_fence = text.index("```", start)
    body_start = text.index("\n", open_fence) + 1
    close_fence = text.index("```", body_start)
    return text[body_start:close_fence]


def spec_valid_programs() -> Dict[str, str]:
    """Programs from spec section 26 ("Valid Example Programs")."""
    text = _spec_text()
    section = text[text.index("## 26. Valid Example Programs"):
                   text.index("## 27. Invalid Programs")]
    programs = {}
    for match in re.finditer(r"^### (26\.\d+) (.+)$", section, re.MULTILINE):
        programs[f"{match.group(1)} {match.group(2)}"] = _code_block_after(
            section, match.end())
    return programs


def spec_invalid_programs() -> Dict[str, str]:
    """Programs from spec section 27, keyed by label (L1, S3, M7, ...)."""
    text = _spec_text()
    section = text[text.index("## 27. Invalid Programs"):
                   text.index("## 28. Compiler Compatibility")]
    programs = {}
    for match in re.finditer(r"^\*\*([LSM]\d+) – ", section, re.MULTILINE):
        programs[match.group(1)] = _code_block_after(section, match.end())
    return programs
