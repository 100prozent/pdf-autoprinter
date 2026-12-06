"""Optionaler Windows-Autostart über HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_VALUE_NAME = "PDFAutoPrinter"


def is_autostart_supported() -> bool:
    """Gibt True zurück, wenn Autostart auf dem aktuellen Betriebssystem unterstützt wird."""
    return sys.platform == "win32"


def get_autostart_command() -> str:
    """Erstellt den Startbefehl für den Windows-Autostart-Eintrag."""
    if getattr(sys, "frozen", False):
        return f'"{Path(sys.executable).resolve()}"'
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    exe = pythonw if pythonw.exists() else Path(sys.executable)
    return f'"{exe.resolve()}" -m pdf_autoprinter.main'


def is_autostart_enabled() -> bool:
    """Prüft, ob der Windows-Autostart-Eintrag aktiv ist."""
    if not is_autostart_supported():
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, _VALUE_NAME)
            return bool(value)
    except OSError:
        return False


def set_autostart(enabled: bool) -> None:
    """Aktiviert oder deaktiviert den Windows-Autostart."""
    if not is_autostart_supported():
        return
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, _VALUE_NAME, 0, winreg.REG_SZ, get_autostart_command())
            logger.info("Windows-Autostart aktiviert.")
        else:
            try:
                winreg.DeleteValue(key, _VALUE_NAME)
                logger.info("Windows-Autostart deaktiviert.")
            except FileNotFoundError:
                pass
