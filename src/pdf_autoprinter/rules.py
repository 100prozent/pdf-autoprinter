"""Dateinamen-Regel-Engine zum Zuordnen von PDFs zu Druckern."""

from __future__ import annotations

import fnmatch
import logging
import re
from collections.abc import Sequence
from pathlib import Path

from pdf_autoprinter.config import PrintRule

logger = logging.getLogger(__name__)

_WILDCARD_CHARS = ("*", "?", "[")


def has_wildcards(pattern: str) -> bool:
    """Prüft, ob ein Muster Glob-/Wildcard-Zeichen enthält."""
    return any(ch in pattern for ch in _WILDCARD_CHARS)


def validate_pattern(pattern: str, is_regex: bool) -> str | None:
    """Validiert ein Muster und gibt bei Fehlern eine Beschreibung zurück, sonst None."""
    cleaned = pattern.strip()
    if not cleaned:
        return "Das Muster darf nicht leer sein."
    if is_regex:
        try:
            re.compile(cleaned)
        except re.error as exc:
            return f"Ungültiger regulärer Ausdruck: {exc}"
    return None


def matches_rule(filename: str | Path, rule: PrintRule) -> bool:
    """Prüft, ob ein Dateiname auf die gegebene Regel passt."""
    if not rule.enabled:
        return False

    pattern = rule.pattern.strip()
    if not pattern:
        return False

    name = Path(filename).name
    stem = Path(name).stem

    if rule.is_regex:
        flags = 0 if rule.case_sensitive else re.IGNORECASE
        try:
            return re.search(pattern, name, flags) is not None
        except re.error as exc:
            logger.warning("Ungültige Regex in Regel '%s' (%s): %s", rule.name, pattern, exc)
            return False

    if not rule.case_sensitive:
        target_name = name.lower()
        target_stem = stem.lower()
        target_pattern = pattern.lower()
    else:
        target_name = name
        target_stem = stem
        target_pattern = pattern

    if has_wildcards(target_pattern):
        return fnmatch.fnmatchcase(target_name, target_pattern) or fnmatch.fnmatchcase(
            target_stem, target_pattern
        )

    # Ohne Wildcards: einfache Teilstring-Suche im Dateinamen
    return target_pattern in target_name


def find_matching_rule(filename: str | Path, rules: Sequence[PrintRule]) -> PrintRule | None:
    """Gibt die erste aktive Regel zurück, die zum Dateinamen passt (sonst None)."""
    for rule in rules:
        if matches_rule(filename, rule):
            return rule
    return None
