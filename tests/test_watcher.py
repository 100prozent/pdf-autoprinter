"""Tests für Ordnerüberwachung, Pause-Verhalten und End-to-End-Verarbeitung."""

from __future__ import annotations

import time
from pathlib import Path

from pdf_autoprinter.config import AppConfig, PrintRule
from pdf_autoprinter.printer import PrintError
from pdf_autoprinter.watcher import PdfAutoPrintService, PrintEvent, is_candidate_pdf


class FakePrinter:
    def __init__(self, fail_on: str | None = None) -> None:
        self.calls: list[tuple[str, str, str]] = []
        self.fail_on = fail_on

    def print_pdf(self, pdf_path: Path, rule: PrintRule) -> None:
        if self.fail_on and self.fail_on in pdf_path.name:
            raise PrintError("Drucker offline")
        self.calls.append((pdf_path.name, rule.name, rule.printer))


def _make_config(watch_dir: Path, start_paused: bool = False) -> AppConfig:
    return AppConfig(
        watch_dir=str(watch_dir),
        archive_dir="",
        start_paused=start_paused,
        stability_wait_seconds=0.1,
        stability_timeout_seconds=5.0,
        rules=[
            PrintRule(
                name="Etiketten",
                pattern="*etikett*",
                printer="Zebra",
                archive_subdir="etiketten",
            ),
            PrintRule(
                name="Rechnungen",
                pattern="*rechnung*",
                printer="HP LaserJet",
            ),
        ],
    )


def _wait_for(predicate, timeout: float = 4.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return False


def test_is_candidate_pdf_filters_temp_and_archive_files(tmp_path: Path) -> None:
    watch = tmp_path / "dl"
    archive = watch / "gedruckt"
    watch.mkdir()
    archive.mkdir()

    assert is_candidate_pdf(watch / "auftrag.pdf", watch, archive) is True
    assert is_candidate_pdf(watch / "auftrag.PDF", watch, archive) is True
    assert is_candidate_pdf(watch / "auftrag.pdf.crdownload", watch, archive) is False
    assert is_candidate_pdf(watch / "auftrag.part", watch, archive) is False
    assert is_candidate_pdf(watch / "bild.png", watch, archive) is False
    assert is_candidate_pdf(archive / "auftrag.pdf", watch, archive) is False


def test_watcher_routes_different_pdfs_to_different_printers(tmp_path: Path) -> None:
    watch_dir = tmp_path / "downloads"
    watch_dir.mkdir()

    printer = FakePrinter()
    events: list[PrintEvent] = []
    service = PdfAutoPrintService(
        config=_make_config(watch_dir),
        printer_backend=printer,
        on_event=events.append,
    )
    service.start()
    try:
        # 1) Etikett per Browser-Download-Simulation (.crdownload -> rename zu .pdf)
        tmp_dl = watch_dir / "dhl_etikett_101.pdf.crdownload"
        tmp_dl.write_bytes(b"%PDF-1.7 label content")
        tmp_dl.rename(watch_dir / "dhl_etikett_101.pdf")

        # 2) Rechnung direkt angelegt
        (watch_dir / "Rechnung_2026.pdf").write_bytes(b"%PDF-1.7 invoice content")

        # 3) Nicht passendes PDF muss liegen bleiben
        unmatched = watch_dir / "handbuch.pdf"
        unmatched.write_bytes(b"%PDF-1.7 manual")

        assert _wait_for(lambda: len(printer.calls) == 2)

        assert ("dhl_etikett_101.pdf", "Etiketten", "Zebra") in printer.calls
        assert ("Rechnung_2026.pdf", "Rechnungen", "HP LaserJet") in printer.calls
        assert (watch_dir / "gedruckt" / "etiketten" / "dhl_etikett_101.pdf").exists()
        assert (watch_dir / "gedruckt" / "Rechnung_2026.pdf").exists()
        assert unmatched.exists()
        assert len(events) == 2
        assert all(ev.status == "printed" for ev in events)
    finally:
        service.stop()


def test_pause_ignores_downloads_and_does_not_replay_on_resume(tmp_path: Path) -> None:
    watch_dir = tmp_path / "downloads"
    watch_dir.mkdir()

    printer = FakePrinter()
    service = PdfAutoPrintService(
        config=_make_config(watch_dir, start_paused=True),
        printer_backend=printer,
    )
    service.start()
    try:
        # Während Pause heruntergeladen -> darf NICHT gedruckt werden
        paused_pdf = watch_dir / "etikett_waehrend_pause.pdf"
        paused_pdf.write_bytes(b"%PDF-1.7 paused")
        time.sleep(0.5)
        assert printer.calls == []
        assert paused_pdf.exists()

        # Fortsetzen -> alte Datei bleibt unberührt, neue wird gedruckt
        service.resume()
        time.sleep(0.3)
        assert printer.calls == []
        assert paused_pdf.exists()

        after_resume = watch_dir / "etikett_nach_resume.pdf"
        after_resume.write_bytes(b"%PDF-1.7 active")

        assert _wait_for(lambda: len(printer.calls) == 1)
        assert printer.calls == [("etikett_nach_resume.pdf", "Etiketten", "Zebra")]
        assert paused_pdf.exists()
        assert not after_resume.exists()
    finally:
        service.stop()


def test_print_error_keeps_file_in_watch_dir_and_records_error(tmp_path: Path) -> None:
    watch_dir = tmp_path / "downloads"
    watch_dir.mkdir()

    printer = FakePrinter(fail_on="defekt")
    events: list[PrintEvent] = []
    service = PdfAutoPrintService(
        config=_make_config(watch_dir),
        printer_backend=printer,
        on_event=events.append,
    )
    service.start()
    try:
        failing_pdf = watch_dir / "etikett_defekt.pdf"
        failing_pdf.write_bytes(b"%PDF-1.7 broken")

        assert _wait_for(lambda: len(events) == 1)
        assert events[0].status == "error"
        assert "Drucker offline" in events[0].message
        # Datei darf bei Fehler NICHT archiviert werden
        assert failing_pdf.exists()
    finally:
        service.stop()
