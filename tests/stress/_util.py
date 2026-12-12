"""Shared helpers for the stress suite: paths, timing log, seeded text generators."""
import atexit
import json
import os
import random
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
PAGES = HERE.parent / "pages"
DATA = HERE.parent / "data"
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from falseok import check_page, load_signatures  # noqa: E402

SIGS = load_signatures()
SIG = {s["id"]: s for s in SIGS}
VERDICTS = {"ok", "not_html", "http_error", "challenge", "captcha", "rate_limited", "login_wall",
            "consent_wall", "soft_block", "soft_404", "empty_shell"}

# Timing log: every timed case lands here; written as JSON at exit when FALSEOK_TIMINGS is set.
TIMINGS = []


def timed(name, fn, *a, **kw):
    """Run fn, record how long it took under name, return its result."""
    t0 = time.perf_counter()
    try:
        return fn(*a, **kw)
    finally:
        TIMINGS.append((name, time.perf_counter() - t0))


@atexit.register
def _dump_timings():
    """Write the timing log to the file named by FALSEOK_TIMINGS (if any)."""
    path = os.environ.get("FALSEOK_TIMINGS")
    if path and TIMINGS:
        with open(path, "w") as f:
            json.dump(sorted(TIMINGS, key=lambda x: -x[1]), f, indent=1)


def add_cases(cls, prefix, cases, maker):
    """Attach one test method per (name, case) to cls, so each case counts and fails on its own."""
    for name, case in cases:
        fn = maker(case)
        fn.__name__ = f"test_{prefix}_{name}"
        setattr(cls, fn.__name__, fn)


WORDS = {
    "en": "the quality price delivery customer review product warranty stock colour size material weight shipping "
          "return model battery screen design comfort durable light easy clean water travel kitchen garden office".split(),
    "de": "der die das und mit für Lieferung Qualität Preis Kunde Bewertung Produkt Garantie Farbe Größe Material "
          "Gewicht Versand Rückgabe Modell Akku Bildschirm leicht einfach sauber Wasser Reise Küche Garten Büro".split(),
    "fr": "le la les et avec pour livraison qualité prix client avis produit garantie couleur taille matière poids "
          "expédition retour modèle batterie écran léger facile propre eau voyage cuisine jardin bureau".split(),
    "es": "el la los y con para entrega calidad precio cliente reseña producto garantía color talla material peso "
          "envío devolución modelo batería pantalla ligero fácil limpio agua viaje cocina jardín oficina".split(),
    "ro": "și cu pentru livrare calitate preț client recenzie produs garanție culoare mărime material greutate "
          "transport retur model baterie ecran ușor simplu curat apă călătorie bucătărie grădină birou".split(),
    "ja": "品質 価格 配送 お客様 レビュー 製品 保証 在庫 色 サイズ 素材 重さ 送料 返品 モデル 電池 画面 軽い 簡単".split(),
    "ar": "جودة سعر توصيل عميل مراجعة منتج ضمان لون حجم مادة وزن شحن إرجاع نموذج بطارية شاشة خفيف سهل".split(),
}


def sentences(rng, lang, n):
    """n pseudo sentences of 8-16 words in a language, from a seeded rng."""
    w = WORDS[lang]
    out = []
    for _ in range(n):
        s = " ".join(rng.choice(w) for _ in range(rng.randint(8, 16)))
        out.append(s[0].upper() + s[1:] + ".")
    return out


