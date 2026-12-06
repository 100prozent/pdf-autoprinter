# PDF-AutoPrinter (Windows)

Ein leichtgewichtiges **Windows-System-Tray-Tool**, das einen Ordner (z. B. `Downloads`) auf neu heruntergeladene PDFs überwacht, Dateien anhand ihres Dateinamens dem passenden Drucker zuordnet, stumm über **SumatraPDF Portable** druckt und anschließend in einen Archiv-Ordner verschiebt.

---

## Features

- **System-Tray-Steuerung:** Grünes Icon = Aktiv, oranges Icon = Pausiert. Mit einem Klick/Rechtsklick in der Taskleiste pausieren oder fortsetzen.
- **Sauberes Pause-Verhalten:** PDFs, die während einer Pause heruntergeladen werden, werden **ignoriert** und beim Fortsetzen nicht nachgedruckt.
- **Dateinamen-Regeln → unterschiedliche Drucker:** Geordnete Regeln mit Wildcards (`*etikett*`, `lieferschein_*.pdf`), einfacher Teilstring-Suche oder optional Regex.
- **Pro Regel konfigurierbar:** Ziel-Drucker, Kopienanzahl, SumatraPDF-Druckoptionen (`fit`, `noscale`, `duplex`, `monochrome`, `paper=A4`, …) und optionaler Archiv-Unterordner.
- **Nicht passende PDFs bleiben liegen:** Dateien, auf die keine aktive Regel passt, werden ignoriert und nicht verschoben.
- **Kollisionssichere Archivierung:** Gedruckte PDFs landen automatisch in `gedruckt/` (bei gleichem Dateinamen automatisch mit Zeitstempel).
- **Eingebautes Einstellungsfenster:** Regeln verwalten, installierte Windows-Drucker per Dropdown wählen, Live-Regeltester nutzen und optional Windows-Autostart aktivieren.
- **Download-Stabilitätsprüfung:** Erkennt Browser-Downloads (`.crdownload`, `.part`) korrekt und wartet, bis die PDF-Datei vollständig geschrieben ist.

---

## Einrichtung auf Windows

### Variante A: Fertige `.exe` (ohne Python auf dem Ziel-PC)

1. Lade die aktuelle `PDF-AutoPrinter.exe` aus den **GitHub Releases** (oder aus dem Reiter **Actions** als Artefakt `PDF-AutoPrinter-Windows`) herunter – alternativ lokal bauen mit `scripts\build_windows.bat`.
2. Lade **SumatraPDF Portable** (64-bit, einzelne `.exe`) von [sumatrapdfreader.org](https://www.sumatrapdfreader.org/download-free-pdf-viewer) herunter und benenne sie in `SumatraPDF.exe` um.
3. Lege `PDF-AutoPrinter.exe` und `SumatraPDF.exe` in denselben Ordner (z. B. `C:\Tools\PDF-AutoPrinter\`).
4. Starte `PDF-AutoPrinter.exe`. Beim ersten Start (solange noch keine Regeln angelegt sind) öffnet sich automatisch das Einstellungsfenster.

> **Hinweis zu Windows SmartScreen:** Die vorgefertigte `PDF-AutoPrinter.exe` wird über GitHub Actions aus diesem offenen Quellcode gebaut, ist aber nicht kommerziell code-signiert. Windows SmartScreen zeigt beim ersten Start daher ggf. eine Warnung (*„Der Computer wurde durch Windows geschützt“*). Über **Weitere Informationen → Trotzdem ausführen** lässt sich das Tool starten – oder du baust die `.exe` einfach selbst lokal mit `uv` (`scripts\build_windows.bat`).

### Variante B: Direkt mit `uv` ausführen

```powershell
# Abhängigkeiten installieren
uv sync

# Tool starten
uv run pdf-autoprinter
```

Hilfreiche Start-Optionen:

```powershell
# Im Testmodus (kein echter Druck, nur Protokoll & Archivierung)
uv run pdf-autoprinter --dry-run

# Pausiert starten
uv run pdf-autoprinter --paused

# Direkt das Einstellungsfenster öffnen
uv run pdf-autoprinter --settings

# Ohne System-Tray im Terminal ausführen
uv run pdf-autoprinter --headless --dry-run
```

---

## Konfiguration (`config.yaml`)

Die Konfiguration liegt standardmäßig als `config.yaml` direkt neben der App (siehe [config.example.yaml](config.example.yaml)) und kann entweder im Einstellungsfenster oder direkt im Editor bearbeitet werden:

```yaml
watch_dir: ""          # Leer = Windows Downloads-Ordner
archive_dir: ""        # Leer = <watch_dir>/gedruckt
sumatra_path: ""       # Leer = automatische Suche neben der App
start_paused: false
notifications: true
dry_run: false

rules:
  - name: "Versandetiketten"
    pattern: "*etikett*"
    printer: "Zebra Etikettendrucker"
    copies: 1
    print_settings: "noscale"
    archive_subdir: "etiketten"
    enabled: true

  - name: "Lieferscheine"
    pattern: "*lieferschein*"
    printer: "HP LaserJet Büro"
    copies: 1
    print_settings: "fit,duplex"
    archive_subdir: "dokumente"
    enabled: true
```

---

## Entwicklung & Tests (mit `uv`)

```bash
# Dev-Abhängigkeiten installieren
uv sync --group dev

# Linter ausführen
uv run ruff check src tests

# Tests ausführen
uv run pytest -v
```

### Windows-`.exe` lokal auf Windows bauen

```powershell
scripts\build_windows.bat
```

Die fertige Datei liegt anschließend unter `dist\PDF-AutoPrinter.exe`.

---

## Lizenz & Drittanbieter-Hinweise

Dieses Projekt steht unter der [MIT-Lizenz](LICENSE).

- **SumatraPDF** (GPLv3 / AGPLv3) ist **nicht** Bestandteil dieses Repositories oder der gebauten `.exe` und wird separat vom Nutzer heruntergeladen.
- Verwendete Open-Source-Bibliotheken: `pystray` (LGPLv3), `Pillow` (MIT-CMU), `watchdog` (Apache-2.0), `PyYAML` (MIT) sowie `pywin32` (PSF) unter Windows.
