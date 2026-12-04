"""B. Page accuracy: false positives on long real pages, false negatives under noise, short legit pages, ReDoS."""
import json
import random
import time
import unittest

from ._util import PAGES, PAGE_KINDS, SAMPLE, SAMPLED, add_cases, check_page, long_page, timed

SITES = ["footer", "nav", "cookie", "script"]


def _plain_sample(rule):
    """The rule's sample as visible text (for title/text rules) or raw markup (html rules)."""
    return SAMPLE[rule["id"]]


class FalsePositiveMaxText(unittest.TestCase):
    """Rules with max_text: a long real page with the marker anywhere must stay ok."""


def _fp_max(rule, kind, site, lang):
    def t(self):
        where = rule.get("in", "text")
        s = SAMPLE[rule["id"]]
        html = long_page(kind, lang, inject=s, where="raw" if where == "html" and site == "script" else site)
        r = check_page(html)
        self.assertNotIn(rule["id"], [x.id for x in r.signals], f"{r.text_length} chars")
        self.assertTrue(r.ok, f"{r.verdict}: {r.reason}")
    return t


add_cases(FalsePositiveMaxText, "fp", [
    (f"{r['id'].replace('-', '_')}_{k}_{s}", (r, k, s, "en")) for r in SAMPLED if r.get("max_text") is not None
    for k in PAGE_KINDS for s in SITES], lambda c: _fp_max(*c))
add_cases(FalsePositiveMaxText, "fp_lang", [
    (f"{r['id'].replace('-', '_')}_{lang}", (r, "product", "footer", lang)) for r in SAMPLED
    if r.get("max_text") is not None for lang in ("de", "ja", "ar")], lambda c: _fp_max(*c))


# Rules without max_text, in places where a real long page plausibly carries them.
NO_MAX_REAL = {
    # title rules: real titles of long pages
    "cf-just-a-moment": [("title", "Just a moment... (lyrics) - Example Songs")],
    "cf-attention": [("footer", "Attention Required! | Cloudflare")],
    "redirect-body": [("title", "301 Redirect vs 302 Found explained - Example Docs"),
                      ("title", "302 Found: when to use it - Example Docs")],
    "robot-check-title": [("title", "Robot Check-in Kiosk K2 review - Example News")],
    "login-title": [("title", "Login page best practices - Example Docs"), ("title", "Sign in with passkeys: a guide - Example Blog")],
    "before-you-continue": [("title", "Read this before you continue your subscription - Example Help")],
    "not-found-title": [("title", "Model 404 running shoe - Example Shop"), ("title", "Not Found: a novel - Example Books"),
                        ("title", "How to design a good 404 page - Example Blog")],
    # text rules: phrases in an article/forum post/FAQ
    "cf-ray-blocked": [("footer", "Seeing 'Sorry, you have been blocked'? Read our help page.")],
    "type-characters": [("footer", "Password tip: type the characters you see on your token.")],
    "search-engine-sorry": [("footer", "Our guide: what to do about 'unusual traffic from your computer network'.")],
    "continue-shopping": [("cookie", "Your cart was saved. Click the button below to continue shopping.")],
    # html rules: markers inside scripts of normal pages
    "cf-challenge-platform": [("raw", "<script>var docs='see /cdn-cgi/challenge-platform/h/b/orchestrate in our docs';</script>")],
    "imperva": [("raw", "<script src='/_Incapsula_Resource?SWJIYLWA=719d34d31c8e3a6e6fffd425f7e032f3&ns=1'></script>")],
    "consent-host": [("raw", "<form hidden action='https://consent.google.com/save'></form>")],
}


class FalsePositiveNoMaxText(unittest.TestCase):
    """Rules without max_text, placed where real long pages carry them: these stay ok only if the rule is safe."""


def _fp_nomax(rid, site, text, kind):
    def t(self):
        if site == "title":
            html = long_page(kind, title=text)
        else:
            html = long_page(kind, inject=text, where=site)
        r = check_page(html)
        self.assertTrue(r.ok, f"{r.verdict}: {r.reason} on a {r.text_length}-char page")
    t.__doc__ = f"rule {rid} has no max_text and fires on a long real {kind} page ({site})."
    return t


