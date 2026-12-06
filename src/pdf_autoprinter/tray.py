"""System-Tray-Icon und Kontextmenü für Windows (pystray + Pillow)."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from PIL import Image, ImageDraw

from pdf_autoprinter.watcher import PdfAutoPrintService, PrintEvent

if TYPE_CHECKING:
    import pystray

logger = logging.getLogger(__name__)


def open_path_in_explorer(path: Path) -> None:
    """Öffnet einen Ordner oder eine Datei im Standard-Dateimanager/Editor."""
    try:
        if path.suffix == "" and not path.exists():
            path.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(str(path))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except Exception as exc:
        logger.warning("Pfad konnte nicht geöffnet werden (%s): %s", path, exc)


def create_tray_icon_image(paused: bool, has_error: bool = False) -> Image.Image:
    """Erzeugt dynamisch ein 64x64 Status-Icon (Grün = Aktiv, Amber = Pausiert)."""
    size = 64
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    bg_color = (217, 119, 6, 255) if paused else (22, 163, 74, 255)
    draw.rounded_rectangle((4, 4, size - 4, size - 4), radius=14, fill=bg_color)

    # Einfaches Drucker-Symbol in Weiß
    white = (255, 255, 255, 255)
    dark = (30, 41, 59, 255)
    # Papier oben
    draw.rectangle((20, 12, 44, 24), fill=white)
    # Drucker-Gehäuse
    draw.rounded_rectangle((12, 22, 52, 42), radius=4, fill=white)
    # Ausgabeschlitz / Papier unten
    draw.rectangle((20, 35, 44, 52), fill=white, outline=dark, width=2)
    draw.line((25, 41, 39, 41), fill=dark, width=2)
    draw.line((25, 46, 36, 46), fill=dark, width=2)

    if paused:
        # Kleines Pause-Badge unten rechts
        draw.ellipse((38, 38, 60, 60), fill=(30, 41, 59, 255))
        draw.rectangle((44, 43, 47, 55), fill=white)
        draw.rectangle((51, 43, 54, 55), fill=white)

    if has_error:
        # Roter Fehlerpunkt oben rechts
        draw.ellipse((44, 4, 60, 20), fill=(220, 38, 38, 255), outline=white, width=2)

    return image


class TrayController:
    """Verwaltet das Windows-System-Tray-Icon, Menü und Benachrichtigungen."""

    def __init__(
        self,
        service: PdfAutoPrintService,
        log_path: Path,
        on_open_settings: Callable[[], None],
        on_reload_config: Callable[[], None],
        on_quit: Callable[[], None],
    ) -> None:
        self._service = service
        self._log_path = log_path
        self._on_open_settings = on_open_settings
        self._on_reload_config = on_reload_config
        self._on_quit = on_quit
        self._has_error = False
        self._icon: pystray.Icon | None = None

    def _status_text(self, _item: pystray.MenuItem) -> str:
        base = "Status: Pausiert" if self._service.is_paused else "Status: Aktiv"
        if self._service.config.dry_run:
            return f"{base} [Testmodus]"
        return base

    def _toggle_text(self, _item: pystray.MenuItem) -> str:
        return "Fortsetzen" if self._service.is_paused else "Pausieren"

    def _tooltip_text(self) -> str:
        state = "Pausiert" if self._service.is_paused else "Aktiv"
        suffix = " (Testmodus)" if self._service.config.dry_run else ""
        return f"PDF-AutoPrinter – {state}{suffix}"

    def _build_menu(self) -> pystray.Menu:
        import pystray

        return pystray.Menu(
            pystray.MenuItem(self._status_text, None, enabled=False),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(self._toggle_text, self._handle_toggle_pause, default=True),
            pystray.MenuItem("Einstellungen & Regeln...", self._handle_open_settings),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Download-Ordner öffnen", self._handle_open_watch_dir),
            pystray.MenuItem("Archiv-Ordner öffnen", self._handle_open_archive_dir),
            pystray.MenuItem("Protokoll-Datei öffnen", self._handle_open_log),
            pystray.MenuItem("Konfiguration neu laden", self._handle_reload),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Beenden", self._handle_quit),
        )

    def start_detached(self) -> None:
        """Startet das System-Tray-Icon im Hintergrund-Thread."""
        import pystray

        self._icon = pystray.Icon(
            name="pdf-autoprinter",
            icon=create_tray_icon_image(self._service.is_paused, self._has_error),
            title=self._tooltip_text(),
            menu=self._build_menu(),
        )
        self._icon.run_detached()

    def run_blocking(self) -> None:
        """Startet das System-Tray-Icon blockierend im aktuellen Thread."""
        import pystray

        self._icon = pystray.Icon(
            name="pdf-autoprinter",
            icon=create_tray_icon_image(self._service.is_paused, self._has_error),
            title=self._tooltip_text(),
            menu=self._build_menu(),
        )
        self._icon.run()

    def stop(self) -> None:
        if self._icon is not None:
            try:
                self._icon.stop()
            except Exception as exc:
                logger.debug("Fehler beim Stoppen des Tray-Icons: %s", exc)
            self._icon = None

    def refresh(self) -> None:
        """Aktualisiert Icon, Tooltip und Menütext nach Status- oder Config-Änderungen."""
        if self._icon is None:
            return
        try:
            self._icon.icon = create_tray_icon_image(self._service.is_paused, self._has_error)
            self._icon.title = self._tooltip_text()
            self._icon.update_menu()
        except Exception as exc:
            logger.debug("Tray-Aktualisierung fehlgeschlagen: %s", exc)

    def notify(self, title: str, message: str) -> None:
        if self._icon is None:
            return
        try:
            self._icon.notify(message, title)
        except Exception as exc:
            logger.debug("Tray-Benachrichtigung nicht unterstützt: %s", exc)

    def handle_print_event(self, event: PrintEvent) -> None:
        """Reagiert auf gedruckte Dateien oder Fehler mit Icon-Update und Benachrichtigung."""
        if event.status == "error":
            self._has_error = True
            self.refresh()
            self.notify("PDF-AutoPrinter – Fehler", f"{event.filename}: {event.message}")
            return

        if self._has_error:
            self._has_error = False
            self.refresh()

        if self._service.config.notifications and event.status in ("printed", "dry_run"):
            prefix = "[Testmodus] " if event.status == "dry_run" else ""
            self.notify(
                f"{prefix}PDF gedruckt",
                f"{event.filename}\nDrucker: {event.printer} ({event.rule_name})",
            )

    def _handle_toggle_pause(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        self._service.toggle_pause()
        self.refresh()

    def _handle_open_settings(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        self._on_open_settings()

    def _handle_open_watch_dir(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        open_path_in_explorer(self._service.config.effective_watch_dir)

    def _handle_open_archive_dir(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        open_path_in_explorer(self._service.config.effective_archive_dir)

    def _handle_open_log(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        if not self._log_path.exists():
            self._log_path.touch()
        open_path_in_explorer(self._log_path)

    def _handle_reload(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        self._on_reload_config()
        self.refresh()

    def _handle_quit(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        self._on_quit()
