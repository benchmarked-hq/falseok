"use strict";
// 0.8 candidate (tests/test_v8_widgets.py): captcha widgets read in the markup, a widget guarding a fill-in form,
// new edge/WAF rules, a binary body that keeps its headers and status.
const test = require("node:test");
const assert = require("node:assert");
const { checkPage } = require("..");

const ok = (r) => r.verdict === "ok";

test("a widget gate stays captcha", () => {
  const gate = "<title>Verification</title><form action='/verify'><input type=hidden name=t value=1>"
    + "<div class='cf-turnstile' data-sitekey='x'></div><button>Continue</button></form>";
  assert.strictEqual(checkPage(gate).verdict, "captcha");
  assert.strictEqual(checkPage("<p>Checking</p><script src='https://js.hcaptcha.com/1/api.js'></script>").verdict, "captcha");
});

test("a widget name in style, script or words is not a widget", () => {
  assert.ok(ok(checkPage("<title>Shop</title><style>.cf-turnstile{margin:0}</style><p>" + "Our shop opens at nine. ".repeat(20) + "</p>")));
  assert.ok(ok(checkPage("<title>Contact</title><script>var c={\"vendors\":\"hcaptcha.com/1/api\"}</script><p>"
    + "Write to us any time. ".repeat(20) + "</p>")));
  assert.ok(ok(checkPage("<p>" + "How to add cf-turnstile to a form. ".repeat(10) + "</p>")));
});

test("a widget in a fill-in form guards the form; a captcha answer box does not count", () => {
  assert.ok(ok(checkPage("<title>Newsletter</title><form><input type=email name=mail><div class='g-recaptcha' data-sitekey='x'>"
    + "</div><button>Join</button></form><p>" + "News from our village each month. ".repeat(6) + "</p>")));
  assert.strictEqual(checkPage("<title>Access limited</title><form><img src='/c.png'><input type=text name=captcha_answer>"
    + "<textarea name='h-captcha-response' style='display:none'></textarea><div class='h-captcha' data-sitekey='x'></div></form>").verdict,
  "captcha");
});

test("a short login page with a captcha box is a login wall", () => {
  const r = checkPage("<title>Log in</title><form><input type=text name=u><input type=password name=p>"
    + "<div class='h-captcha' data-sitekey='x'></div></form>");
  assert.strictEqual(r.verdict, "login_wall");
});

test("many widget matches stay fast", () => {
  const t0 = Date.now();
  checkPage("<form><input type=hidden>" + "<div class='g-recaptcha'></div>x".repeat(40000));
  assert.ok(Date.now() - t0 < 2000);
});

test("new edge and WAF rules", () => {
  assert.strictEqual(checkPage("<p>Error code 522</p><p>Visit cloudflare.com for more information.</p>").verdict, "soft_block");
  const f5 = checkPage("<p>The requested URL was rejected. Please consult with your administrator.</p>"
    + "<p>Your support ID is: 3cc94dd0-0fea-4100-a382-0426bbdaf63c</p>");
  assert.strictEqual(f5.verdict, "challenge");
  assert.strictEqual(checkPage("<title>WAF Block Page</title><p>Your request has been interrupted.</p>").verdict, "soft_block");
});

test("a binary body keeps its header and status", () => {
  const blob = Buffer.from(Array.from({ length: 5120 }, (_, i) => i % 256));
  assert.strictEqual(checkPage(blob, { status: 403, headers: { "cf-mitigated": "challenge" } }).verdict, "challenge");
  assert.strictEqual(checkPage(blob, { status: 403 }).verdict, "http_error");
  assert.strictEqual(checkPage(blob, { status: 200 }).verdict, "not_html");
});
