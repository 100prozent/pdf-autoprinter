"""Tests für die kollisionssichere Archivierung."""

from pathlib import Path

from pdf_autoprinter.archiver import archive_file


def test_archive_moves_file_into_root_and_subdir(tmp_path: Path) -> None:
    src = tmp_path / "beleg.pdf"
    src.write_bytes(b"%PDF-1.4 test")
    archive_root = tmp_path / "gedruckt"

    dest = archive_file(src, archive_root, subdir="etiketten")

    assert not src.exists()
    assert dest == archive_root / "etiketten" / "beleg.pdf"
    assert dest.read_bytes() == b"%PDF-1.4 test"


def test_archive_avoids_overwriting_existing_file(tmp_path: Path) -> None:
    archive_root = tmp_path / "gedruckt"
    archive_root.mkdir()
    existing = archive_root / "beleg.pdf"
    existing.write_bytes(b"%PDF-1.4 old")

    src1 = tmp_path / "beleg.pdf"
    src1.write_bytes(b"%PDF-1.4 new1")
    dest1 = archive_file(src1, archive_root)

    src2 = tmp_path / "beleg.pdf"
    src2.write_bytes(b"%PDF-1.4 new2")
    dest2 = archive_file(src2, archive_root)

    assert existing.read_bytes() == b"%PDF-1.4 old"
    assert dest1 != existing
    assert dest2 != existing
    assert dest2 != dest1
    assert dest1.read_bytes() == b"%PDF-1.4 new1"
    assert dest2.read_bytes() == b"%PDF-1.4 new2"
