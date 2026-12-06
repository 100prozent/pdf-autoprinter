"""Ordnerüberwachung, Datei-Stabilitätsprüfung, Pause-Verhalten und Druck-Worker."""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

from pdf_autoprinter.archiver import archive_file
from pdf_autoprinter.config import AppConfig
from pdf_autoprinter.printer import PrinterBackend, SumatraPrinter
from pdf_autoprinter.rules import find_matching_rule

logger = logging.getLogger(__name__)

_TEMP_SUFFIXES = (".crdownload", ".part", ".tmp", ".download", ".partial")


@dataclass
class PrintEvent:
    """Protokolleintrag über eine verarbeitete oder fehlgeschlagene PDF-Datei."""

    timestamp: datetime
    filename: str
    status: str  # "printed" | "dry_run" | "ignored" | "error"
    rule_name: str = ""
    printer: str = ""
    archived_to: str = ""
    message: str = ""
    id: int = field(default=0)


def is_subpath(path: Path, parent: Path) -> bool:
    """Prüft sicher, ob path innerhalb von parent liegt."""
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def is_candidate_pdf(path: Path, watch_dir: Path, archive_root: Path) -> bool:
    """Prüft, ob ein Dateipfad als neu heruntergeladenes PDF in Frage kommt."""
    name = path.name
    lower_name = name.lower()

    if not name or name.startswith(".") or name.startswith("~$"):
        return False
    if any(lower_name.endswith(suffix) for suffix in _TEMP_SUFFIXES):
        return False
    if path.suffix.lower() != ".pdf":
        return False

    # Nur direkte Dateien im watch_dir (keine Unterordner wie gedruckt/)
    try:
        resolved = path.resolve()
    except OSError:
        resolved = path

    if is_subpath(resolved, archive_root):
        return False
    if resolved.parent != watch_dir.resolve():
        return False

    return True


def wait_until_file_ready(
    path: Path,
    stable_seconds: float = 0.8,
    timeout_seconds: float = 30.0,
    poll_interval: float = 0.2,
    check_pdf_header: bool = True,
) -> bool:
    """Wartet, bis eine PDF-Datei vollständig geschrieben und lesbar ist."""
    deadline = time.monotonic() + timeout_seconds
    last_size: int = -1
    stable_since: float | None = None

    while time.monotonic() < deadline:
        if not path.exists() or not path.is_file():
            return False

        try:
            size = path.stat().st_size
        except OSError:
            time.sleep(poll_interval)
            continue

        if size > 0 and size == last_size:
            if stable_since is None:
                stable_since = time.monotonic()
            elif time.monotonic() - stable_since >= stable_seconds:
                try:
                    with path.open("rb") as fh:
                        header = fh.read(5)
                    if not check_pdf_header or header == b"%PDF-":
                        return True
                except OSError:
                    # Datei noch vom Browser gesperrt (Windows File Lock)
                    stable_since = None
        else:
            last_size = size
            stable_since = None

        time.sleep(poll_interval)

    return False


