import json
import random
import tempfile
import unittest
from pathlib import Path

from falseok.memory import SiteMemory, _key, _simhash, check_pages_with_memory

_WORDS = ("river stone garden lamp window copper bread violet harbor summer ladder pocket silver orchard cable "
          "meadow pillow ticket marble engine candle forest basket mirror canvas rocket velvet saddle thunder "
          "crystal planet wander gentle bright quiet narrow simple honest steady rapid patient careful").split()


def _prose(seed: int, words: int = 400) -> str:
    """Made-up paragraphs, the same for the same seed."""
    rng = random.Random(seed)
    out = []
    for _ in range(words // 20):
        out.append("<p>" + " ".join(rng.choice(_WORDS) for _ in range(20)) + ".</p>")
    return "".join(out)


def _page(title: str, body: str) -> str:
    """A small but complete HTML page with a shared menu and footer."""
    menu = "<nav><a href='/'>Home</a> <a href='/shop'>Shop</a> <a href='/about'>About us</a></nav>"
    return (f"<html><head><title>{title}</title></head><body>{menu}<main><h1>{title}</h1>{body}</main>"
            "<footer>Example Store, all rights reserved.</footer></body></html>")


HOME = _page("Example Store", _prose(1))
ARTICLE = _page("Copper lamps", _prose(2))
OTHER = _page("Garden tools", _prose(3))
SHELL = _page("Example App", "<p>Loading the app, please wait while everything starts up for you today.</p>" * 3)


def _check(mem, html, url):
    """Check one page with the memory, status 200, the address given."""
    return mem.check_page(html, status=200, url=url, final_url=url)


class MemoryTests(unittest.TestCase):
    def test_home_copy_at_deep_address(self):
        mem = SiteMemory()
        self.assertTrue(_check(mem, HOME, "https://www.example.org/").ok)
        r = _check(mem, HOME, "https://example.org/products/blue-widget-42")
        self.assertEqual(r.verdict, "soft_404")
        self.assertEqual(r.action, "drop")
        self.assertEqual(r.signals[-1].id, "same-as-home")
        self.assertEqual(r.confidence, "high")

    def test_real_deep_page_stays_ok(self):
        mem = SiteMemory()
        _check(mem, HOME, "https://example.org/")
        self.assertTrue(_check(mem, ARTICLE, "https://example.org/lamps/copper").ok)
        self.assertTrue(_check(mem, OTHER, "https://example.org/garden").ok)

    def test_must_not_trigger(self):
        mem = SiteMemory()
        _check(mem, HOME, "https://example.org/")
        for url in ("https://example.org/", "https://example.org/?ref=mail", "https://example.org/index.html",
                    "https://example.org/en/", "https://example.org/de", "https://example.org/page/2",
                    "https://example.org/en/page/3/", "https://other.example.net/deep/path"):
            self.assertTrue(_check(mem, HOME, url).ok, url)

    def test_variants_of_one_path_are_one_page(self):
        mem = SiteMemory()
        for url in ("https://example.org/shop", "https://example.org/shop/", "https://example.org/shop?sort=new",
                    "https://example.org/en/shop", "https://example.org/shop/page/2"):
            self.assertTrue(_check(mem, OTHER, url).ok, url)
        self.assertEqual(len(mem), 1)

    def test_same_page_at_other_paths(self):
        mem = SiteMemory()
        _check(mem, OTHER, "https://example.org/a")
        self.assertTrue(_check(mem, OTHER, "https://example.org/b").ok)  # one other path: not enough
        r = _check(mem, OTHER, "https://example.org/c")
        self.assertEqual((r.verdict, r.signals[-1].id, r.confidence), ("soft_404", "same-as-other-pages", "medium"))

    def test_app_shell_never_triggers(self):
        mem = SiteMemory()
        _check(mem, SHELL, "https://app.example.org/")
        for path in ("/a", "/b", "/c", "/d"):
            self.assertNotEqual(_check(mem, SHELL, "https://app.example.org" + path).verdict, "soft_404")

    def test_no_address_no_memory(self):
        mem = SiteMemory()
        self.assertTrue(mem.check_page(HOME, status=200).ok)
        self.assertEqual(len(mem), 0)

    def test_bytes_and_text_agree(self):
        a, b = SiteMemory(), SiteMemory()
        _check(a, HOME, "https://example.org/")
        _check(b, HOME.encode(), "https://example.org/")
        self.assertEqual(a.to_dict(), b.to_dict())

    def test_save_load_round_trip(self):
        mem = SiteMemory()
        _check(mem, HOME, "https://example.org/")
        _check(mem, ARTICLE, "https://example.org/lamps")
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "mem.json"
            mem.save(path)
            json.loads(path.read_text())  # plain JSON
            back = SiteMemory.load(path)
        self.assertEqual(back.to_dict(), mem.to_dict())
        self.assertEqual(_check(back, HOME, "https://example.org/x/y").verdict, "soft_404")

    def test_bounded(self):
        mem = SiteMemory(per_host=3)
        for i in range(6):
            _check(mem, _page(f"Item {i}", _prose(100 + i)), f"https://example.org/item/{i}a")
        self.assertEqual(len(mem), 3)
        self.assertEqual(list(mem.hosts["example.org"]), ["/item/3a", "/item/4a", "/item/5a"])

    def test_deterministic(self):
        self.assertEqual(_simhash("one two three four five"), _simhash("one two three four five"))
        self.assertEqual(_simhash("One two three, four five"), (0xE454BA7571E23B33, 3))  # same in every process
        self.assertEqual(_key("/EN/Shop/Page/2/"), "/shop")

    def test_batch_order_does_not_matter(self):
        items = [{"html": HOME, "url": "https://example.org/missing/thing", "status": 200},
                 {"html": ARTICLE, "url": "https://example.org/lamps", "status": 200},
                 {"html": HOME, "url": "https://example.org/", "status": 200}]
        for order in (items, items[::-1]):
            got = {i["url"]: r.verdict for i, r in zip(order, check_pages_with_memory(order))}
            self.assertEqual(got, {"https://example.org/missing/thing": "soft_404",
                                   "https://example.org/lamps": "ok", "https://example.org/": "ok"})


if __name__ == "__main__":
    unittest.main()
