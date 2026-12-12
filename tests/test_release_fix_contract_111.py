"""1.1.1: the structured fix block of the release notes follows the Diagnostics Hub's release contract (schema 1).

The hub reads only a valid block as reliable evidence; prose fix statements are a weak hint. The notes therefore
carry the block and name no support code, fingerprint or feedback ID in prose.
"""
from __future__ import annotations

import json
from pathlib import Path
import re

from tests.release_version import CURRENT_RELEASE_VERSION

ROOT = Path(__file__).resolve().parents[1]
# the hub's patterns (freshairiq_hub.release_insights, Hub 1.0.0)
BLOCK = re.compile(r"<!--\s*freshairiq-fixes\s*(\{.*?\})\s*-->", re.S | re.I)
SUPPORT_CODE = re.compile(r"\bFAIQ-(?!FB-)[A-Z][A-Z0-9]*(?:-[A-Z][A-Z0-9]*)*-\d{3}\b")
FEEDBACK_ID = re.compile(r"FAIQ-FB-[0-9A-F]{12}")
FINGERPRINT = re.compile(r"[A-Za-z0-9_-]{16,128}")
ISSUE = re.compile(r"([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)#(\d{1,6})")


def _notes() -> str:
    return (ROOT / "docs/releases" / f"RELEASE_NOTES_{CURRENT_RELEASE_VERSION}.md").read_text(encoding="utf-8")


def _validate(block: str) -> list[dict]:
    data = json.loads(block)
    assert data["schema"] == 1 and isinstance(data["fixes"], list)
    for fix in data["fixes"]:
        assert fix["type"] in ("fix", "improvement") and isinstance(fix.get("note"), str) and fix["note"].strip()
        assert all(SUPPORT_CODE.fullmatch(code) for code in fix.get("support_codes", []))
        assert all(FEEDBACK_ID.fullmatch(fid) for fid in fix.get("feedback_ids", []))
        assert all(FINGERPRINT.fullmatch(fp) for fp in fix.get("fingerprints", []))
        for issue in fix.get("github_issues", []):
            match = ISSUE.fullmatch(issue)
            assert match and match.group(1).lower() == "rupascha/freshairiq"
    return data["fixes"]


def test_the_release_notes_carry_one_valid_structured_block():
    notes = _notes()
    blocks = BLOCK.findall(notes)
    assert len(blocks) == 1
    fixes = _validate(blocks[0])
    # 1.1.1: no reference could be verified for a fix of this release; the entry is an improvement without references
    assert [fix["type"] for fix in fixes] == ["improvement"]
    assert not any(fix.get(name) for fix in fixes for name in ("support_codes", "github_issues", "feedback_ids", "fingerprints"))


def test_the_prose_names_no_reference_the_hub_could_read_as_a_fix():
    prose = BLOCK.sub(" ", _notes())
    assert not SUPPORT_CODE.search(prose) and not FEEDBACK_ID.search(prose)
    assert not [match for match in ISSUE.finditer(prose) if match.group(1).lower() == "rupascha/freshairiq"]
