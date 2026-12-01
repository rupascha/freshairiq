from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CARD = (ROOT / "custom_components/freshairiq/frontend/freshairiq-card.js").read_text(encoding="utf-8")

def test_root_overlays_capture_and_restore_dashboard_viewport():
    assert CARD.count("this._captureOverlayViewport()") >= 5
    assert "else { if (!this._dialogOpen) this._captureOverlayViewport(); this._resetInfoNavigation(); }" in CARD
    assert "if (!this._dialogOpen) this._restoreOverlayViewport();" in CARD
    assert "this._render(); this._restoreOverlayViewport();" in CARD

def test_live_freshy_has_no_external_wind_stripes():
    assert ".ai-compact.live .ai-wind{display:none}" in CARD
    assert "repeating-linear-gradient(to bottom" not in CARD
    assert "@keyframes faiqWindTrail" not in CARD

def test_hacs_readme_is_english_with_german_link_and_freshy_screenshot():
    readme=(ROOT / "README.md").read_text(encoding="utf-8")
    german=(ROOT / "README_DE.md").read_text(encoding="utf-8")
    # 0.26.7.3: the shown README is English and links the German one; the first two sentences say what FreshAirIQ is for
    assert "[Deutsch](https://github.com/rupascha/freshairiq/blob/main/README_DE.md)" in readme
    assert "FreshAirIQ shows you in Home Assistant when and where airing is worthwhile and what it will achieve" in readme
    assert "tells you when the window can be closed again" in readme
    assert "FreshAirIQ zeigt dir in Home Assistant, wann und wo sich Lüften lohnt und was es bringt" in german
    assert "wann das Fenster wieder zu kann" in german
    assert "docs/screenshots/00-freshy-dashboard.jpeg" in readme and "docs/screenshots/de/00-freshy-dashboard.jpeg" in german
    assert (ROOT / "docs/screenshots/00-freshy-dashboard.jpeg").is_file()
    # three cards: the house map first, Classic as the detailed card, only Freshy experimental and to become more compact
    for text, heads, experimental, compact in (
        (readme, ("### House map", "### Classic", "### Freshy – experimental"), "experimental", "more compact"),
        (german, ("### Hauskarte", "### Classic", "### Freshy – experimentell"), "experimentell", "kompakter"),
    ):
        assert [text.index(h) for h in heads] == sorted(text.index(h) for h in heads)
        freshy = text[text.index(heads[2]):text.index("###", text.index(heads[2]) + 3)]
        assert compact in freshy
        assert text.lower().count(experimental) == text[text.index(heads[2]):].lower().count(experimental), "only Freshy is experimental"