def long_page(kind, lang="en", seed=0, title=None, inject=None, where="footer"):
    """A long, realistic page (product, article, job, docs, forum, search) with optional injected markup."""
    rng = random.Random(f"{kind}-{lang}-{seed}")
    S = lambda n: " ".join(sentences(rng, lang, n))  # noqa: E731
    title = title or {
        "product": "Example Kettle 1.7 L - Example Shop", "article": "How we tested ten kettles | Example News",
        "job": "Senior data engineer - Example Corp careers", "docs": "Configuration reference - Example Docs",
        "forum": "Kettle stopped heating after a year - Example Forum", "search": "kettle - Example Search",
    }[kind]
    parts = []
    if kind == "product":
        parts += [f"<h1>{title}</h1>", f"<p class=price>49.99</p><p>{S(12)}</p>",
                  "<table>" + "".join(f"<tr><td>spec {i}</td><td>{S(1)}</td></tr>" for i in range(12)) + "</table>",
                  "".join(f"<div class=review><b>user{i}</b><p>{S(3)}</p></div>" for i in range(10))]
    elif kind == "article":
        parts += [f"<article><h1>{title}</h1>"] + [f"<h2>Part {i}</h2><p>{S(6)}</p>" for i in range(8)] + ["</article>"]
    elif kind == "job":
        parts += [f"<h1>{title}</h1><ul>" + "".join(f"<li>{S(1)}</li>" for _ in range(15)) + f"</ul><p>{S(20)}</p>"]
    elif kind == "docs":
        parts += [f"<h1>{title}</h1>"] + [f"<h3><code>option_{i}</code></h3><p>{S(3)}</p><pre>option_{i} = {i}</pre>"
                                          for i in range(15)]
    elif kind == "forum":
        parts += [f"<h1>{title}</h1>"] + [f"<div class=post><span>member{i}</span><p>{S(4)}</p></div>" for i in range(12)]
    elif kind == "search":
        parts += [f"<ol>"] + [f"<li><a href='/r{i}'>Result {i}</a><p>{S(2)}</p></li>" for i in range(20)] + ["</ol>"]
    parts.append(f"<section class=more><p>{S(120 if lang == 'ja' else 50)}</p></section>")  # every page > 5000 chars
    nav = "<nav><a href=/>Home</a> <a href=/c>Categories</a> <a href=/help>Help</a> <a href=/account>Account</a></nav>"
    footer = "<footer><p>About us · Careers · Press · Terms · Privacy · Contact</p><p>© 2026 Example Ltd.</p></footer>"
    cookie = "<div class=cookie-banner><p>This site stores small files to remember your settings.</p></div>"
    script = "<script>window.dataLayer=window.dataLayer||[];dataLayer.push({page:'x'});</script>"
    if inject is not None:
        if where == "footer":
            footer = footer.replace("</footer>", f"<p>{inject}</p></footer>")
        elif where == "nav":
            nav = nav.replace("</nav>", f" {inject}</nav>")
        elif where == "cookie":
            cookie = cookie.replace("</div>", f"<p>{inject}</p></div>")
        elif where == "script":
            script = f"<script>var msg = {json.dumps(inject)};</script>" + script
        elif where == "raw":
            script = inject + script
    return (f"<!DOCTYPE html><html lang={lang}><head><meta charset=utf-8><title>{title}</title>"
            f"<link rel=stylesheet href=/s.css>{script}</head><body>{nav}<main>{''.join(parts)}</main>"
            f"{cookie}{footer}</body></html>")


PAGE_KINDS = ["product", "article", "job", "docs", "forum", "search"]

