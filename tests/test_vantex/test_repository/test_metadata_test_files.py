from pathlib import Path

import pytest

from vantex.repository.discovery import RepositoryDiscovery
from vantex.repository.metadata import RepositoryMetadataAnalyzer


@pytest.mark.parametrize(
    ("relative_path", "expected"),
    [
        ("foo.test.js", True),
        ("foo.spec.ts", True),
        ("FooTest.java", True),
        ("foo_spec.rb", True),
        ("__tests__/component.js", True),
        ("tests/test_main.py", True),
        ("test_helper.py", True),
        ("tests/__init__.py", False),
        ("tests/fixtures/data.json", False),
        ("tests/conftest.py", False),
        ("tests/__mocks__/api.py", False),
        ("tests/helpers.py", False),
        ("tests/helper.py", False),
        ("tests/utils.py", False),
        ("tests/util.py", False),
    ],
)
def test_detect_test_files(
    tmp_path: Path,
    relative_path: str,
    expected: bool,
) -> None:
    file_path = tmp_path / relative_path
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_text("content\n", encoding="utf-8")

    snapshot = RepositoryDiscovery().discover(tmp_path)
    metadata = RepositoryMetadataAnalyzer().analyze(snapshot)

    detected = [file.path for file in metadata.test_files]

    assert detected == ([relative_path] if expected else [])