add_cases(FalsePositiveNoMaxText, "fp", [
    (f"{rid.replace('-', '_')}_{i}_{k}", (rid, site, text, k)) for rid, lst in NO_MAX_REAL.items()
    for i, (site, text) in enumerate(lst) for k in ("article", "product")], lambda c: _fp_nomax(*c))


# Text rules with max_text but that hit common words on medium/short legit pages (2-3 paragraphs).
SHORT_LEGIT_WORDS = [
    ("forbidden_fruit", "<title>Forbidden Fruit candle - Example Shop</title><h1>Forbidden Fruit candle</h1><p>Hand poured soy candle with apple and fig notes. Burns for 40 hours. Ships in two days.</p><p>Price 19.00</p>"),
    ("slow_down_song", "<title>Slow Down - Example Band - lyrics</title><h1>Slow Down</h1><p>Slow down, you move too fast, the morning comes and the night is past; sing it with me, slow down tonight, the lights are bright.</p>"),
    ("access_denied_film", "<title>Access Denied (2024) - Example Films</title><h1>Access Denied</h1><p>A thriller about a hacker who loses access to her own house. 96 minutes. Rated 7.1 by 2,301 viewers.</p>"),
    ("unusual_activity_faq", "<title>Account FAQ - Example Bank</title><h2>What happens if you see unusual activity?</h2><p>Call us at the number on your card and we will freeze the card for you, free of charge, any day.</p>"),
    ("something_went_wrong_book", "<title>Something Went Wrong: a memoir</title><h1>Something Went Wrong</h1><p>A memoir by A. Writer, 312 pages, paperback, 2025. In stock, ships tomorrow from our warehouse.</p>"),
    ("not_a_robot_toy", "<title>I Am Not A Robot toy - Example Toys</title><h1>I am not a robot</h1><p>A wooden toy robot for kids aged 3 and up, painted by hand, batteries not needed, 22 cm tall.</p>"),
    ("rate_limit_docs", "<title>Rate limits - Example API</title><h1>Rate limits</h1><p>Each key may send 60 calls a minute. When you are rate limited the API answers 429 and a Retry-After header.</p>"),
    ("login_help", "<title>Help - Example App</title><h1>Help</h1><p>You need to log in to save favourites; browsing works without an account. Forgot your password? Reset it here.</p>"),
]


class ShortLegitWords(unittest.TestCase):
    """Short legit pages whose content uses a block word in its normal meaning."""


def _short(html):
    def t(self):
        r = check_page(html + "<p>" + "More ordinary product text for the page. " * 3 + "</p>")
        self.assertTrue(r.ok, f"{r.verdict}: {r.reason}")
    t.__doc__ = "a short legit page using a block word in its normal meaning is flagged."
    return t


add_cases(ShortLegitWords, "page", SHORT_LEGIT_WORDS, _short)


# B2: block fixtures wrapped in invisible noise must keep their verdict.
BIG_CSS = "<style>" + "".join(f".c{i}{{margin:{i}px;color:#{i:06x}}}" for i in range(5000)) + "</style>"
ANALYTICS = "<script async src='https://analytics.example.com/a.js'></script><script>window.dataLayer=[];" \
            "function gtag(){dataLayer.push(arguments)};gtag('js',new Date());</script>" * 5
JSON_BLOB = "<script type='application/ld+json'>" + json.dumps({"items": [{"i": i, "n": "x" * 50} for i in range(500)]}) + "</script>"
META = "".join(f"<meta name='m{i}' content='value {i}'>" for i in range(200)) + "<link rel=icon href=/f.ico>"
WS = "\n" * 5000 + " \t " * 5000
NOISE = {
    "css": (BIG_CSS, ""), "analytics": (ANALYTICS, ANALYTICS), "json": ("", JSON_BLOB), "meta": (META, ""),
    "whitespace": (WS, WS), "all": (BIG_CSS + META + ANALYTICS, JSON_BLOB + WS + ANALYTICS),
    "hidden_i18n": ("", "<div hidden><template><p>" + "Diese Seite auf Deutsch · Cette page en français · " * 40 + "</p></template></div>"),
}
BLOCKS = sorted(p.name for p in PAGES.glob("*.html") if p.name.split("_")[0] in ("block", "soft404", "shell") and p.stat().st_size)


