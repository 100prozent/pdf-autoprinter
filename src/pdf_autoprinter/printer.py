"""Druck-Backend (SumatraPDF Portable unter Windows + Dry-Run-Modus) & Drucker-Erkennung."""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Protocol

from pdf_autoprinter.config import PrintRule, get_app_base_dir

logger = logging.getLogger(__name__)

_COPIES_TOKEN_RE = re.compile(r"^\d+x$", re.IGNORECASE)


class PrintError(RuntimeError):
    """Wird geworfen, wenn ein Druckauftrag fehlschlägt."""


class PrinterBackend(Protocol):
    """Schnittstelle für Druck-Backends."""

    def print_pdf(self, pdf_path: Path, rule: PrintRule) -> None:
        """Druckt das PDF entsprechend der Regel."""


def find_sumatra_pdf(configured_path: str = "", base_dir: Path | None = None) -> Path | None:
    """Sucht SumatraPDF.exe an konfigurierten und typischen Speicherorten."""
    candidates: list[Path] = []

    if configured_path.strip():
        expanded = Path(os.path.expandvars(configured_path.strip())).expanduser()
        candidates.append(expanded)

    root = base_dir if base_dir is not None else get_app_base_dir()
    candidates.extend(
        [
            root / "SumatraPDF.exe",
            root / "tools" / "SumatraPDF.exe",
            root / "SumatraPDF-portable.exe",
        ]
    )

    for which_name in ("SumatraPDF.exe", "SumatraPDF"):
        found = shutil.which(which_name)
        if found:
            candidates.append(Path(found))

    if sys.platform == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA", "")
        program_files = os.environ.get("ProgramFiles", r"C:\Program Files")
        program_files_x86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        if local_app_data:
            candidates.append(Path(local_app_data) / "SumatraPDF" / "SumatraPDF.exe")
        candidates.append(Path(program_files) / "SumatraPDF" / "SumatraPDF.exe")
        candidates.append(Path(program_files_x86) / "SumatraPDF" / "SumatraPDF.exe")

    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()

    return None


def build_sumatra_settings(print_settings: str, copies: int) -> str:
    """Kombiniert SumatraPDF-Druckoptionen mit der gewünschten Kopienanzahl."""
    tokens = [token.strip() for token in print_settings.split(",") if token.strip()]
    has_copies_token = any(_COPIES_TOKEN_RE.match(token) for token in tokens)
    if copies > 1 and not has_copies_token:
        tokens.append(f"{copies}x")
    return ",".join(tokens)


def build_sumatra_command(sumatra_exe: Path, pdf_path: Path, rule: PrintRule) -> list[str]:
    """Erstellt die Kommandozeile für den stillen Druck via SumatraPDF."""
    cmd = [str(sumatra_exe), "-print-to", rule.printer, "-silent"]
    settings = build_sumatra_settings(rule.print_settings, rule.copies)
    if settings:
        cmd.extend(["-print-settings", settings])
    cmd.append(str(pdf_path))
    return cmd


def list_installed_printers() -> list[str]:
    """Ermittelt alle auf dem System installierten Drucker (primär Windows)."""
    if sys.platform == "win32":
        try:
            import win32print

            flags = win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS
            printers = win32print.EnumPrinters(flags)
            names = sorted({entry[2] for entry in printers if len(entry) > 2 and entry[2]})
            if names:
                return names
        except Exception as exc:
            logger.debug("win32print nicht verfügbar, nutze PowerShell-Fallback: %s", exc)

        try:
            creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            result = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    "Get-Printer | Select-Object -ExpandProperty Name",
                ],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
                creationflags=creation_flags,
            )
            if result.returncode == 0:
                names = sorted(
                    {line.strip() for line in result.stdout.splitlines() if line.strip()}
                )
                return names
        except Exception as exc:
            logger.warning("Druckerliste konnte über PowerShell nicht geladen werden: %s", exc)
        return []

    # Fallback für macOS/Linux während lokaler Entwicklung
    try:
        result = subprocess.run(
            ["lpstat", "-a"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if result.returncode == 0:
            names = sorted(
                {line.split()[0] for line in result.stdout.splitlines() if line.strip()}
            )
            return names
    except Exception:
        pass
    return []


class SumatraPrinter:
    """Druckt PDFs still über SumatraPDF.exe (mit optionalem Dry-Run-Modus)."""

    def __init__(
        self,
        sumatra_path: str = "",
        timeout_seconds: float = 60.0,
        dry_run: bool = False,
        base_dir: Path | None = None,
    ) -> None:
        self.sumatra_path = sumatra_path
        self.timeout_seconds = timeout_seconds
        self.dry_run = dry_run
        self.base_dir = base_dir

    def resolve_executable(self) -> Path | None:
        return find_sumatra_pdf(self.sumatra_path, base_dir=self.base_dir)

    def print_pdf(self, pdf_path: Path, rule: PrintRule) -> None:
        if not rule.printer:
            raise PrintError(f"Regel '{rule.name}' hat keinen Ziel-Drucker konfiguriert.")

        if self.dry_run:
            settings = build_sumatra_settings(rule.print_settings, rule.copies)
            logger.info(
                "[DRY-RUN] Würde drucken: '%s' -> Drucker '%s' (Regel: '%s', Optionen: '%s')",
                pdf_path.name,
                rule.printer,
                rule.name,
                settings or "-",
            )
            return

        sumatra_exe = self.resolve_executable()
        if sumatra_exe is None:
            raise PrintError(
                "SumatraPDF.exe wurde nicht gefunden. Bitte SumatraPDF Portable neben die App "
                "legen oder den Pfad in den Einstellungen angeben."
            )

        cmd = build_sumatra_command(sumatra_exe, pdf_path, rule)
        logger.info("Starte Druckauftrag: %s", cmd)

        creation_flags = (
            getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
        )
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=self.timeout_seconds,
                check=False,
                creationflags=creation_flags,
            )
        except subprocess.TimeoutExpired as exc:
            raise PrintError(
                f"Druckauftrag für '{pdf_path.name}' hat das Zeitlimit "
                f"({self.timeout_seconds:.0f}s) überschritten."
            ) from exc
        except OSError as exc:
            raise PrintError(f"SumatraPDF konnte nicht gestartet werden: {exc}") from exc

        if result.returncode != 0:
            stderr = (result.stderr or "").strip()
            stdout = (result.stdout or "").strip()
            details = stderr or stdout or f"Exit-Code {result.returncode}"
            raise PrintError(
                f"Druck fehlgeschlagen für '{pdf_path.name}' auf '{rule.printer}': {details}"
            )

        logger.info(
            "Erfolgreich an Drucker '%s' gesendet: %s (Regel: %s)",
            rule.printer,
            pdf_path.name,
            rule.name,
        )
