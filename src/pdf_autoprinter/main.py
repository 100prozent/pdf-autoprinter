"""Einstiegspunkt für PDF-AutoPrinter (System-Tray, Einstellungs-GUI & Headless-Modus)."""

from __future__ import annotations

import argparse
import logging
import queue
import signal
import sys
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

from pdf_autoprinter import __version__
from pdf_autoprinter.config import (
    AppConfig,
    get_default_config_path,
    get_default_log_path,
    load_config,
    save_config,
)
from pdf_autoprinter.watcher import PdfAutoPrintService, PrintEvent

logger = logging.getLogger(__name__)


def setup_logging(log_path: Path, verbose: bool = False) -> None:
    """Konfiguriert rotierendes Datei-Logging und optionales Konsolen-Logging."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    level = logging.DEBUG if verbose else logging.INFO

    handlers: list[logging.Handler] = [
        RotatingFileHandler(
            log_path, maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8"
        )
    ]
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler(sys.stderr))

    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=handlers,
        force=True,
    )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="pdf-autoprinter",
        description="Überwacht einen Ordner auf neue PDFs und druckt sie nach Dateinamen-Regeln.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Pfad zur config.yaml (Standard: config.yaml im Programmordner)",
    )
    parser.add_argument(
        "--paused",
        action="store_true",
        help="Startet die Überwachung im pausierten Zustand",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Testmodus: druckt nicht wirklich, sondern protokolliert und archiviert nur",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Ohne System-Tray/GUI im Terminal ausführen (z. B. zum Testen)",
    )
    parser.add_argument(
        "--settings",
        action="store_true",
        help="Öffnet beim Start direkt das Einstellungsfenster",
    )
    parser.add_argument("--verbose", action="store_true", help="Ausführliches Debug-Logging")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser.parse_args(argv)


def _run_headless(service: PdfAutoPrintService) -> None:
    logger.info("Headless-Modus aktiv. Drücke Strg+C zum Beenden.")
    stop_requested = False

    def _signal_handler(_sig: int, _frame: object) -> None:
        nonlocal stop_requested
        stop_requested = True

    signal.signal(signal.SIGINT, _signal_handler)
    signal.signal(signal.SIGTERM, _signal_handler)

    try:
        while not stop_requested:
            time.sleep(0.5)
    finally:
        service.stop()


def _run_desktop_app(
    service: PdfAutoPrintService,
    config_path: Path,
    log_path: Path,
    open_settings_on_start: bool = False,
) -> None:
    import tkinter as tk

    from pdf_autoprinter.settings_gui import SettingsWindow
    from pdf_autoprinter.tray import TrayController

    ui_commands: queue.Queue[str] = queue.Queue()
    settings_win: SettingsWindow | None = None
    tray: TrayController | None = None

    def request_open_settings() -> None:
        ui_commands.put("open_settings")

    def request_quit() -> None:
        ui_commands.put("quit")

    def reload_config() -> None:
        try:
            reloaded = load_config(config_path)
            service.update_config(reloaded)
            if tray:
                tray.notify("Konfiguration neu geladen", f"{len(reloaded.rules)} Regeln aktiv.")
        except Exception as exc:
            logger.error("Konfiguration konnte nicht neu geladen werden: %s", exc)
            if tray:
                tray.notify("Fehler beim Laden", str(exc))

    def save_and_apply(new_config: AppConfig) -> None:
        save_config(new_config, config_path)
        service.update_config(new_config)
        if tray:
            tray.refresh()

    def on_event(event: PrintEvent) -> None:
        if tray:
            tray.handle_print_event(event)
        ui_commands.put("refresh_ui")

    def on_state_change(_is_paused: bool) -> None:
        if tray:
            tray.refresh()
        ui_commands.put("refresh_ui")

    service._on_event = on_event
    service._on_state_change = on_state_change

    root = tk.Tk()
    root.withdraw()

    use_tray = sys.platform == "win32" or not open_settings_on_start
    if use_tray:
        tray = TrayController(
            service=service,
            log_path=log_path,
            on_open_settings=request_open_settings,
            on_reload_config=reload_config,
            on_quit=request_quit,
        )
        tray.start_detached()

    def open_or_focus_settings() -> None:
        nonlocal settings_win
        if settings_win is not None and settings_win.winfo_exists():
            settings_win.deiconify()
            settings_win.lift()
            settings_win.focus_force()
            return

        def on_settings_closed() -> None:
            nonlocal settings_win
            settings_win = None
            if not use_tray:
                ui_commands.put("quit")

        settings_win = SettingsWindow(
            master=root,
            service=service,
            config_path=config_path,
            log_path=log_path,
            on_save=save_and_apply,
            on_close=on_settings_closed,
        )

    def poll_ui_queue() -> None:
        try:
            while True:
                cmd = ui_commands.get_nowait()
                if cmd == "open_settings":
                    open_or_focus_settings()
                elif cmd == "refresh_ui":
                    if settings_win is not None and settings_win.winfo_exists():
                        settings_win.refresh_external_updates()
                elif cmd == "quit":
                    if tray:
                        tray.stop()
                    service.stop()
                    root.quit()
                    return
        except queue.Empty:
            pass
        root.after(150, poll_ui_queue)

    if open_settings_on_start or not service.config.rules:
        ui_commands.put("open_settings")

    root.after(150, poll_ui_queue)
    try:
        root.mainloop()
    finally:
        if tray:
            tray.stop()
        service.stop()


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    config_path = args.config.resolve() if args.config else get_default_config_path()
    log_path = get_default_log_path()

    setup_logging(log_path, verbose=args.verbose)
    logger.info("Starte PDF-AutoPrinter v%s (Config: %s)", __version__, config_path)

    config = load_config(config_path)
    if args.paused:
        config.start_paused = True
    if args.dry_run:
        config.dry_run = True

    service = PdfAutoPrintService(config=config)
    service.start()

    if args.headless:
        _run_headless(service)
    else:
        _run_desktop_app(
            service=service,
            config_path=config_path,
            log_path=log_path,
            open_settings_on_start=args.settings,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