class _DownloadEventHandler(FileSystemEventHandler):
    """Leitet neue oder umbenannte PDF-Dateien an den Service weiter."""

    def __init__(self, on_candidate: Callable[[Path], None]) -> None:
        super().__init__()
        self._on_candidate = on_candidate

    def on_created(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            self._on_candidate(Path(str(event.src_path)))

    def on_moved(self, event: FileSystemEvent) -> None:
        if not event.is_directory and getattr(event, "dest_path", None):
            self._on_candidate(Path(str(event.dest_path)))


class PdfAutoPrintService:
    """Steuert Ordnerüberwachung, Pause-Zustand, Regel-Auswertung, Druck und Archivierung."""

    def __init__(
        self,
        config: AppConfig,
        printer_backend: PrinterBackend | None = None,
        on_event: Callable[[PrintEvent], None] | None = None,
        on_state_change: Callable[[bool], None] | None = None,
        check_pdf_header: bool = True,
    ) -> None:
        self._lock = threading.RLock()
        self._config = config
        self._custom_printer = printer_backend
        self._on_event = on_event
        self._on_state_change = on_state_change
        self._check_pdf_header = check_pdf_header

        self._paused = bool(config.start_paused)
        self._running = False
        self._observer: Observer | None = None
        self._worker_thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._queue: queue.Queue[Path | None] = queue.Queue()

        # Deduplizierung kurz aufeinanderfolgender Events für dieselbe Datei
        self._in_flight: set[Path] = set()
        self._recent_paths: dict[Path, float] = {}
        self._history: deque[PrintEvent] = deque(maxlen=200)
        self._event_counter = 0

    @property
    def config(self) -> AppConfig:
        with self._lock:
            return self._config

    @property
    def is_paused(self) -> bool:
        with self._lock:
            return self._paused

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._running

    @property
    def history(self) -> list[PrintEvent]:
        with self._lock:
            return list(self._history)

    def _get_printer(self, config: AppConfig) -> PrinterBackend:
        if self._custom_printer is not None:
            return self._custom_printer
        return SumatraPrinter(
            sumatra_path=config.sumatra_path,
            timeout_seconds=config.print_timeout_seconds,
            dry_run=config.dry_run,
        )

    def start(self) -> None:
        """Startet Hintergrund-Worker und Ordnerüberwachung."""
        with self._lock:
            if self._running:
                return
            self._stop_event.clear()
            self._running = True

            self._worker_thread = threading.Thread(
                target=self._worker_loop,
                name="pdf-autoprinter-worker",
                daemon=True,
            )
            self._worker_thread.start()
            self._start_observer_locked()

        logger.info(
            "Service gestartet (Ordner: %s, Status: %s)",
            self.config.effective_watch_dir,
            "Pausiert" if self.is_paused else "Aktiv",
        )

    def stop(self) -> None:
        """Beendet Ordnerüberwachung und Hintergrund-Worker sauber."""
        with self._lock:
            if not self._running:
                return
            self._running = False
            self._stop_event.set()
            self._stop_observer_locked()
            self._queue.put(None)
            worker = self._worker_thread
            self._worker_thread = None

        if worker is not None:
            worker.join(timeout=5.0)
        logger.info("Service beendet.")

    def pause(self) -> None:
        """Pausiert die Verarbeitung; während der Pause eintreffende PDFs werden ignoriert."""
        changed = False
        with self._lock:
            if not self._paused:
                self._paused = True
                changed = True
        if changed:
            logger.info("Überwachung pausiert.")
            if self._on_state_change:
                self._on_state_change(True)

    def resume(self) -> None:
        """Setzt die Verarbeitung für ab jetzt neu eintreffende PDFs fort."""
        changed = False
        with self._lock:
            if self._paused:
                self._paused = False
                changed = True
        if changed:
            logger.info("Überwachung fortgesetzt.")
            if self._on_state_change:
                self._on_state_change(False)

    def toggle_pause(self) -> bool:
        """Wechselt zwischen Aktiv und Pausiert und gibt den neuen Pause-Zustand zurück."""
        if self.is_paused:
            self.resume()
            return False
        self.pause()
        return True

    def update_config(self, new_config: AppConfig) -> None:
        """Übernimmt eine aktualisierte Konfiguration live (ggf. mit Observer-Neustart)."""
        with self._lock:
            old_watch_dir = self._config.effective_watch_dir
            self._config = new_config
            new_watch_dir = self._config.effective_watch_dir
            if self._running and old_watch_dir != new_watch_dir:
                self._stop_observer_locked()
                self._start_observer_locked()
        logger.info("Konfiguration aktualisiert (Ordner: %s).", new_config.effective_watch_dir)

    def _start_observer_locked(self) -> None:
        watch_dir = self._config.effective_watch_dir
        watch_dir.mkdir(parents=True, exist_ok=True)
        handler = _DownloadEventHandler(self._handle_candidate)
        observer = Observer()
        observer.schedule(handler, str(watch_dir), recursive=False)
        observer.daemon = True
        observer.start()
        self._observer = observer

    def _stop_observer_locked(self) -> None:
        if self._observer is not None:
            self._observer.stop()
            self._observer.join(timeout=5.0)
            self._observer = None

    def _handle_candidate(self, path: Path) -> None:
        """Wird vom Watchdog-Thread bei neuen/umbenannten Dateien aufgerufen."""
        with self._lock:
            if self._paused or not self._running:
                return

            watch_dir = self._config.effective_watch_dir
            archive_root = self._config.effective_archive_dir

            if not is_candidate_pdf(path, watch_dir, archive_root):
                return

            resolved = path.resolve()
            now = time.monotonic()
            # Veraltete Einträge aufräumen
            self._recent_paths = {
                p: ts for p, ts in self._recent_paths.items() if now - ts < 3.0
            }
            if resolved in self._in_flight or resolved in self._recent_paths:
                return

            self._in_flight.add(resolved)
            self._recent_paths[resolved] = now

        self._queue.put(resolved)

    def _worker_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                item = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue

            if item is None:
                break

            try:
                self.process_file(item)
            except Exception as exc:
                logger.exception("Unerwarteter Fehler bei Verarbeitung von %s: %s", item, exc)
            finally:
                with self._lock:
                    self._in_flight.discard(item)
                self._queue.task_done()

    def process_file(self, pdf_path: Path) -> PrintEvent | None:
        """Verarbeitet eine einzelne PDF-Datei (Stabilität, Regel, Druck, Archivierung)."""
        with self._lock:
            if self._paused:
                return None
            cfg = self._config

        # Regel sofort anhand des Dateinamens prüfen, um unnötige Wartezeit zu sparen
        rule = find_matching_rule(pdf_path.name, cfg.rules)
        if rule is None:
            logger.debug("Ignoriert (keine passende Regel): %s", pdf_path.name)
            return None

        ready = wait_until_file_ready(
            pdf_path,
            stable_seconds=cfg.stability_wait_seconds,
            timeout_seconds=cfg.stability_timeout_seconds,
            check_pdf_header=self._check_pdf_header,
        )
        if not ready:
            if not pdf_path.exists():
                return None
            return self._record_event(
                PrintEvent(
                    timestamp=datetime.now(),
                    filename=pdf_path.name,
                    status="error",
                    rule_name=rule.name,
                    printer=rule.printer,
                    message="Datei wurde nicht rechtzeitig lesbar oder ist kein gültiges PDF.",
                )
            )

        # Erneut prüfen, falls während des Wartens pausiert wurde
        if self.is_paused:
            logger.info("Verarbeitung abgebrochen (während Download pausiert): %s", pdf_path.name)
            return None

        printer = self._get_printer(cfg)
        try:
            printer.print_pdf(pdf_path, rule)
        except Exception as exc:
            logger.error("Druckfehler für %s: %s", pdf_path.name, exc)
            return self._record_event(
                PrintEvent(
                    timestamp=datetime.now(),
                    filename=pdf_path.name,
                    status="error",
                    rule_name=rule.name,
                    printer=rule.printer,
                    message=str(exc),
                )
            )

        try:
            archived = archive_file(
                pdf_path,
                archive_root=cfg.effective_archive_dir,
                subdir=rule.archive_subdir,
            )
        except Exception as exc:
            logger.error(
                "Gedruckt, aber Archivierung fehlgeschlagen für %s: %s", pdf_path.name, exc
            )
            return self._record_event(
                PrintEvent(
                    timestamp=datetime.now(),
                    filename=pdf_path.name,
                    status="error",
                    rule_name=rule.name,
                    printer=rule.printer,
                    message=f"Gedruckt, aber Archivierung fehlgeschlagen: {exc}",
                )
            )

        status = "dry_run" if cfg.dry_run else "printed"
        msg = (
            f"[Testmodus] Regel '{rule.name}' -> '{rule.printer}'"
            if cfg.dry_run
            else f"Gedruckt auf '{rule.printer}' (Regel: '{rule.name}')"
        )
        return self._record_event(
            PrintEvent(
                timestamp=datetime.now(),
                filename=pdf_path.name,
                status=status,
                rule_name=rule.name,
                printer=rule.printer,
                archived_to=str(archived),
                message=msg,
            )
        )

    def _record_event(self, event: PrintEvent) -> PrintEvent:
        with self._lock:
            self._event_counter += 1
            event.id = self._event_counter
            self._history.appendleft(event)
        if self._on_event:
            try:
                self._on_event(event)
            except Exception as exc:
                logger.debug("Fehler im on_event Callback: %s", exc)
        return event
