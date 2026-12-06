"""Tests für Konfigurations-Laden und -Speichern."""

from pathlib import Path

from pdf_autoprinter.config import AppConfig, PrintRule, load_config, save_config


def test_load_creates_default_config_when_missing(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.yaml"
    assert not cfg_path.exists()

    cfg = load_config(cfg_path)
    assert cfg_path.exists()
    assert cfg.rules == []
    assert cfg.start_paused is False
    assert cfg.notifications is True


def test_save_and_reload_roundtrip(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.yaml"
    original = AppConfig(
        watch_dir=str(tmp_path / "in"),
        archive_dir=str(tmp_path / "out"),
        sumatra_path=r"C:\Tools\SumatraPDF.exe",
        start_paused=True,
        notifications=False,
        dry_run=True,
        stability_wait_seconds=1.2,
        print_timeout_seconds=45.0,
        rules=[
            PrintRule(
                name="Etiketten",
                pattern="*etikett*",
                printer="Zebra GK420d",
                copies=2,
                print_settings="noscale",
                archive_subdir="etiketten",
                enabled=True,
            ),
            PrintRule(
                name="Rechnungen",
                pattern=r"^RG_\d+\.pdf$",
                printer="HP LaserJet",
                is_regex=True,
                case_sensitive=True,
                enabled=False,
            ),
        ],
    )

    save_config(original, cfg_path)
    reloaded = load_config(cfg_path)

    assert reloaded.watch_dir == original.watch_dir
    assert reloaded.archive_dir == original.archive_dir
    assert reloaded.sumatra_path == original.sumatra_path
    assert reloaded.start_paused is True
    assert reloaded.notifications is False
    assert reloaded.dry_run is True
    assert reloaded.stability_wait_seconds == 1.2
    assert reloaded.print_timeout_seconds == 45.0
    assert len(reloaded.rules) == 2
    assert reloaded.rules[0] == original.rules[0]
    assert reloaded.rules[1] == original.rules[1]


def test_effective_archive_defaults_to_gedruckt_subfolder(tmp_path: Path) -> None:
    cfg = AppConfig(watch_dir=str(tmp_path), archive_dir="")
    assert cfg.effective_watch_dir == tmp_path.resolve()
    assert cfg.effective_archive_dir == (tmp_path / "gedruckt").resolve()
