"""Kollisionssicheres Archivieren gedruckter PDF-Dateien."""

from __future__ import annotations

import logging
import shutil
import time
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)


def build_unique_destination(target_dir: Path, filename: str) -> Path:
    """Erzeugt einen eindeutigen Zielpfad, ohne bestehende Dateien zu überschreiben."""
    candidate = target_dir / filename
    if not candidate.exists():
        return candidate

    stem = candidate.stem
    suffix = candidate.suffix
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    stamped = target_dir / f"{stem}_{timestamp}{suffix}"
    if not stamped.exists():
        return stamped

    counter = 1
    while True:
        numbered = target_dir / f"{stem}_{timestamp}_{counter}{suffix}"
        if not numbered.exists():
            return numbered
        counter += 1


def archive_file(
    source: Path,
    archive_root: Path,
    subdir: str = "",
    retries: int = 5,
    retry_delay: float = 0.4,
) -> Path:
    """Verschiebt eine Datei kollisionssicher in den Archiv-Ordner."""
    target_dir = archive_root / subdir.strip() if subdir.strip() else archive_root
    target_dir.mkdir(parents=True, exist_ok=True)

    last_error: Exception | None = None
    for attempt in range(1, max(1, retries) + 1):
        destination = build_unique_destination(target_dir, source.name)
        try:
            shutil.move(str(source), str(destination))
            logger.info("Archiviert: %s -> %s", source.name, destination)
            return destination
        except PermissionError as exc:
            last_error = exc
            logger.debug(
                "Datei noch gesperrt beim Archivieren (%s), Versuch %d/%d",
                source.name,
                attempt,
                retries,
            )
            time.sleep(retry_delay)

    assert last_error is not None
    raise last_error
