from pathlib import Path
import json
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def test_github_hacs_source_gate_passes_current_release():
    result = subprocess.run(
        [sys.executable, "tools/github_release_gate.py", "--source", "."],
        cwd=ROOT, text=True, capture_output=True,
    )
    assert result.returncode == 0, result.stderr
    assert "GitHub/HACS release gate: PASS" in result.stdout


def test_release_builder_invokes_source_and_zip_gates():
    source = (ROOT / "tools/build_release.py").read_text(encoding="utf-8")
    assert '"tools/github_release_gate.py"), "--source"' in source
    assert '"tools/github_release_gate.py"), "--zip"' in source


def test_github_workflows_enforce_release_gate():
    for rel in (".github/workflows/validate.yml", ".github/workflows/release.yml", ".github/workflows/quality.yml"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        if "uses: ./.github/workflows/quality.yml" in text:  # 2026-10-23: validate.yml delegates
            text += (ROOT / ".github/workflows/quality.yml").read_text(encoding="utf-8")
        assert "tools/github_release_gate.py" in text


def test_github_hacs_gate_requires_the_two_original_brand_images_only(tmp_path):
    # 1.1.0 (hassfest brand_images, HACS review): logo and dark variants fall back to icon.png / icon@2x.png
    sys.path.insert(0, str(ROOT / "tools"))
    import github_release_gate as gate
    assert gate.REQUIRED_BRAND == {"icon.png": 256, "icon@2x.png": 512}
    copies = ("dark_icon.png", "dark_icon@2x.png", "dark_logo.png", "dark_logo@2x.png", "logo.png", "logo@2x.png")
    brand = "custom_components/freshairiq/brand/"
    tracked = subprocess.run(["git", "ls-files", brand], cwd=ROOT, text=True, capture_output=True).stdout.split()
    if tracked:
        assert sorted(tracked) == [brand + "icon.png", brand + "icon@2x.png"]
    assert sorted(p.name for p in (ROOT / brand).iterdir()) == ["icon.png", "icon@2x.png"]
    import shutil
    import zipfile
    tree = tmp_path / "tree"
    shutil.copytree(ROOT, tree, ignore=shutil.ignore_patterns(".git", "node_modules", "__pycache__", "test-results", "quality_reports", ".pytest_cache"))
    version = json.loads((ROOT / "custom_components/freshairiq/manifest.json").read_text(encoding="utf-8"))["version"]
    assert gate.check_tree(tree) == (version, [])
    for copy in copies:                                                       # a copy is reported again
        (tree / brand / copy).write_bytes((tree / brand / "icon.png").read_bytes())
        assert gate.check_tree(tree)[1] == [f"unexpected local brand asset (Home Assistant falls back to icon.png / icon@2x.png): {brand}{copy}"]
        (tree / brand / copy).unlink()
    small = (tree / brand / "icon.png").read_bytes()
    (tree / brand / "icon@2x.png").write_bytes(small)                         # wrong size
    assert gate.check_tree(tree)[1] == [f"local brand asset must be a 512 x 512 PNG: {brand}icon@2x.png"]
    (tree / brand / "icon@2x.png").unlink()
    assert gate.check_tree(tree)[1] == [f"missing required local brand asset: {brand}icon@2x.png"]
    archive = tmp_path / "release.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        for path in sorted(p for p in tree.rglob("*") if p.is_file()):
            zf.write(path, "FreshAirIQ/" + path.relative_to(tree).as_posix())
        zf.writestr("FreshAirIQ/" + brand + "icon@2x.png", (ROOT / brand / "icon@2x.png").read_bytes())
        zf.writestr("FreshAirIQ/" + brand + "logo.png", small)
    assert gate.check_zip(archive)[1] == [f"unexpected local brand asset (Home Assistant falls back to icon.png / icon@2x.png): {brand}logo.png"]


def test_github_hacs_gate_requires_current_changelog_entry():
    source = (ROOT / "tools/github_release_gate.py").read_text(encoding="utf-8")
    assert '"CHANGELOG.md"' in source
    assert "CHANGELOG.md is missing an entry for manifest version" in source
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "## 0.25.1.18" in changelog

