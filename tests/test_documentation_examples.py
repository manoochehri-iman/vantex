import re
import subprocess
import sys
from pathlib import Path

import pytest

from vantex.languages.detector import LanguageDetector
from vantex.reporting import SECTION_REGISTRY
from vantex.repository.discovery import WarningCode

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
DOCUMENTS = ("README.md", "docs/VANTEX.md", "docs/EXTENSION-GUIDES.md")
PYTHON_BLOCK = re.compile(r"```python\n(.*?)```", re.DOTALL)


def python_examples(document: str) -> list[str]:
    text = (REPOSITORY_ROOT / document).read_text(encoding="utf-8")
    return PYTHON_BLOCK.findall(text)


@pytest.mark.parametrize(
    ("document", "index"),
    [
        (document, index)
        for document in DOCUMENTS
        for index in range(len(python_examples(document)))
    ],
)
def test_python_examples_run(document: str, index: int) -> None:
    example = python_examples(document)[index]

    result = subprocess.run(
        [sys.executable, "-c", example],
        cwd=REPOSITORY_ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    assert result.returncode == 0, result.stderr


def test_language_registry_table_is_in_sync() -> None:
    text = (REPOSITORY_ROOT / "docs/LANGUAGES.md").read_text(
        encoding="utf-8"
    )
    pattern = re.compile(
        r"^\| `([^`]+)` \| (?:code|data|docs) \|",
        re.MULTILINE,
    )
    documented = set(pattern.findall(text))
    registered = {
        definition.name
        for definition in LanguageDetector.LANGUAGE_REGISTRY
    }

    assert documented == registered


def test_report_section_table_is_in_sync() -> None:
    text = (REPOSITORY_ROOT / "docs/VANTEX.md").read_text(
        encoding="utf-8"
    )
    section = text.split("## Report sections", 1)[1].split(
        "## Data model", 1
    )[0]
    documented = set(
        re.findall(r"^\| `([a-z_]+)` \|", section, re.MULTILINE)
    )

    assert documented == {item.name for item in SECTION_REGISTRY}


def test_warning_registry_table_is_in_sync() -> None:
    text = (REPOSITORY_ROOT / "docs/VANTEX.md").read_text(
        encoding="utf-8"
    )
    section = text.split("## Warning registry", 1)[1].split(
        "## Report levels", 1
    )[0]
    documented = set(
        re.findall(r"^\| `([a-z-]+)` \|", section, re.MULTILINE)
    )

    assert documented == {code.value for code in WarningCode}
