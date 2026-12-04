# Verdicts

Every page gets exactly one verdict. The examples below are real cases our scrapers or our tests received; site
names and identifiers are removed.

| verdict | means | typical cause | what to do |
|---|---|---|---|
| `ok` | no block signal found | real content | save it |
| `not_html` | binary or compressed data | an image saved as `.html`, a gzip body the scraper did not unpack | decompress, or check the URL |
| `challenge` | an anti-bot check page | Cloudflare "Just a moment...", DataDome, PerimeterX, Akamai, AWS WAF, Imperva | slow down, check your client; the page has no data |
| `captcha` | a captcha in place of content | "Robot Check", "Enter the characters you see below", an image grid | slow down; the page has no data |
| `rate_limited` | too many requests | HTTP 429, "Too Many Requests", "rate limit exceeded" | wait, then retry with less traffic |
| `login_wall` | content needs an account | "Sign in to continue", a password form on a short page | the data is not public from this URL |
| `consent_wall` | a consent page in place of content | "Before you continue", a consent form | the content sits behind the consent step |
| `soft_block` | a refusal or error page dressed as fine | "Access Denied ... Reference #", "Click the button below to continue shopping", "Not available in your region", "Sorry! Something went wrong!" | treat as a failed request |
| `soft_404` | the page says it does not exist | a "Page not found" title with status 200 | drop the URL, or check the ID |
| `empty_shell` | nothing usable came back | empty body, a saved "301 Moved", a JavaScript app with no rendered text | render with a browser, or use the site's data endpoint |
| `http_error` | you passed a 4xx/5xx status and nothing else fired | a plain error | retry or drop |

## Real examples

What falseok says about pages our scrapers and our live test received (identifiers removed):

```
challenge [DataDome]: datadome (html: "captcha-delivery.com")                 # 778 bytes, 43 chars of text
challenge [Cloudflare]: cf-just-a-moment (title: "Just a moment...")
challenge [Akamai]: akamai-bm-verify (html: "bm-verify=")                     # a refresh to a bot check, no results
challenge: security-check-title (title: "Security Check")
challenge [PerimeterX]: px-blocked-header (header: "x-px-blocked: 1")        # named from the response headers
captcha: human-check-text (text: "bots use Example too")                   # image grid, served with status 202
soft_block: continue-shopping (text: "Click the button below to continue shopping")
soft_block: access-denied (text: "Access Denied ... Reference #18....")
soft_block: geo-block (text: "Not available in your region")
soft_block: trouble-accessing (text: "probleme la accesarea")                 # the same page in Romanian
soft_404: not-found-title (title: "nicht gefunden")         
empty_shell: redirect-body (title: "301 Moved")
empty_shell: too-little-text (0 chars of text, 18 scripts: an app that never rendered)
empty_shell: main-empty (only 47 chars of text inside <main> (697 on the page, 56 scripts): the content never rendered)
```

## Signals from the address

Only when you pass `url` and `final_url` (`--url`, `--final-url`); without them none of these runs. The redirect
signals need both addresses and a different final address.

| signal | verdict | fires when |
|---|---|---|
| `redirect-login` | `login_wall` | the request landed on a sign-in path or host it did not ask for |
| `redirect-consent` | `consent_wall` | the request landed on a consent or cookie page or host |
| `redirect-error` | `soft_404` | the request landed on an error page (`/404`, `/error.html`, `aspxerrorpath=` ...) |
| `redirect-home` | `soft_404` | a deep address ended on a home page (`/`, `/index.*`, a language root like `/en/`) |
| `redirect-block` | `captcha` or `challenge` | the request landed on Google's `/sorry/` page, or on a Cloudflare challenge address |
| `search-lost` | `empty_shell` | a search ended on a results path without the words it searched for |

## `vendor`

When the HTML names the anti-bot vendor (a script address, a cookie name, a page title), `vendor` says which one:
Cloudflare, DataDome, PerimeterX, Akamai, AWS WAF, Imperva, Kasada. It is `None` when the page does not say, even
if the page is clearly a block.

## The strongest category wins

A Cloudflare page can carry a captcha widget and also be short enough to look empty. falseok reports the most
specific explanation, in this order: `challenge`, `captcha`, `rate_limited`, `login_wall`, `consent_wall`,
`soft_block`, `soft_404`, `empty_shell`. All signals are still listed in `signals` (and in `--json`).
