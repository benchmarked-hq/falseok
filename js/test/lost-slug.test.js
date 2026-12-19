const test = require("node:test");
const assert = require("node:assert/strict");
const { checkPage } = require("..");

const url = "https://store.example/catalog/vintage-saxophone";
const body = "<title>Store</title><body>" + "Explore our collection of new guitars and drums. ".repeat(100) + "</body>";

test("displaced slug", () => {
  for (const [finalUrl, head] of [["/catalog/", ""], ["/catalog/new-guitars", ""], [null, '<link rel="canonical" href="/">']]) {
    const r = checkPage(head + body, { url, finalUrl, status: 200 });
    assert.deepEqual([r.verdict, r.action, r.confidence], ["soft_404", "drop", "low"]);
    assert.deepEqual(r.signals.map(s => s.id), ["lost-slug"]);
  }
});

test("preserve answers and stronger verdicts", () => {
  for (const changes of [{ url: url + "?view=full" }, { url: "https://store.example/catalog/97234" },
    { url: "https://store.example/catalog/old-horn" }, { finalUrl: "/catalog/saxophones" },
    { finalUrl: "/new/arrivals" }, { finalUrl: "https://other.example/catalog/" },
    { finalUrl: url + "/" }, { finalUrl: null }, { status: 404 },
    { disableIds: ["lost-slug"] }, { allowCategories: ["soft_404"] },
    { html: body.replace("</body>", "Antique saxophones</body>") }]) {
    const r = checkPage(changes.html || body, { url, finalUrl: "/catalog/", status: 200, ...changes });
    assert.equal(r.verdict, changes.status === 404 ? "http_error" : "ok");
  }
});

test("long page", () => {
  const page = "<title>Store</title><body>" + "<div>Explore new guitars and drums.</div>".repeat(5000) + "</body>";
  const opts = { url, finalUrl: "/catalog/" };
  assert.equal(checkPage(page, opts).text_length, checkPage(page).text_length);
  assert.equal(checkPage(page + "<div>Vintage</div>", opts).ok, true);
});

test("links support the requested name", () => {
  const page = body + '<a href="/vintage-guitars">Old</a><a href="/saxophones">Reeds</a>';
  assert.ok(checkPage(page, { url, finalUrl: "/catalog/" }).ok);
});

test("silent fallback with a metadata echo", () => {
  let codes = "";
  for (const a of "abcdefghijklmnop") for (const b of "abcdefghijklmnop") codes += `<a href="/${a}${b}">Item</a>`;
  const url = "https://store.example/squxyz-wvutrq";
  const page = '<link rel="canonical" href="' + url + '">' + body + codes;
  const r = checkPage(page, { url });
  assert.deepEqual([r.verdict, r.confidence, r.signals[0]?.id], ["soft_404", "low", "lost-slug"]);
  assert.ok(checkPage(page, { url, disableIds: ["lost-slug"] }).ok);
  assert.ok(checkPage(page, { url, allowCategories: ["soft_404"] }).ok);
  assert.ok(checkPage(page, { url: url + "?id=22" }).ok);
  assert.ok(checkPage(body, { url }).ok);
  assert.ok(checkPage(page + "<p>Squxyz</p>", { url }).ok);
  assert.ok(checkPage("<p>" + "перевод ".repeat(600) + "</p>" + codes, { url }).ok);
});

test("named landing", () => {
  const page = body.replace("Store", "Página inicial | Store");
  for (const [path, finalUrl] of [["/pt-br/pagina-inicial", "/pt-br/"], ["/catalog/coffee-makers", "https://coffeemakers.example/"]]) {
    const r = checkPage(page, { url: "https://store.example" + path, finalUrl });
    assert.deepEqual([r.verdict, r.confidence], ["ok", "medium"]);
  }
  for (const path of ["/pt-br/pagina", "/pt-br/pagina-inicial?id=4", "/pt-br/other"]) {
    assert.equal(checkPage(page, { url: "https://store.example" + path, finalUrl: "/pt-br/" }).verdict, "soft_404");
  }
  assert.equal(checkPage(page, { url: "https://store.example/pt-br/pagina-inicial", finalUrl: "/pt-br/", status: 404 }).ok, false);
});

test("opaque IDs", () => {
  for (const leaf of ["squXyzab-wvutRqyz", "decafabe-feedface"]) {
    assert.ok(checkPage(body, { url: "https://store.example/catalog/" + leaf, finalUrl: "/catalog/" }).ok);
  }
});
