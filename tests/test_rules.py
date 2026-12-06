"""Tests für die Dateinamen-Regel-Engine."""

from pdf_autoprinter.config import PrintRule
from pdf_autoprinter.rules import find_matching_rule, matches_rule, validate_pattern


def test_wildcard_matching_case_insensitive() -> None:
    rule = PrintRule(name="Etiketten", pattern="*etikett*", printer="Zebra")
    assert matches_rule("DHL_Etikett_12345.pdf", rule) is True
    assert matches_rule("rechnung_12345.pdf", rule) is False


def test_wildcard_matches_stem_without_pdf_extension() -> None:
    rule = PrintRule(name="Lieferscheine", pattern="lieferschein_*", printer="HP")
    assert matches_rule("lieferschein_2026_01.pdf", rule) is True
    assert matches_rule("2026_lieferschein.pdf", rule) is False


def test_plain_text_without_wildcards_matches_substring() -> None:
    rule = PrintRule(name="Rechnungen", pattern="rechnung", printer="HP")
    assert matches_rule("2026-11-23_Rechnung_991.pdf", rule) is True
    assert matches_rule("packliste_991.pdf", rule) is False


def test_case_sensitive_rule() -> None:
    rule = PrintRule(
        name="Exact Case", pattern="DHL_*", printer="Zebra", case_sensitive=True
    )
    assert matches_rule("DHL_123.pdf", rule) is True
    assert matches_rule("dhl_123.pdf", rule) is False


def test_regex_matching_and_invalid_regex() -> None:
    valid = PrintRule(
        name="Auftragsnummer", pattern=r"^AUF-\d{4}\.pdf$", printer="Laser", is_regex=True
    )
    assert matches_rule("AUF-1234.pdf", valid) is True
    assert matches_rule("AUF-12.pdf", valid) is False

    invalid = PrintRule(name="Kaputt", pattern="[unclosed", printer="Laser", is_regex=True)
    assert matches_rule("test.pdf", invalid) is False
    assert validate_pattern("[unclosed", is_regex=True) is not None
    assert validate_pattern(r"^AUF-\d+$", is_regex=True) is None


def test_first_enabled_rule_wins() -> None:
    rules = [
        PrintRule(name="Deaktiviert", pattern="*etikett*", printer="Alt", enabled=False),
        PrintRule(name="Spezifisch", pattern="dhl_etikett_*", printer="Zebra DHL"),
        PrintRule(name="Allgemein", pattern="*etikett*", printer="Zebra Standard"),
    ]
    matched = find_matching_rule("DHL_Etikett_42.pdf", rules)
    assert matched is not None
    assert matched.name == "Spezifisch"
    assert matched.printer == "Zebra DHL"

    matched_generic = find_matching_rule("dpd_etikett_42.pdf", rules)
    assert matched_generic is not None
    assert matched_generic.name == "Allgemein"

    assert find_matching_rule("sonstiges_dokument.pdf", rules) is None