def _wrap(html, noise):
    """Put noise into head (or at the top) and before </body> (or at the end)."""
    top, bottom = NOISE[noise]
    low = html.lower()
    i = low.find("</head>")
    html = html[:i] + top + html[i:] if i >= 0 else top + html
    low = html.lower()
    j = low.rfind("</body>")
    return html[:j] + bottom + html[j:] if j >= 0 else html + bottom


class FalseNegativeNoise(unittest.TestCase):
    """Block fixtures keep their verdict under invisible noise."""


def _fn(name, noise):
    def t(self):
        html = (PAGES / name).read_text(encoding="utf-8")
        want = check_page(html).verdict
        got = timed(self.id(), check_page, _wrap(html, noise))
        self.assertEqual(got.verdict, want, got.reason)
    return t


add_cases(FalseNegativeNoise, "wrap", [(f"{n[:-5]}_{z}", (n, z)) for n in BLOCKS for z in NOISE], lambda c: _fn(*c))

# Visible boilerplate a real block page can carry (language picker + footer, ~700 chars).
BOILER = ("<footer><p>Language: English · Deutsch · Français · Español · Italiano · Português · Polski · Română · "
          "Nederlands · Svenska · 日本語 · 中文 · العربية</p><p>Help centre · Contact us · Terms of use · Privacy "
          "notice · Cookie settings · Accessibility · Sitemap · Careers · Investor relations · Press office · "
          "Sell with us · Affiliate programme · Gift cards · Store locator · Returns · Delivery information</p>"
          "<p>© 2026 Example Group. All rights reserved. Registered office: 1 Example Street, Example City.</p></footer>")


def _fn_boiler(name):
    def t(self):
        html = (PAGES / name).read_text(encoding="utf-8")
        want = check_page(html).verdict
        j = html.lower().rfind("</body>")
        got = check_page(html[:j] + BOILER + html[j:] if j >= 0 else html + BOILER)
        self.assertEqual(got.verdict, want, f"{got.reason}, {got.text_length} chars")
    t.__doc__ = f"{name} plus a ~700-char site footer loses its block verdict."
    return t


add_cases(FalseNegativeNoise, "footer", [(n[:-5], n) for n in BLOCKS if not n.startswith(("shell", "soft404"))], _fn_boiler)


class ReDoS(unittest.TestCase):
    """Every rule regex against adversarial strings (long repeats of partial matches), 2 s budget each.

    The budget catches runaway backtracking, not slow machines: the slowest rule is linear, about 0.3 s for
    200,000 characters on a desktop and about 0.5 s on a shared CI runner."""


