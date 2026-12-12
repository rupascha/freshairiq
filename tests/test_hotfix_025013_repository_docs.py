from pathlib import Path
import json
ROOT = Path(__file__).resolve().parents[1]

def test_release_notes_are_not_in_repository_root():
    assert not list(ROOT.glob("RELEASE_NOTES_*.md"))

def test_current_release_notes_live_in_docs_folder():
    version = json.loads((ROOT / "custom_components/freshairiq/manifest.json").read_text())["version"]
    assert (ROOT / "docs" / "releases" / f"RELEASE_NOTES_{version}.md").is_file()

def test_readme_has_english_counterpart_and_language_switch():
    de = (ROOT / "README_DE.md").read_text(encoding="utf-8")
    en = (ROOT / "README.md").read_text(encoding="utf-8")
    # 0.26.7.3: README_DE.md is German again; both name each other right below the title
    assert "**English** · [Deutsch](https://github.com/rupascha/freshairiq/blob/main/README_DE.md)" in en
    assert "[English](https://github.com/rupascha/freshairiq/blob/main/README.md) · **Deutsch**" in de
    for text, title in ((en, "**English**"), (de, "**Deutsch**")):
        assert text.index(title) < text.index("<img", text.index("# FreshAirIQ"))
    assert "Installation mit HACS und dem Marketplace" in de and "Diagnose & Datenschutz" in de and "Technische Grundsätze" in de
    assert "Installation via HACS" in en
    assert "Diagnostics & privacy" in en
    assert "Technical principles" in en

def test_release_tooling_uses_docs_release_folder():
    for rel in ("tools/github_release_gate.py", "tools/reliability_foundation_gate.py", "tools/bump_release_version.py"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert "docs" in text and "releases" in text


def _section(text, start, end):
    return text[text.index(start):text.index(end, text.index(start))]


def test_installation_follows_the_hacs_default_list():
    # 1.1.1: FreshAirIQ is in the HACS default list (hacs/default#14118); no custom repository step for users
    en = (ROOT / "README.md").read_text(encoding="utf-8")
    de = (ROOT / "README_DE.md").read_text(encoding="utf-8")
    assert en == (ROOT / "README_EN.md").read_text(encoding="utf-8")
    link = "https://my.home-assistant.io/redirect/hacs_repository/?owner=rupascha&repository=freshairiq&category=integration"
    badge = "https://my.home-assistant.io/badges/hacs_repository.svg"
    for text, install, manual, quick, default, search, existing in (
        (en, "## Installation via HACS and the Marketplace", "## Manual installation", "## Quick start: one room",
         "officially part of the HACS default list", "2. Search for **FreshAirIQ**.", "**Already installed?** Nothing to do"),
        (de, "## Installation mit HACS und dem Marketplace", "## Manuelle Installation", "## Schnellstart: ein Raum",
         "offiziell in der HACS-Standardliste enthalten", "2. Nach **FreshAirIQ** suchen.", "**Bereits installiert?** Nichts zu tun"),
    ):
        section = _section(text, install, manual)
        assert "https://github.com/hacs/default/pull/14118" in section and default in section and search in section
        assert existing in section and badge in section and link in section
        assert "Marketplace" in section and "HACS" in section and "2026.11" in section
        assert "Custom repositories" not in section and "Benutzerdefinierte Repositories" not in section
        assert "`https://github.com/rupascha/freshairiq` als" not in section and "as an **Integration** repository" not in section
        steps = [line for line in section.splitlines() if line[:3] in {"1. ", "2. ", "3. ", "4. ", "5. ", "6. "}]
        assert len(steps) == 6 and "→ FreshAirIQ" in steps[4]
        assert "freshairiq.zip" in text[text.index(manual):]
        quick_start = _section(text, quick, "\n2. ")
        assert "FreshAirIQ" in quick_start and link in quick_start and "2026.11" in quick_start
    setup = (ROOT / "HACS_BETA_SETUP.md").read_text(encoding="utf-8")
    users = _section(setup, "## Installation for users", "## Beta release discipline")
    assert "default list" in setup[:400] and "https://github.com/hacs/default/pull/14118" in setup
    assert "Search for **FreshAirIQ**" in users and "Custom repositories" not in users and "need to change nothing" in users
    assert "## One-time setup for the repository owner" in setup
