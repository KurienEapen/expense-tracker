"""The website has no script tests, so these guard what a page edit can quietly break."""
import re
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

INDEX = Path(__file__).resolve().parents[1] / "static" / "index.html"
VOID = {"area", "base", "br", "col", "hr", "img", "input", "link", "meta", "source", "wbr"}


class Page(HTMLParser):
    """Collects every id, and the links inside the phone's bottom bar and its More sheet."""

    def __init__(self):
        super().__init__()
        self.ids = []
        self.phone_links = set()
        self.open = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get("id"):
            self.ids.append(attrs["id"])
        in_menu = "mobile-nav" in (attrs.get("class") or "").split() or attrs.get("id") == "moreSheet"
        if tag not in VOID:
            self.open.append((tag, in_menu))
        if tag == "a" and any(menu for _, menu in self.open):
            self.phone_links.add(attrs.get("href"))

    def handle_startendtag(self, tag, attrs):
        # An svg shape such as <path/> opens and closes at once
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.open.pop()

    def handle_endtag(self, tag):
        while self.open and self.open.pop()[0] != tag:
            pass


def read_page():
    page = Page()
    page.feed(INDEX.read_text(encoding="utf-8"))
    return page


def test_every_page_can_be_reached_from_the_phone_menu():
    page = read_page()
    sections = {i[len("section"):].lower() for i in page.ids if i.startswith("section")}
    assert "dashboard" in sections
    missing = {name for name in sections if f"#{name}" not in page.phone_links}
    assert not missing, f"no way to open these on a phone: {sorted(missing)}"


def test_no_id_is_used_twice():
    """The script finds everything by id, so a second copy of one (a filter, say) stops working."""
    assert [i for i, n in Counter(read_page().ids).items() if n > 1] == []


def test_no_script_name_is_used_twice():
    """The scripts share one space, so a second function of the same name quietly replaces the first."""
    names = [name for script in INDEX.parent.glob("*.js")
             for name in re.findall(r"^(?:async )?(?:function|const|let) +(\w+)", script.read_text(encoding="utf-8"), re.M)]
    assert [n for n, count in Counter(names).items() if count > 1] == []
