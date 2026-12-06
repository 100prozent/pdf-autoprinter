"""Tests für SumatraPDF-Befehlsbau, Suche und Dry-Run."""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from pdf_autoprinter.config import PrintRule
from pdf_autoprinter.printer import (
    PrintError,
    SumatraPrinter,
    build_sumatra_command,
    build_sumatra_settings,
    find_sumatra_pdf,
)


def test_build_sumatra_settings_appends_copies_once() -> None:
    assert build_sumatra_settings("", 1) == ""
    assert build_sumatra_settings("", 3) == "3x"
    assert build_sumatra_settings("fit, duplex", 2) == "fit,duplex,2x"
    assert build_sumatra_settings("fit, 4x", 2) == "fit,4x"


def test_build_sumatra_command() -> None:
    rule = PrintRule(
        name="Rechnung",
        pattern="*rechnung*",
        printer="HP LaserJet",
        copies=2,
        print_settings="fit,duplex",
    )
    cmd = build_sumatra_command(Path("C:/Tools/SumatraPDF.exe"), Path("C:/dl/r1.pdf"), rule)
    assert cmd == [
        str(Path("C:/Tools/SumatraPDF.exe")),
        "-print-to",
        "HP LaserJet",
        "-silent",
        "-print-settings",
        "fit,duplex,2x",
        str(Path("C:/dl/r1.pdf")),
    ]


def test_find_sumatra_pdf_in_base_dir_and_tools(tmp_path: Path) -> None:
    tools_dir = tmp_path / "tools"
    tools_dir.mkdir()
    exe = tools_dir / "SumatraPDF.exe"
    exe.write_bytes(b"MZ")

    found = find_sumatra_pdf("", base_dir=tmp_path)
    assert found == exe.resolve()


def test_sumatra_printer_dry_run_succeeds_without_exe(tmp_path: Path) -> None:
    pdf = tmp_path / "etikett_1.pdf"
    pdf.write_bytes(b"%PDF-1.4 ok")
    rule = PrintRule(name="Etikett", pattern="*etikett*", printer="Zebra")

    printer = SumatraPrinter(dry_run=True, base_dir=tmp_path)
    printer.print_pdf(pdf, rule)  # Darf keinen Fehler werfen


def test_sumatra_printer_raises_when_exe_missing(tmp_path: Path) -> None:
    pdf = tmp_path / "etikett_1.pdf"
    pdf.write_bytes(b"%PDF-1.4 ok")
    rule = PrintRule(name="Etikett", pattern="*etikett*", printer="Zebra")

    printer = SumatraPrinter(dry_run=False, base_dir=tmp_path)
    with patch("pdf_autoprinter.printer.shutil.which", return_value=None):
        with pytest.raises(PrintError, match="SumatraPDF.exe wurde nicht gefunden"):
            printer.print_pdf(pdf, rule)


def test_sumatra_printer_executes_subprocess(tmp_path: Path) -> None:
    exe = tmp_path / "SumatraPDF.exe"
    exe.write_bytes(b"MZ")
    pdf = tmp_path / "etikett_1.pdf"
    pdf.write_bytes(b"%PDF-1.4 ok")
    rule = PrintRule(name="Etikett", pattern="*etikett*", printer="Zebra", print_settings="noscale")

    printer = SumatraPrinter(sumatra_path=str(exe), dry_run=False)
    mock_result = MagicMock(returncode=0, stdout="", stderr="")
    with patch("pdf_autoprinter.printer.subprocess.run", return_value=mock_result) as mock_run:
        printer.print_pdf(pdf, rule)
        mock_run.assert_called_once()
        args = mock_run.call_args[0][0]
        assert args[0] == str(exe.resolve())
        assert "-print-to" in args
        assert "Zebra" in args
        assert "-silent" in args
