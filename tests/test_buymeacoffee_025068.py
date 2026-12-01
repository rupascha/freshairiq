from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMP = ROOT / "custom_components" / "freshairiq"

def test_buy_me_a_coffee_funding_and_readme():
    funding = (ROOT / ".github" / "FUNDING.yml").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "buy_me_a_coffee: freshairiq" in funding
    assert "https://buymeacoffee.com/freshairiq" in readme
    # 0.26.7.3: one clickable image button per language, right after the house map picture and before the features
    for name, text in (("README.md", "If FreshAirIQ helps you in everyday life and you’d like to support my work, I’m happy about a coffee."),
                       ("README_DE.md", "Ich entwickle FreshAirIQ in meiner Freizeit und stelle es kostenlos zur Verfügung. Wenn dir FreshAirIQ im Alltag hilft und du meine Arbeit unterstützen möchtest, freue ich mich über einen Kaffee.")):
        page = (ROOT / name).read_text(encoding="utf-8")
        button = '<a href="https://buymeacoffee.com/freshairiq"><img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/images/buy_me_a_coffee.png"'
        assert page.count("buymeacoffee.com/freshairiq") == 1 and page.count(button) == 1, name
        hero = page.index("docs/images/house_map_marketplace_")
        assert hero < page.index(text) < page.index(button) < page.index("## Quick start" if name == "README.md" else "## Schnellstart"), name
        assert page.index(button) < page.index("## Features" if name == "README.md" else "## Funktionen"), name
    assert (ROOT / "docs" / "images" / "buy_me_a_coffee.png").is_file()
