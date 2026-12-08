import re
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
    # 1.0.1: PayPal right next to the coffee button, in the same paragraph (both may wrap on narrow screens)
    paypal = '<a href="https://www.paypal.com/ncp/payment/UZ6EQYATFRB2G"><img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/images/paypal.png"'
    for name in ("README.md", "README_EN.md", "README_DE.md"):
        page = (ROOT / name).read_text(encoding="utf-8")
        assert page.count("paypal.com") == 1 and page.count(paypal) == 1, name
        paragraph = page[page.rindex("<p", 0, page.index(paypal)):page.index("</p>", page.index(paypal))]
        assert "buymeacoffee.com/freshairiq" in paragraph and paragraph.count("<a ") == 2, name
        assert re.search(r'<img src="https://raw\.githubusercontent\.com/rupascha/freshairiq/main/docs/images/buy_me_a_coffee\.png"[^>]* width="220"></a> '
                         + re.escape(paypal) + r' alt="[^"]*PayPal[^"]*" width="220"></a>', paragraph), name
    assert (ROOT / "docs" / "images" / "buy_me_a_coffee.png").is_file()
    assert (ROOT / "docs" / "images" / "paypal.png").is_file()
