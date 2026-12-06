"""Konfigurationsverwaltung (config.yaml) für PDF-AutoPrinter."""

from __future__ import annotations

import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass
class PrintRule:
    """Ordnet ein Dateinamen-Muster einem Ziel-Drucker und Druckoptionen zu."""

    name: str
    pattern: str
    printer: str
    is_regex: bool = False
    case_sensitive: bool = False
    copies: int = 1
    print_settings: str = ""
    archive_subdir: str = ""
    enabled: bool = True

    def __post_init__(self) -> None:
        self.name = str(self.name).strip()
        self.pattern = str(self.pattern).strip()
        self.printer = str(self.printer).strip()
        self.copies = max(1, int(self.copies))
        self.print_settings = str(self.print_settings or "").strip()
        self.archive_subdir = str(self.archive_subdir or "").strip()
        self.is_regex = bool(self.is_regex)
        self.case_sensitive = bool(self.case_sensitive)
        self.enabled = bool(self.enabled)


@dataclass
class AppConfig:
    """Gesamtkonfiguration der Anwendung."""

    watch_dir: str = ""
    archive_dir: str = ""
    sumatra_path: str = ""
    start_paused: bool = False
    notifications: bool = True
    dry_run: bool = False
    stability_wait_seconds: float = 0.8
    stability_timeout_seconds: float = 30.0
    print_timeout_seconds: float = 60.0
    rules: list[PrintRule] = field(default_factory=list)

    @property
    def effective_watch_dir(self) -> Path:
        if self.watch_dir.strip():
            return Path(os.path.expandvars(self.watch_dir)).expanduser().resolve()
        return get_default_downloads_dir()

    @property
    def effective_archive_dir(self) -> Path:
        if self.archive_dir.strip():
            return Path(os.path.expandvars(self.archive_dir)).expanduser().resolve()
        return self.effective_watch_dir / "gedruckt"

    def to_dict(self) -> dict[str, Any]:
        return {
            "watch_dir": self.watch_dir,
            "archive_dir": self.archive_dir,
            "sumatra_path": self.sumatra_path,
            "start_paused": self.start_paused,
            "notifications": self.notifications,
            "dry_run": self.dry_run,
            "stability_wait_seconds": self.stability_wait_seconds,
            "stability_timeout_seconds": self.stability_timeout_seconds,
            "print_timeout_seconds": self.print_timeout_seconds,
            "rules": [asdict(rule) for rule in self.rules],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AppConfig:
        raw_rules = data.get("rules") or []
        rules: list[PrintRule] = []
        for item in raw_rules:
            if not isinstance(item, dict):
                continue
            rules.append(
                PrintRule(
                    name=item.get("name", "Unbenannte Regel"),
                    pattern=item.get("pattern", ""),
                    printer=item.get("printer", ""),
                    is_regex=item.get("is_regex", False),
                    case_sensitive=item.get("case_sensitive", False),
                    copies=item.get("copies", 1),
                    print_settings=item.get("print_settings", ""),
                    archive_subdir=item.get("archive_subdir", ""),
                    enabled=item.get("enabled", True),
                )
            )

        return cls(
            watch_dir=str(data.get("watch_dir") or ""),
            archive_dir=str(data.get("archive_dir") or ""),
            sumatra_path=str(data.get("sumatra_path") or ""),
            start_paused=bool(data.get("start_paused", False)),
            notifications=bool(data.get("notifications", True)),
            dry_run=bool(data.get("dry_run", False)),
            stability_wait_seconds=max(0.1, float(data.get("stability_wait_seconds", 0.8))),
            stability_timeout_seconds=max(1.0, float(data.get("stability_timeout_seconds", 30.0))),
            print_timeout_seconds=max(5.0, float(data.get("print_timeout_seconds", 60.0))),
            rules=rules,
        )


def get_app_base_dir() -> Path:
    """Gibt das Basisverzeichnis der App zurück (EXE-Ordner oder Arbeitsverzeichnis)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path.cwd().resolve()


def get_default_config_path() -> Path:
    """Standardpfad für config.yaml direkt im App-Verzeichnis (portabel)."""
    return get_app_base_dir() / "config.yaml"


def get_default_log_path() -> Path:
    """Standardpfad für die Log-Datei."""
    return get_app_base_dir() / "pdf-autoprinter.log"


def get_default_downloads_dir() -> Path:
    """Ermittelt den Benutzer-Downloads-Ordner (Windows-kompatibel)."""
    if sys.platform == "win32":
        try:
            import winreg

            sub_key = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders"
            downloads_guid = "{374DE290-123F-4565-9164-39C4925E467B}"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, sub_key) as key:
                value, _ = winreg.QueryValueEx(key, downloads_guid)
                if value:
                    return Path(value).resolve()
        except OSError:
            pass
    return (Path.home() / "Downloads").resolve()


def load_config(config_path: Path) -> AppConfig:
    """Lädt config.yaml oder erstellt bei Bedarf eine Standardkonfiguration."""
    if not config_path.exists():
        default_cfg = AppConfig()
        save_config(default_cfg, config_path)
        return default_cfg

    with config_path.open("r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)

    if not isinstance(raw, dict):
        return AppConfig()

    return AppConfig.from_dict(raw)


def save_config(config: AppConfig, config_path: Path) -> None:
    """Speichert die Konfiguration atomar nach config.yaml."""
    config_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = config_path.with_suffix(config_path.suffix + ".tmp")
    with tmp_path.open("w", encoding="utf-8") as fh:
        yaml.safe_dump(
            config.to_dict(),
            fh,
            allow_unicode=True,
            sort_keys=False,
            default_flow_style=False,
        )
    os.replace(tmp_path, config_path)
