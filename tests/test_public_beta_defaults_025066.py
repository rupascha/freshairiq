"""Regression contracts for v0.25.1.19 public-beta defaults and README assets."""
from tests.release_version import CURRENT_RELEASE_VERSION
from pathlib import Path
import json
from tests._source import module_source

ROOT = Path(__file__).resolve().parents[1]
COMP = ROOT / "custom_components" / "freshairiq"


def test_public_beta_diagnostics_defaults():
    const = (COMP / "const.py").read_text(encoding="utf-8")
    flow = module_source("config_flow")
    assert '"diagnostics_reporting_mode": "daily"' in const
    assert '"diagnostics_include_client_context": True' in const
    assert 'current.get("diagnostics_reporting_mode", "daily")' in flow
    assert 'current.get("diagnostics_include_client_context", True)' in flow


def test_public_beta_readme_and_screenshots_are_packaged():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    # 0.26.7.3: the released version is described as stable, no beta status or beta call any more
    assert "FreshAirIQ · stable release" in readme and "Public Beta" not in readme and "beta" not in readme.lower()
    assert "the default cadence is **“Daily”**" in readme
    assert "device/browser context" in readme
    screenshots = ROOT / "docs" / "screenshots"
    expected = {
        "00-freshy-dashboard.jpeg", "01-house-ventilation.jpeg", "02-room-overview.jpeg",
        "03-intelligence-overview.jpeg", "04-model-quality.jpeg",
        "05-learning-home.jpeg", "06-learning-forecast.jpeg",
        "07-water-balance.jpeg", "08-mould-iq.jpeg",
    }
    assert expected <= {p.name for p in screenshots.iterdir() if p.is_file()}


def test_release_versions_are_aligned():
    manifest = json.loads((COMP / "manifest.json").read_text(encoding="utf-8"))
    policy = json.loads((ROOT / "quality" / "quality_policy.json").read_text(encoding="utf-8"))
    package = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
    assert manifest["version"] == policy["version"] == package["version"] == CURRENT_RELEASE_VERSION
    assert f'VERSION = "{CURRENT_RELEASE_VERSION}"' in (COMP / "const.py").read_text(encoding="utf-8")
