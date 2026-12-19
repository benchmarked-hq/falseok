const test = require("node:test");
const assert = require("node:assert/strict");
const { checkPage } = require("..");

const base = "https://shop.example/shop/";
const body = "<title>Shop</title>" + "Explore the brass and percussion catalogue. ".repeat(8);
const menu = ["drums", "flutes", "tubas", "bells", "pianos"].map(x => `<a href="/shop/${x}">Shop</a>`).join("");
const numbers = Array.from({length: 10}, (_, i) => `<a href="/shop/${120+i}">Item</a>`).join("");

test("outlying name", () => {
  for (const [leaf, links] of [["qzxvktw", menu], ["46105837", numbers]]) {
    const page = body + links;
    const opts = {url: base + leaf, finalUrl: base};
    const r = checkPage(page, opts);
    assert.deepEqual([r.verdict, r.confidence], ["soft_404", "low"]);
    assert.deepEqual(r.signals.map(x => x.id), ["lost-slug"]);
    assert.ok(checkPage(page, {...opts, disableIds: ["lost-slug"]}).ok);
    assert.ok(checkPage(page, {...opts, allowCategories: ["soft_404"]}).ok);
    assert.ok(checkPage(page + `<a href="${leaf}">Here</a>`, opts).ok);
    assert.ok(checkPage(page + leaf, opts).ok);
    assert.ok(checkPage(body, opts).ok);
    assert.ok(checkPage(page).ok);
  }
});

test("controls", () => {
  const page = body + menu + numbers;
  for (const leaf of ["drumkits", "128", "130", "101998?ref=2", "qzxVktw", "facade1234"]) {
    assert.ok(checkPage(page, {url: base + leaf, finalUrl: base}).ok);
  }
  const other = menu.replaceAll('href="/', 'href="https://else.example/');
  assert.ok(checkPage(body + other, {url: base + "qzxvktw", finalUrl: base}).ok);
});

test("reflected leaf", () => {
  const leaf = "qzxvktw-plmjhs";
  const opts = {url: base + leaf};
  const page = body.replace("Shop", "Results for Qzxvktw Plmjhs") + menu + "<h1>Qzxvktw Plmjhs</h1>";
  assert.equal(checkPage(page, opts).verdict, "soft_404");
  assert.ok(checkPage(page + "<p>More about Qzxvktw</p>", opts).ok);
  assert.ok(checkPage(page + `<a href="${leaf}">More</a>`, opts).ok);
  assert.ok(checkPage(page.replaceAll("Qzxvktw Plmjhs", "Drums and bells"), {url: base + "drums-and-bells"}).ok);
});

test("sort links", () => {
  const leaf = "qzxvktwplmjhs";
  const page = body + menu + `<a href="${leaf}?sort=new">Newest</a><a href="${leaf}#top">Top</a>`;
  assert.equal(checkPage(page, {url: base + leaf}).verdict, "soft_404");
  assert.ok(checkPage(page + `<a href="${leaf}">Here</a>`, {url: base + leaf}).ok);
});

test("numeric replacement", () => {
  const page = body + '<a href="/shop/80">Next</a>';
  const url = base + "8453679";
  assert.equal(checkPage(page, {url, finalUrl: base + "80"}).verdict, "soft_404");
  assert.ok(checkPage(page, {url, finalUrl: base + "81"}).ok);
  assert.ok(checkPage(page, {url, finalUrl: base + "80?item=8453679"}).ok);
});
