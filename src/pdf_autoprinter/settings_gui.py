"""Einstellungs- und Regel-Fenster (tkinter/ttk) für PDF-AutoPrinter."""

from __future__ import annotations

import copy
import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from pdf_autoprinter.autostart import (
    is_autostart_enabled,
    is_autostart_supported,
    set_autostart,
)
from pdf_autoprinter.config import AppConfig, PrintRule
from pdf_autoprinter.printer import find_sumatra_pdf, list_installed_printers
from pdf_autoprinter.rules import find_matching_rule, validate_pattern
from pdf_autoprinter.tray import open_path_in_explorer
from pdf_autoprinter.watcher import PdfAutoPrintService

_PRINT_SETTING_PRESETS = [
    "",
    "fit",
    "noscale",
    "shrink",
    "fit,duplex",
    "fit,duplexshort",
    "fit,duplexlong",
    "fit,monochrome",
    "noscale,monochrome",
    "paper=A4,fit",
]


class RuleEditorDialog(tk.Toplevel):
    """Modaler Dialog zum Anlegen oder Bearbeiten einer einzelnen Druck-Regel."""

    def __init__(
        self,
        parent: tk.Misc,
        printers: list[str],
        initial_rule: PrintRule | None = None,
    ) -> None:
        super().__init__(parent)
        self.title("Regel bearbeiten" if initial_rule else "Neue Regel hinzufügen")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        self.result: PrintRule | None = None
        self._printers = list(printers)

        rule = initial_rule or PrintRule(name="", pattern="", printer="")

        self._name_var = tk.StringVar(value=rule.name)
        self._pattern_var = tk.StringVar(value=rule.pattern)
        self._is_regex_var = tk.BooleanVar(value=rule.is_regex)
        self._case_sensitive_var = tk.BooleanVar(value=rule.case_sensitive)
        self._printer_var = tk.StringVar(value=rule.printer)
        self._copies_var = tk.IntVar(value=rule.copies)
        self._settings_var = tk.StringVar(value=rule.print_settings)
        self._subdir_var = tk.StringVar(value=rule.archive_subdir)
        self._enabled_var = tk.BooleanVar(value=rule.enabled)

        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)
        self.wait_visibility()
        self.focus_set()

    def _build_ui(self) -> None:
        frame = ttk.Frame(self, padding=14)
        frame.grid(row=0, column=0, sticky="nsew")

        row = 0
        ttk.Label(frame, text="Regelname:").grid(row=row, column=0, sticky="w", pady=4)
        ttk.Entry(frame, textvariable=self._name_var, width=42).grid(
            row=row, column=1, columnspan=2, sticky="ew", pady=4
        )

        row += 1
        ttk.Label(frame, text="Dateinamen-Muster:").grid(row=row, column=0, sticky="w", pady=4)
        ttk.Entry(frame, textvariable=self._pattern_var, width=42).grid(
            row=row, column=1, columnspan=2, sticky="ew", pady=4
        )

        row += 1
        hint = (
            "Beispiele: *etikett*  |  lieferschein_*.pdf  |  rechnung "
            "(ohne Wildcards = Teilstring-Suche)"
        )
        ttk.Label(frame, text=hint, foreground="#555555", font=("", 8)).grid(
            row=row, column=1, columnspan=2, sticky="w", pady=(0, 6)
        )

        row += 1
        opts_frame = ttk.Frame(frame)
        opts_frame.grid(row=row, column=1, columnspan=2, sticky="w", pady=2)
        ttk.Checkbutton(
            opts_frame, text="Regulärer Ausdruck (Regex)", variable=self._is_regex_var
        ).pack(side="left", padx=(0, 12))
        ttk.Checkbutton(
            opts_frame, text="Groß-/Kleinschreibung beachten", variable=self._case_sensitive_var
        ).pack(side="left")

        row += 1
        ttk.Label(frame, text="Ziel-Drucker:").grid(row=row, column=0, sticky="w", pady=6)
        self._printer_combo = ttk.Combobox(
            frame, textvariable=self._printer_var, values=self._printers, width=36
        )
        self._printer_combo.grid(row=row, column=1, sticky="ew", pady=6)
        ttk.Button(frame, text="↻", width=3, command=self._refresh_printers).grid(
            row=row, column=2, sticky="e", padx=(6, 0), pady=6
        )

        row += 1
        ttk.Label(frame, text="Kopien:").grid(row=row, column=0, sticky="w", pady=4)
        ttk.Spinbox(frame, from_=1, to=99, textvariable=self._copies_var, width=8).grid(
            row=row, column=1, sticky="w", pady=4
        )

        row += 1
        ttk.Label(frame, text="Druckoptionen:").grid(row=row, column=0, sticky="w", pady=4)
        ttk.Combobox(
            frame,
            textvariable=self._settings_var,
            values=_PRINT_SETTING_PRESETS,
            width=40,
        ).grid(row=row, column=1, columnspan=2, sticky="ew", pady=4)

        row += 1
        ttk.Label(
            frame,
            text=(
                "SumatraPDF-Optionen (optional): "
                "fit, noscale, shrink, duplex, monochrome, paper=A4"
            ),
            foreground="#555555",
            font=("", 8),
        ).grid(row=row, column=1, columnspan=2, sticky="w", pady=(0, 6))

        row += 1
        ttk.Label(frame, text="Archiv-Unterordner:").grid(row=row, column=0, sticky="w", pady=4)
        ttk.Entry(frame, textvariable=self._subdir_var, width=42).grid(
            row=row, column=1, columnspan=2, sticky="ew", pady=4
        )

        row += 1
        ttk.Checkbutton(frame, text="Regel aktiv", variable=self._enabled_var).grid(
            row=row, column=1, sticky="w", pady=6
        )

        row += 1
        btn_frame = ttk.Frame(frame)
        btn_frame.grid(row=row, column=0, columnspan=3, sticky="e", pady=(12, 0))
        ttk.Button(btn_frame, text="Abbrechen", command=self._on_cancel).pack(
            side="right", padx=(6, 0)
        )
        ttk.Button(btn_frame, text="Übernehmen", command=self._on_ok).pack(side="right")

    def _refresh_printers(self) -> None:
        self._printers = list_installed_printers()
        self._printer_combo["values"] = self._printers

    def _on_ok(self) -> None:
        name = self._name_var.get().strip()
        pattern = self._pattern_var.get().strip()
        printer = self._printer_var.get().strip()

        if not name:
            messagebox.showerror("Fehlende Eingabe", "Bitte gib einen Regelnamen ein.", parent=self)
            return

        pattern_err = validate_pattern(pattern, self._is_regex_var.get())
        if pattern_err:
            messagebox.showerror("Ungültiges Muster", pattern_err, parent=self)
            return

        if not printer:
            messagebox.showerror(
                "Fehlende Eingabe", "Bitte wähle einen Ziel-Drucker aus.", parent=self
            )
            return

        try:
            copies = max(1, int(self._copies_var.get()))
        except (ValueError, tk.TclError):
            copies = 1

        self.result = PrintRule(
            name=name,
            pattern=pattern,
            printer=printer,
            is_regex=self._is_regex_var.get(),
            case_sensitive=self._case_sensitive_var.get(),
            copies=copies,
            print_settings=self._settings_var.get().strip(),
            archive_subdir=self._subdir_var.get().strip(),
            enabled=self._enabled_var.get(),
        )
        self.destroy()

    def _on_cancel(self) -> None:
        self.result = None
        self.destroy()