def _adversarial(rule):
    p = rule["pattern"]
    s = SAMPLE[rule["id"]]
    seeds = [s[: len(s) // 2], s[:-1], p[:20], "a" * 10, " ", "class=\"", "(", "\\"]
    out = []
    for x in seeds:
        out.append(x * (200_000 // max(1, len(x))))
        out.append((x + " ") * (100_000 // max(1, len(x))))
    out.append("class=\"" + "x" * 300_000)
    out.append("class='" * 50_000)
    out.append("Reference #" + "1" * 200_000)
    out.append("Reference #1." * 30_000)
    return out


def _redos(rule):
    def t(self):
        rx = rule["_rx"]
        for i, s in enumerate(_adversarial(rule)):
            t0 = time.perf_counter()
            rx.search(s)
            dt = time.perf_counter() - t0
            self.assertLess(dt, 2.0, f"string #{i} took {dt:.2f}s")
    return t


add_cases(ReDoS, "rx", [(r["id"].replace("-", "_"), r) for r in SAMPLED], _redos)


class ReDoSWholePage(unittest.TestCase):
    """Whole check_page on adversarial 1 MB pages per rule, 2 s budget."""


def _redos_page(rule):
    def t(self):
        s = SAMPLE[rule["id"]][:-1]
        html = "<title>" + s * 10 + "</title><p>" + (s + " ") * (1_000_000 // (len(s) + 1)) + "</p>"
        t0 = time.perf_counter()
        timed(self.id(), check_page, html)
        self.assertLess(time.perf_counter() - t0, 2.0)
    return t


add_cases(ReDoSWholePage, "page", [(r["id"].replace("-", "_"), r) for r in SAMPLED], _redos_page)


class OkFixtures(unittest.TestCase):
    """ok_* fixtures with every max_text rule injected stay ok if the page is long enough to carry them."""


def _ok_fix(name, rule):
    def t(self):
        html = (PAGES / name).read_text(encoding="utf-8")
        base = check_page(html)
        j = html.lower().rfind("</body>")
        s = SAMPLE[rule["id"]] if rule.get("in", "text") != "title" else f"<p>{SAMPLE[rule['id']]}</p>"
        r = check_page(html[:j] + s + html[j:] if j >= 0 else html + s)
        if base.text_length > rule["max_text"]:
            self.assertTrue(r.ok, f"{r.verdict}: {r.reason}")
    return t


add_cases(OkFixtures, "inject", [(f"{p.name[:-5]}_{r['id'].replace('-', '_')}", (p.name, r))
                                 for p in sorted(PAGES.glob("ok_*.html")) for r in SAMPLED if r.get("max_text")],
          lambda c: _ok_fix(*c))


# B3: short legit pages; we only record the verdict (see RAPORT.md), the test checks it is a known verdict.
SHORT_LEGIT = {
    "thanks_subscribing": "<title>Thanks for subscribing</title><h1>Thanks!</h1><p>Check your inbox to confirm.</p>",
    "api_docs_stub": "<title>GET /v1/items - Example API</title><h1>GET /v1/items</h1><pre>curl https://api.example.com/v1/items</pre><p>Returns a list of items.</p>",
    "login_is_target": "<title>Sign in - Example Portal</title><form><input name=user><input type=password name=pw><button>Sign in</button></form><p>Forgot password?</p>",
    "login_page_long_help": "<title>Example Portal</title><form><input type=password></form><p>" + "Help text for members. " * 40 + "</p>",
    "unsubscribe_done": "<title>Unsubscribed</title><p>You will no longer receive these emails.</p>",
    "maintenance": "<title>Back soon</title><p>We are upgrading the shop. Back at 14:00.</p>",
    "empty_search": "<title>Search - Example Shop</title><p>0 results for \"zzzz\". Try another word.</p>",
    "contact_with_recaptcha": "<title>Contact - Example</title><form><textarea></textarea><div class='g-recaptcha' data-sitekey=x></div></form><p>We answer within a day.</p>",
    "signup_hcaptcha": "<title>Create account</title><form><input type=email><div class='h-captcha'></div></form>",
    "cookie_policy": "<title>Cookie policy - Example</title><h1>Cookie policy</h1><p>We use cookies to keep you signed in. You can accept all cookies or reject all in settings.</p>",
    "pdf_viewer": "<title>report.pdf</title><embed src=report.pdf type=application/pdf>",
    "image_only": "<title>photo.jpg (1200x800)</title><img src=photo.jpg>",
    "spa_with_ssr_text": "<title>App</title><div id=root><h1>Dashboard</h1><p>Welcome back. You have 3 new messages and 2 tasks due today.</p></div><script src=app.js></script>",
    "rss_redirect_note": "<title>Feed moved</title><p>Our feed moved to /feed.xml</p>",
    "error_500_real": "<title>Server error</title><p>Something went wrong on our end. Try again later.</p>",
    "age_gate": "<title>Are you over 18?</title><p>You must be 18 or older to enter.</p><button>Yes</button>",
}
B3 = {}


class ShortLegitRecord(unittest.TestCase):
    """Short legit pages: record the verdict, don't judge it."""


def _rec(name, html):
    def t(self):
        r = check_page(html)
        B3[name] = (r.verdict, r.reason)
        self.assertIn(r.verdict, {"ok", "captcha", "login_wall", "soft_block", "empty_shell", "consent_wall",
                                  "challenge", "rate_limited", "soft_404", "http_error"})
    return t


add_cases(ShortLegitRecord, "page", [(n, (n, h)) for n, h in SHORT_LEGIT.items()], lambda c: _rec(*c))
