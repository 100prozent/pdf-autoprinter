@echo off
setlocal

echo === Synchronisiere Abhaengigkeiten mit uv ===
uv sync --group build
if errorlevel 1 exit /b 1

echo === Erstelle PDF-AutoPrinter.exe via PyInstaller ===
uv run --group build pyinstaller --clean --noconfirm scripts\pdf_autoprinter.spec
if errorlevel 1 exit /b 1

echo.
echo Fertig! Die ausfuehrbare Datei liegt unter: dist\PDF-AutoPrinter.exe
echo Tipp: Lege SumatraPDF.exe (Portable) einfach in denselben Ordner.
endlocal
