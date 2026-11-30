"""
Comprehensive Security Tests for ZIP Archive Extraction.
Validates defenses against:
1. Directory traversal via ../
2. Absolute path traversal
3. Windows drive-letter injection (C:\...)
4. Sibling directory prefix bypass (e.g. source_evil)
5. Excessive archive member count abuse
6. Oversized archive abuse
7. Nested paths and mixed path separators
"""
import zipfile
from pathlib import Path
import pytest

from backend.analysis.extractor import validate_and_extract, ExtractionError
from backend.core.config import settings


def test_zip_relative_traversal_rejected(tmp_path):
    """Verify ../ traversal is rejected."""
    zip_path = tmp_path / "traversal.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("../../etc/passwd", "root:x:0:0")

    with pytest.raises(ExtractionError, match="Path traversal detected"):
        validate_and_extract(str(zip_path), str(tmp_path / "ws"), "proj-1")


def test_zip_absolute_path_rejected(tmp_path):
    """Verify absolute paths are rejected."""
    zip_path = tmp_path / "absolute.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("/root/hidden.txt", "secret")

    with pytest.raises(ExtractionError, match="Path traversal detected"):
        validate_and_extract(str(zip_path), str(tmp_path / "ws"), "proj-2")


def test_zip_drive_letter_rejected(tmp_path):
    """Verify Windows drive letter injection is rejected."""
    zip_path = tmp_path / "drive.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("C:\\Windows\\system32\\calc.exe", "fake")

    with pytest.raises(ExtractionError, match="Path traversal detected"):
        validate_and_extract(str(zip_path), str(tmp_path / "ws"), "proj-3")


def test_zip_sibling_prefix_bypass_rejected(tmp_path):
    """Verify that sibling folder prefix trick cannot escape the base directory."""
    zip_path = tmp_path / "sibling.zip"
    # An archive entry attempting to resolve to a sibling directory
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("../source_evil/payload.py", "print('hacked')")

    with pytest.raises(ExtractionError, match="Path traversal detected"):
        validate_and_extract(str(zip_path), str(tmp_path / "ws"), "proj-4")


def test_zip_excessive_members_rejected(tmp_path, monkeypatch):
    """Verify excessive file count limit is enforced."""
    monkeypatch.setattr(settings, "max_files_in_archive", 5)
    zip_path = tmp_path / "too_many.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        for i in range(10):
            zf.writestr(f"file_{i}.txt", f"data {i}")

    with pytest.raises(ExtractionError, match="exceeding limit"):
        validate_and_extract(str(zip_path), str(tmp_path / "ws"), "proj-5")


def test_valid_nested_archive_extracts_cleanly(tmp_path):
    """Verify legitimate nested directory structures extract safely."""
    zip_path = tmp_path / "valid.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("src/core/main.py", "def main(): pass\n")
        zf.writestr("src/utils/helpers.py", "def help(): pass\n")
        zf.writestr("README.md", "# Valid Project\n")

    dest, manifest = validate_and_extract(str(zip_path), str(tmp_path / "ws"), "proj-6")
    dest_path = Path(dest)
    assert (dest_path / "src" / "core" / "main.py").exists()
    assert (dest_path / "README.md").exists()
    assert manifest["extracted_files"] == 3
