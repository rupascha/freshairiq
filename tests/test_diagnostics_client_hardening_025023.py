"""Static contracts for v0.25.1.19 Diagnostics Client Hardening."""
from __future__ import annotations
from tests.release_version import CURRENT_RELEASE_VERSION

import json
from pathlib import Path
from tests._source import module_source

ROOT = Path(__file__).resolve().parents[1]
COMP = ROOT / "custom_components/freshairiq"


def test_version_and_hub_are_scoped_to_private_local_staging():
    const = (COMP / "const.py").read_text(encoding="utf-8")
    manifest = json.loads((COMP / "manifest.json").read_text(encoding="utf-8"))
    assert f'VERSION = "{CURRENT_RELEASE_VERSION}"' in const
    assert manifest["version"] == CURRENT_RELEASE_VERSION
    assert 'DIAGNOSTICS_HUB_ENDPOINT = "https://diagnostics.freshairiq.com"' in const


def test_manual_diagnostics_export_path_is_still_present_and_independent():
    diagnostics = module_source("diagnostics")
    card = (COMP / "frontend/freshairiq-card.js").read_text(encoding="utf-8")
    assert "async def async_export" in diagnostics
    assert 'url = "/api/freshairiq/diagnostics"' in diagnostics
    assert 'id="diagnostics-export"' in card
    assert '<b>${t("support.export_file")}</b><span>${t("support.export_action")}</span>' in card
    assert 'callApi("GET", "freshairiq/diagnostics")' in card


def test_runtime_client_uses_chunking_incremental_cursor_and_idempotency():
    telemetry = module_source("telemetry")
    assert "build_upload_chunks" in telemetry
    assert "DEFAULT_MAX_UPLOAD_RECORDS" not in telemetry
    # 1.1.1: the batch is selected after the confirmed local position (or inside a pending recovery range);
    # the hub's cursor stays the wire contract and the chunks do not select a second time by its time
    assert 'cursor, position = self._state.get("last_record_cursor"), self._state.get("transport_progress")' in telemetry
    assert "after_cursor=cursor," in telemetry and "preselected=True," in telemetry
    # 0.26.7.3: the cursor moves with the complete batch, not per chunk.
    assert 'self._state["last_record_cursor"] = cursor' in telemetry
    assert '"Idempotency-Key": str(chunk.get("chunk_id") or "")' in telemetry
    assert '"X-FreshAirIQ-Chunk-ID"' in telemetry
    assert '"X-FreshAirIQ-Batch-ID"' in telemetry


def test_transport_v2_declares_analysis_equivalence_and_no_history_trimming():
    transport = module_source("diagnostic_transport")
    assert "UPLOAD_SCHEMA_VERSION = 2" in transport
    assert '"analysis_equivalent": True' in transport
    # 1.1.1: a cursor-selected batch is the retained history only when no further backlog awaits confirmation
    assert '"full_retained_history": completeness is None or completeness.get("backlog_complete_in_batch") is True' in transport
    assert '"incremental_after_first_ack": True' in transport
    assert "build_upload_chunks" in transport
    assert "select_records_after_cursor" in transport
    assert "record_ids" in transport


def test_quality_policy_requires_hardening_contract_and_release_suffix():
    policy = json.loads((ROOT / "quality/quality_policy.json").read_text(encoding="utf-8"))
    assert policy["version"] == CURRENT_RELEASE_VERSION
    assert "tests/test_diagnostics_client_hardening_025023.py" in policy["robustness"]["required_test_files"]
    assert str(policy["release"]["artifact_suffix"]).strip()