# One string per rule that matches its pattern in its own place (title / visible text / raw html).
SAMPLE = {
    "akamai-error-id": "Error 1007 ID: 18.4d173317.1796416051.8cbabeda",
    "anubis-challenge": "<script id=\"anubis_challenge\" type=\"application/json\">{}</script>",
    "crowdsec-challenge": "Your browser is being verified. Powered by CrowdSec",
    "cookie-wall-question": "¿Sabes para qué utilizamos las cookies?",
    "age-gate": "Access by anyone under the age of 18 is strictly prohibited.",
    "default-server-page": "If you see this page, the nginx web server is successfully installed and working.",
    "parked-domain": "Actuellement, ce nom de domaine ne redirige pas vers un site internet.",
    "cf-just-a-moment": "Just a moment...",
    "cf-attention": "Attention Required! | Cloudflare",
    "cf-challenge-platform": "<script src='/cdn-cgi/challenge-platform/h/b/orchestrate/chl_page/v1'></script>",
    "cf-chl-opt": "<script>window._cf_chl_opt={cvId:'3'}</script>",
    "cf-ray-blocked": "Sorry, you have been blocked",
    "datadome": "<script src='https://ct.captcha-delivery.com/c.js'></script>",
    "perimeterx": "<div id=\"px-captcha\"></div>",
    "px-press-hold": "Press & Hold",
    "imperva": "<script src='/_Incapsula_Resource?SWJIYLWA=719d34d31c8e3a6e6fffd425f7e032f3'></script>",
    "imperva-incident": "<p>Request unsuccessful. Incapsula incident ID: 428000490256449142-1104793071778532470</p>",
    "imperva-challenge-resource": "<script src='/_Incapsula_Resource?SWUDNSAI=31&xinfo=1-2-3'></script>",
    "akamai-denied": "<p>Reference #18.4b2d3e17.1764850000.1a2b3c4d</p>",
    "f5-support-id": "<p>Your support ID is: 13359978559312119488</p>",
    "f5-url-rejected": "The requested URL was rejected. Please consult with your administrator.",
    "cf-error-5xx": "Error code 522 Visit cloudflare.com for more information.",
    "cf-error-1xxx": "Error 1014 Ray ID: a64eb9a0ca89e44b",
    "fortinet-web-blocked": "Web Page Blocked",
    "adblock-wall-de": "<p>Bitte deaktivieren Sie alle Komponenten, z.B. Browser-AddOns wie Adblocker.</p>",
    "server-error-code": "<p>There was an error. Error 500</p>",
    "aws-waf": "<script src='https://example.token.awswaf.com/challenge.js'></script>",
    "kasada": "<script src='/149e9513-01fa-4fb0-aad4-566afd725d1b/2d206a39-8ed7-437e-a3be-862e0f06eea3/ips.js?x=1'></script>",
    "enable-js-adblock": "Please enable JS and disable any ad blocker",
    "security-check-title": "Security Check",
    "checking-browser-text": "Verifying Your Browser Please wait while we check your connection",
    "captcha-title": "Captcha Magalu",
    "hosting-default-page": "If you're seeing this, you've successfully installed Tomcat. Congratulations!",
    "unavailable-title": "Site is Under Construction",
    "akamai-bm-verify": "<meta http-equiv=refresh content=\"5; URL='/s?bm-verify=AAQ'\">",
    "cf-enable-js-cookies": "Enable JavaScript and cookies to continue",
    "pardon-interruption": "Pardon Our Interruption",
    "redirect-body": "301 Moved",
    "robot-check-title": "Robot Check",
    "type-characters": "Type the characters you see in this image",
    "are-you-human": "Please verify you are a human",
    "recaptcha-widget": "<div class=\"g-recaptcha\" data-sitekey=\"x\"></div>",
    "hcaptcha-widget": "<div class=\"h-captcha\" data-sitekey=\"x\"></div>",
    "turnstile-widget": "<div class=\"cf-turnstile\" data-sitekey=\"x\"></div>",
    "search-engine-sorry": "Our systems have detected unusual traffic from your computer network",
    "too-many-requests": "Too many requests",
    "continue-shopping": "Click the button below to continue shopping",
    "access-denied": "Access denied",
    "banned-access": "The owner of this website has banned your access.",
    "automated-access": "We detected automated requests from your network",
    "browser-unsupported": "Your browser is not supported",
    "something-went-wrong": "Sorry! Something went wrong",
    "under-maintenance": "Due to an emergency situation, the portal is currently under maintenance.",
    "php-fatal-error": "Fatal error: Uncaught exception 'Zend_Controller_Dispatcher_Exception'",
    "bunkerweb-challenge": "BUNKERWEB · SECURITY CHECK PROOF-OF-WORK",
    "link11-captcha": "For security reasons please complete the captcha. secured & protected by Link11",
    "trouble-accessing": "If you're having trouble accessing this page",
    "sign-in-to-continue": "Please sign in to continue",
    "login-title": "Sign in",
    "before-you-continue": "Before you continue",
    "consent-host": "<form action=\"https://consent.google.com/save\" method=post></form>",
    "cookie-choice": "Accept all cookies",
    "not-found-title": "Page not found",
    "not-found-text": "The page you are looking for could not be found",
    "not-found-text-fa": "متاسفانه صفحه ای که بدنبال آن بودید پیدا نشد",
    "human-check-text": "Select all squares containing a bicycle",
    "geo-block": "This content is not available in your region",
    "not-found-short": "Page not found",
    "request-blocked-long": "Your request has been blocked",
    "enable-js": "<noscript>Please enable JavaScript to view this page</noscript>",
    "not-found-title-long": "Page not found",
    "verification-title": "验证中心",
    "privacy-gate-title": "Privacy Gate",
    "browser-not-identified": "No podemos identificar tu navegador",
    "pay-or-consent": "Besuchen Sie uns wie gewohnt mit Werbung und Tracking",
}
# Heading rules read <h1>/<h2>: a heading that fires each.
HEADING_SAMPLE = {"not-found-heading": "Seite nicht gefunden", "error-404-heading": "404"}
HEADING_RULES = [s for s in SIGS if s.get("in") == "heading"]

# Rules we have a sample for (rules added later without a sample are listed by test_every_rule_has_sample).
SAMPLED = [s for s in SIGS if s["id"] in SAMPLE]
# Header rules look at a response header, not at the page: a value that fires each, and one that must not.
HEADER_SAMPLE = {
    "cf-mitigated-header": ("challenge", "none"),
    "datadome-blocked-header": ("259", ""),
    "datadome-server-header": ("DataDome", "DataDome-proxy nginx"),
    "aws-waf-captcha-header": ("captcha", "allow"),
    "aws-waf-challenge-header": ("challenge", "allow"),
    "px-blocked-header": ("1", "10"),
}
HEADER_RULES = [s for s in SIGS if s.get("in") == "header"]