class SettingsWindow(tk.Toplevel):
    """Haupt-Einstellungsfenster mit Tabs für Regeln, Allgemein und Protokoll."""

    def __init__(
        self,
        master: tk.Misc,
        service: PdfAutoPrintService,
        config_path: Path,
        log_path: Path,
        on_save: Callable[[AppConfig], None],
        on_close: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(master)
        self.title("PDF-AutoPrinter – Einstellungen & Regeln")
        self.geometry("820x560")
        self.minsize(720, 480)

        self._service = service
        self._config_path = config_path
        self._log_path = log_path
        self._on_save = on_save
        self._on_close = on_close

        cfg = copy.deepcopy(service.config)
        self._rules: list[PrintRule] = list(cfg.rules)
        self._printers: list[str] = list_installed_printers()

        self._watch_dir_var = tk.StringVar(value=cfg.watch_dir)
        self._archive_dir_var = tk.StringVar(value=cfg.archive_dir)
        self._sumatra_var = tk.StringVar(value=cfg.sumatra_path)
        self._start_paused_var = tk.BooleanVar(value=cfg.start_paused)
        self._notifications_var = tk.BooleanVar(value=cfg.notifications)
        self._dry_run_var = tk.BooleanVar(value=cfg.dry_run)
        self._autostart_var = tk.BooleanVar(value=is_autostart_enabled())
        self._stability_wait_var = tk.DoubleVar(value=cfg.stability_wait_seconds)
        self._print_timeout_var = tk.DoubleVar(value=cfg.print_timeout_seconds)

        self._test_filename_var = tk.StringVar()
        self._test_filename_var.trace_add("write", lambda *_: self._update_rule_tester())
        self._sumatra_var.trace_add("write", lambda *_: self._update_sumatra_status())

        self._build_ui()
        self._populate_rules_tree()
        self._refresh_history_tree()
        self._update_status_bar()
        self._update_sumatra_status()
        self._update_rule_tester()

        self.protocol("WM_DELETE_WINDOW", self._handle_close)

    def _build_ui(self) -> None:
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        notebook = ttk.Notebook(self)
        notebook.grid(row=0, column=0, sticky="nsew", padx=10, pady=(10, 6))

        rules_tab = ttk.Frame(notebook, padding=10)
        general_tab = ttk.Frame(notebook, padding=12)
        log_tab = ttk.Frame(notebook, padding=10)

        notebook.add(rules_tab, text="Regeln (Dateiname → Drucker)")
        notebook.add(general_tab, text="Allgemein")
        notebook.add(log_tab, text="Protokoll")

        self._build_rules_tab(rules_tab)
        self._build_general_tab(general_tab)
        self._build_log_tab(log_tab)
        self._build_footer()

    def _build_rules_tab(self, parent: ttk.Frame) -> None:
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(1, weight=1)

        ttk.Label(
            parent,
            text=(
                "Regeln werden von oben nach unten geprüft – die erste passende Regel "
                "druckt das PDF. Dateien ohne Treffer bleiben im Download-Ordner liegen."
            ),
            wraplength=760,
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))

        columns = ("enabled", "name", "pattern", "printer", "copies", "settings", "subdir")
        self._rules_tree = ttk.Treeview(
            parent, columns=columns, show="headings", selectmode="browse"
        )
        headings = [
            ("enabled", "Aktiv", 52),
            ("name", "Name", 130),
            ("pattern", "Muster", 140),
            ("printer", "Drucker", 170),
            ("copies", "Kopien", 55),
            ("settings", "Optionen", 100),
            ("subdir", "Archiv-Ordner", 95),
        ]
        for col, title, width in headings:
            self._rules_tree.heading(col, text=title)
            self._rules_tree.column(col, width=width, anchor="w")

        self._rules_tree.bind("<Double-1>", lambda _e: self._edit_selected_rule())
        self._rules_tree.grid(row=1, column=0, sticky="nsew")

        scrollbar = ttk.Scrollbar(parent, orient="vertical", command=self._rules_tree.yview)
        self._rules_tree.configure(yscrollcommand=scrollbar.set)
        scrollbar.grid(row=1, column=1, sticky="ns")

        btn_bar = ttk.Frame(parent)
        btn_bar.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 10))
        ttk.Button(btn_bar, text="+ Hinzufügen", command=self._add_rule).pack(side="left")
        ttk.Button(btn_bar, text="Bearbeiten", command=self._edit_selected_rule).pack(
            side="left", padx=(6, 0)
        )
        ttk.Button(btn_bar, text="Löschen", command=self._delete_selected_rule).pack(
            side="left", padx=(6, 0)
        )
        ttk.Button(btn_bar, text="▲ Hoch", command=lambda: self._move_selected_rule(-1)).pack(
            side="right", padx=(6, 0)
        )
        ttk.Button(btn_bar, text="▼ Runter", command=lambda: self._move_selected_rule(1)).pack(
            side="right"
        )

        # Live-Regeltester
        tester = ttk.LabelFrame(parent, text="Live-Regeltester", padding=8)
        tester.grid(row=3, column=0, columnspan=2, sticky="ew")
        tester.columnconfigure(1, weight=1)

        ttk.Label(tester, text="Beispiel-Dateiname:").grid(row=0, column=0, sticky="w", padx=(0, 8))
        ttk.Entry(tester, textvariable=self._test_filename_var).grid(row=0, column=1, sticky="ew")
        self._test_result_label = ttk.Label(tester, text="", foreground="#555555")
        self._test_result_label.grid(row=1, column=0, columnspan=2, sticky="w", pady=(6, 0))

    def _build_general_tab(self, parent: ttk.Frame) -> None:
        parent.columnconfigure(1, weight=1)

        row = 0
        ttk.Label(parent, text="Überwachter Ordner:").grid(row=row, column=0, sticky="w", pady=5)
        ttk.Entry(parent, textvariable=self._watch_dir_var).grid(
            row=row, column=1, sticky="ew", padx=6, pady=5
        )
        ttk.Button(
            parent, text="Durchsuchen...", command=lambda: self._browse_dir(self._watch_dir_var)
        ).grid(row=row, column=2, pady=5)

        row += 1
        ttk.Label(
            parent,
            text=f"Leer = Standard-Downloads-Ordner ({self._service.config.effective_watch_dir})",
            foreground="#555555",
            font=("", 8),
        ).grid(row=row, column=1, columnspan=2, sticky="w", padx=6, pady=(0, 6))

        row += 1
        ttk.Label(parent, text="Archiv-Ordner (gedruckt):").grid(
            row=row, column=0, sticky="w", pady=5
        )
        ttk.Entry(parent, textvariable=self._archive_dir_var).grid(
            row=row, column=1, sticky="ew", padx=6, pady=5
        )
        ttk.Button(
            parent, text="Durchsuchen...", command=lambda: self._browse_dir(self._archive_dir_var)
        ).grid(row=row, column=2, pady=5)

        row += 1
        ttk.Label(
            parent,
            text="Leer = Unterordner 'gedruckt' im überwachten Ordner",
            foreground="#555555",
            font=("", 8),
        ).grid(row=row, column=1, columnspan=2, sticky="w", padx=6, pady=(0, 6))

        row += 1
        ttk.Label(parent, text="SumatraPDF.exe:").grid(row=row, column=0, sticky="w", pady=5)
        ttk.Entry(parent, textvariable=self._sumatra_var).grid(
            row=row, column=1, sticky="ew", padx=6, pady=5
        )
        ttk.Button(parent, text="Durchsuchen...", command=self._browse_sumatra).grid(
            row=row, column=2, pady=5
        )

        row += 1
        self._sumatra_status_label = ttk.Label(parent, text="", font=("", 8))
        self._sumatra_status_label.grid(
            row=row, column=1, columnspan=2, sticky="w", padx=6, pady=(0, 10)
        )

        row += 1
        ttk.Checkbutton(
            parent,
            text="Beim Programmstart pausiert starten",
            variable=self._start_paused_var,
        ).grid(row=row, column=1, columnspan=2, sticky="w", padx=6, pady=3)

        row += 1
        ttk.Checkbutton(
            parent,
            text="Windows-Benachrichtigungen bei jedem Druck anzeigen",
            variable=self._notifications_var,
        ).grid(row=row, column=1, columnspan=2, sticky="w", padx=6, pady=3)

        row += 1
        ttk.Checkbutton(
            parent,
            text="Testmodus (Dry-Run: nicht wirklich drucken, nur protokollieren & archivieren)",
            variable=self._dry_run_var,
        ).grid(row=row, column=1, columnspan=2, sticky="w", padx=6, pady=3)

        row += 1
        autostart_cb = ttk.Checkbutton(
            parent,
            text="Automatisch mit Windows starten (Autostart)",
            variable=self._autostart_var,
        )
        if not is_autostart_supported():
            autostart_cb.state(["disabled"])
        autostart_cb.grid(row=row, column=1, columnspan=2, sticky="w", padx=6, pady=3)

        row += 1
        timing_frame = ttk.Frame(parent)
        timing_frame.grid(row=row, column=1, columnspan=2, sticky="w", padx=6, pady=(12, 4))
        ttk.Label(timing_frame, text="Wartezeit Dateistabilität (Sek.):").pack(side="left")
        ttk.Spinbox(
            timing_frame,
            from_=0.2,
            to=10.0,
            increment=0.2,
            textvariable=self._stability_wait_var,
            width=6,
        ).pack(side="left", padx=(6, 16))
        ttk.Label(timing_frame, text="Druck-Timeout (Sek.):").pack(side="left")
        ttk.Spinbox(
            timing_frame,
            from_=10.0,
            to=300.0,
            increment=10.0,
            textvariable=self._print_timeout_var,
            width=6,
        ).pack(side="left", padx=(6, 0))

    def _build_log_tab(self, parent: ttk.Frame) -> None:
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(0, weight=1)

        columns = ("time", "status", "file", "rule", "printer", "message")
        self._log_tree = ttk.Treeview(parent, columns=columns, show="headings")
        for col, title, width in [
            ("time", "Zeit", 72),
            ("status", "Status", 75),
            ("file", "Datei", 170),
            ("rule", "Regel", 110),
            ("printer", "Drucker", 130),
            ("message", "Details", 210),
        ]:
            self._log_tree.heading(col, text=title)
            self._log_tree.column(col, width=width, anchor="w")

        self._log_tree.grid(row=0, column=0, sticky="nsew")
        sb = ttk.Scrollbar(parent, orient="vertical", command=self._log_tree.yview)
        self._log_tree.configure(yscrollcommand=sb.set)
        sb.grid(row=0, column=1, sticky="ns")

        btn_bar = ttk.Frame(parent)
        btn_bar.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        ttk.Button(btn_bar, text="Aktualisieren", command=self._refresh_history_tree).pack(
            side="left"
        )
        ttk.Button(
            btn_bar,
            text="Log-Datei öffnen",
            command=lambda: open_path_in_explorer(self._log_path),
        ).pack(side="left", padx=(6, 0))
        ttk.Button(
            btn_bar,
            text="config.yaml öffnen",
            command=lambda: open_path_in_explorer(self._config_path),
        ).pack(side="left", padx=(6, 0))

    def _build_footer(self) -> None:
        footer = ttk.Frame(self, padding=(10, 4, 10, 10))
        footer.grid(row=1, column=0, sticky="ew")

        self._status_label = ttk.Label(footer, text="")
        self._status_label.pack(side="left")

        self._pause_btn = ttk.Button(footer, text="", command=self._toggle_pause)
        self._pause_btn.pack(side="left", padx=(10, 0))

        ttk.Button(footer, text="Schließen", command=self._handle_close).pack(
            side="right", padx=(6, 0)
        )
        ttk.Button(footer, text="Speichern & Anwenden", command=self._save_all).pack(side="right")

    def _populate_rules_tree(self) -> None:
        for item in self._rules_tree.get_children():
            self._rules_tree.delete(item)
        for idx, rule in enumerate(self._rules):
            self._rules_tree.insert(
                "",
                "end",
                iid=str(idx),
                values=(
                    "✓" if rule.enabled else "—",
                    rule.name,
                    rule.pattern,
                    rule.printer,
                    rule.copies,
                    rule.print_settings,
                    rule.archive_subdir,
                ),
            )
        self._update_rule_tester()

    def _selected_rule_index(self) -> int | None:
        sel = self._rules_tree.selection()
        if not sel:
            return None
        return int(sel[0])

    def _add_rule(self) -> None:
        dlg = RuleEditorDialog(self, self._printers)
        self.wait_window(dlg)
        if dlg.result is not None:
            self._rules.append(dlg.result)
            self._populate_rules_tree()

    def _edit_selected_rule(self) -> None:
        idx = self._selected_rule_index()
        if idx is None:
            return
        dlg = RuleEditorDialog(self, self._printers, initial_rule=self._rules[idx])
        self.wait_window(dlg)
        if dlg.result is not None:
            self._rules[idx] = dlg.result
            self._populate_rules_tree()
            self._rules_tree.selection_set(str(idx))

    def _delete_selected_rule(self) -> None:
        idx = self._selected_rule_index()
        if idx is None:
            return
        rule = self._rules[idx]
        if messagebox.askyesno(
            "Regel löschen", f"Regel '{rule.name}' wirklich löschen?", parent=self
        ):
            del self._rules[idx]
            self._populate_rules_tree()

    def _move_selected_rule(self, delta: int) -> None:
        idx = self._selected_rule_index()
        if idx is None:
            return
        new_idx = idx + delta
        if 0 <= new_idx < len(self._rules):
            self._rules[idx], self._rules[new_idx] = self._rules[new_idx], self._rules[idx]
            self._populate_rules_tree()
            self._rules_tree.selection_set(str(new_idx))

    def _update_rule_tester(self) -> None:
        sample = self._test_filename_var.get().strip()
        if not sample:
            self._test_result_label.config(
                text="Gib oben einen Beispiel-Dateinamen ein (z. B. versand_etikett_42.pdf).",
                foreground="#555555",
            )
            return
        match = find_matching_rule(sample, self._rules)
        if match is not None:
            self._test_result_label.config(
                text=(
                    f"✓ Treffer: Regel „{match.name}“ → "
                    f"Drucker: {match.printer} ({match.copies}x)"
                ),
                foreground="#15803D",
            )
        else:
            self._test_result_label.config(
                text="— Keine aktive Regel passt. Diese Datei würde ignoriert und liegen bleiben.",
                foreground="#64748B",
            )

    def _update_sumatra_status(self) -> None:
        found = find_sumatra_pdf(self._sumatra_var.get())
        if found is not None:
            self._sumatra_status_label.config(text=f"✓ Gefunden: {found}", foreground="#15803D")
        else:
            self._sumatra_status_label.config(
                text=(
                    "⚠ SumatraPDF.exe nicht gefunden – "
                    "bitte neben die App legen oder Pfad wählen."
                ),
                foreground="#B45309",
            )

    def _browse_dir(self, var: tk.StringVar) -> None:
        chosen = filedialog.askdirectory(parent=self, initialdir=var.get() or None)
        if chosen:
            var.set(chosen)

    def _browse_sumatra(self) -> None:
        chosen = filedialog.askopenfilename(
            parent=self,
            title="SumatraPDF.exe auswählen",
            filetypes=[("Ausführbare Dateien", "*.exe"), ("Alle Dateien", "*.*")],
        )
        if chosen:
            self._sumatra_var.set(chosen)

    def _refresh_history_tree(self) -> None:
        for item in self._log_tree.get_children():
            self._log_tree.delete(item)
        status_labels = {
            "printed": "Gedruckt",
            "dry_run": "Testmodus",
            "ignored": "Ignoriert",
            "error": "Fehler",
        }
        for event in self._service.history:
            self._log_tree.insert(
                "",
                "end",
                values=(
                    event.timestamp.strftime("%H:%M:%S"),
                    status_labels.get(event.status, event.status),
                    event.filename,
                    event.rule_name,
                    event.printer,
                    event.message,
                ),
            )

    def _update_status_bar(self) -> None:
        if self._service.is_paused:
            self._status_label.config(text="● Pausiert", foreground="#D97706")
            self._pause_btn.config(text="Fortsetzen")
        else:
            self._status_label.config(text="● Aktiv", foreground="#16A34A")
            self._pause_btn.config(text="Pausieren")

    def _toggle_pause(self) -> None:
        self._service.toggle_pause()
        self._update_status_bar()

    def refresh_external_updates(self) -> None:
        """Aktualisiert Statusleiste und Protokoll bei Events aus dem Hintergrund."""
        self._update_status_bar()
        self._refresh_history_tree()

    def _save_all(self) -> None:
        try:
            stability_wait = max(0.1, float(self._stability_wait_var.get()))
            print_timeout = max(5.0, float(self._print_timeout_var.get()))
        except (ValueError, tk.TclError):
            messagebox.showerror(
                "Ungültige Werte",
                "Bitte gib gültige Zahlen für Wartezeit und Timeout ein.",
                parent=self,
            )
            return

        new_config = AppConfig(
            watch_dir=self._watch_dir_var.get().strip(),
            archive_dir=self._archive_dir_var.get().strip(),
            sumatra_path=self._sumatra_var.get().strip(),
            start_paused=self._start_paused_var.get(),
            notifications=self._notifications_var.get(),
            dry_run=self._dry_run_var.get(),
            stability_wait_seconds=stability_wait,
            stability_timeout_seconds=self._service.config.stability_timeout_seconds,
            print_timeout_seconds=print_timeout,
            rules=copy.deepcopy(self._rules),
        )

        try:
            if is_autostart_supported():
                set_autostart(self._autostart_var.get())
            self._on_save(new_config)
        except Exception as exc:
            messagebox.showerror(
                "Speichern fehlgeschlagen",
                f"Konfiguration konnte nicht gespeichert werden:\n{exc}",
                parent=self,
            )
            return

        messagebox.showinfo(
            "Gespeichert",
            "Die Einstellungen und Regeln wurden gespeichert und sind sofort aktiv.",
            parent=self,
        )

    def _handle_close(self) -> None:
        if self._on_close:
            self._on_close()
        self.destroy()
