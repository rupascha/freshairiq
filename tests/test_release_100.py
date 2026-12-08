"""1.0.0: the first three-part version after 0.26.7.2 – parsers, bump tool, release notes and artifact name."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from tests.release_version import CURRENT_RELEASE_VERSION

ROOT = Path(__file__).resolve().parents[1]
COMP = ROOT / "custom_components/freshairiq"
sys.path.insert(0, str(ROOT / "tools"))
import build_install_zip as biz  # noqa: E402
import bump_release_version as bump  # noqa: E402
import github_release_gate as gate  # noqa: E402


def test_every_current_version_source_carries_the_same_version() -> None:
    assert re.fullmatch(r"\d+\.\d+\.\d+(?:\.\d+)?", CURRENT_RELEASE_VERSION)
    for path in ("quality/quality_policy.json", "quality/performance_baseline.json", "package.json"):
        assert json.loads((ROOT / path).read_text(encoding="utf-8"))["version"] == CURRENT_RELEASE_VERSION, path
    lock = json.loads((ROOT / "package-lock.json").read_text(encoding="utf-8"))
    assert lock["version"] == lock["packages"][""]["version"] == CURRENT_RELEASE_VERSION
    assert f'VERSION = "{CURRENT_RELEASE_VERSION}"' in (COMP / "const.py").read_text(encoding="utf-8")
    for name in ("freshairiq-card.js", "freshairiq-panel.js", "freshairiq-loader.js", "freshairiq-house-card.js", "freshairiq-house-editor.js"):
        assert (COMP / "frontend" / name).read_text(encoding="utf-8").startswith(f'const FAIQ_VERSION = "{CURRENT_RELEASE_VERSION}";'), name


def test_release_tools_accept_three_and_four_part_versions() -> None:
    for version in ("1.0.0", "1.0.1", "0.26.7.2", "0.26.7.3"):
        assert gate.VERSION_RE.fullmatch(version) and biz.VERSION_RE.fullmatch(version), version
    for version in ("1.0", "1", "v1.0.0", "1.0.0.0.0"):
        assert not biz.VERSION_RE.fullmatch(version), version
    assert (1, 0, 0) > (0, 26, 7, 3)                                     # the bump tool compares integer tuples


def test_bump_tool_replaces_only_the_version_itself() -> None:
    lock = '"version": "1.0.0", "node": ">=11.0.0", "x": "21.0.0", "y": "1.0.0.4"'
    assert bump.replace_version(lock, "1.0.0", "1.0.1") == '"version": "1.0.1", "node": ">=11.0.0", "x": "21.0.0", "y": "1.0.0.4"'
    assert bump.replace_version('const FAIQ_VERSION = "0.26.7.3";', "0.26.7.3", "1.0.0") == 'const FAIQ_VERSION = "1.0.0";'
    assert bump.replace_version("10.26.7.3 0.26.7.30", "0.26.7.3", "1.0.0") == "10.26.7.3 0.26.7.30"
    source = (ROOT / "tools/bump_release_version.py").read_text(encoding="utf-8")
    assert r"\d+\.\d+\.\d+(?:\.\d+)?" in source and "replace_version(s, old, new)" in source


def test_release_notes_are_german_and_english_and_there_is_no_entry_for_the_unpublished_0263() -> None:
    for version in ("1.0.0", CURRENT_RELEASE_VERSION):                # 1.0.1: the 1.0.0 notes stay as published
        notes = (ROOT / f"docs/releases/RELEASE_NOTES_{version}.md").read_text(encoding="utf-8")
        english, german = notes.split(f"# FreshAirIQ {version} – Deutsch", 1)
        assert english.startswith(f"# FreshAirIQ {version}\n")
        assert english.count("\n## ") == german.count("\n## ")         # every section in both languages
    english, german = (ROOT / "docs/releases/RELEASE_NOTES_1.0.0.md").read_text(encoding="utf-8").split("# FreshAirIQ 1.0.0 – Deutsch", 1)
    for text in ("CO₂ at the minimum airing temperature", "Drying laundry", "Settings that explain themselves", "5 min left"):
        assert text in english, text
    for text in ("CO₂ an der Mindesttemperatur beim Lüften", "Wäsche trocknen", "Einstellungen, die sich selbst erklären", "noch 5 Min."):
        assert text in german, text
    assert not (ROOT / "docs/releases/RELEASE_NOTES_0.26.7.3.md").exists()
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "\n## 0.26.7.3" not in changelog and changelog.startswith(f"## {CURRENT_RELEASE_VERSION}\n")


def test_clean_artifact_name() -> None:
    policy = json.loads((ROOT / "quality/quality_policy.json").read_text(encoding="utf-8"))
    assert f"FreshAirIQ-v{policy['version']}-{policy['release']['artifact_suffix']}" == f"FreshAirIQ-v{CURRENT_RELEASE_VERSION}-CLEAN"
    assert "beta" not in policy["release"]["artifact_suffix"].lower()
