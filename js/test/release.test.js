"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const f = require("..");
const url = "https://shop.example/search";
const good = "x".repeat(300);
for (const [i, [method, body, options, verdict]] of require("./fixtures/release.json").entries()) {
  test("release case " + i, () => {
    const r = (method === "api" ? f.checkApi : f.checkPage)(body, options);
    assert.equal(r.verdict, verdict);
    if (verdict === "captcha") assert.deepEqual([r.vendor, r.confidence], ["Radware", "high"]);
    assert.equal(r.ok, verdict === "ok");
  });
}
for (const marker of ["awswaf","aws-waf-token","_cf_chl","cf_chl_opt","bm-verify=","KPSDK","cf-turnstile"]) {
  test("marker " + marker, () => {
    for (const note of [marker,"x"+marker+"y"]) {
      const data = JSON.stringify({note});
      for (const body of [data,good+"<script>"+data+"</script>"]) assert.equal(f.checkPage(body).verdict,"ok");
    }
  });
}
test("numeric entity", () => assert.equal(f.checkPage("&#"+"1".repeat(4301)+";").verdict,"empty_shell"));
test("iterator", () => {
  const body = "<header>"+good+"</header><main></main>Loading..."+"<script></script>".repeat(10);
  assert.equal(f.checkPage(body, {disableIds:["main-empty","not-rendered"].values()}).verdict,"ok");
});
test("backreference", () => assert.equal(f.checkPage("abc-ABC"+".".repeat(150), {expect:{pattern:"(?i)(abc)-\\1"}}).verdict,"ok"));
for (const first of [{}, [1]]) test("history " + JSON.stringify(first), () => {
  const m = new f.SiteMemory();
  m.checkApi(first, {url});
  let r;
  for (let q=0; q<4; q++) r=m.checkApi([], {url,request:{q}});
  assert.equal(r.verdict, first.length ? "empty_shell" : "ok");
});
test("view", () => {
  const b = Buffer.from(good);
  assert.equal(f.checkResponse({status:200}, new DataView(b.buffer,b.byteOffset,b.byteLength)).verdict,"ok");
});
test("API adapter", () => assert.equal(f.checkApiResponse({data:{error:"quota"}}).verdict,"rate_limited"));
test("query", () => {
  const r = f.checkPage(good, {url:url+"?ref=SAMPLE", finalUrl:"/login"});
  assert.doesNotMatch(f.buildReport([r]), /SAMPLE/);
  assert.match(f.buildReport([r]), /ref=/);
  assert.match(f.buildReport([r], {showQuery:true}), /SAMPLE/);
});
test("finalized request", () => {
  const s = new f.RunStats(50,1);
  s.add(f.checkPage("",{status:403}), url, {kind:"detail",requestId:"x"});
  assert.deepEqual(s.tripped(.3),[]);
  s.finalize("x",f.checkPage(good));
  assert.deepEqual([s.pages,s.notOk,s.recovered],[1,0,1]);
  assert.deepEqual(s.summary().kinds,{detail:1});
  assert.match(f.buildReport(s),/detail/);
});
test("CLI", t => {
  const d=fs.mkdtempSync(path.join(require("os").tmpdir(),"falseok-"));
  t.after(()=>fs.rmSync(d,{recursive:true}));
  const bad=path.join(d,"bad"), ok=path.join(d,"ok"), mem=path.join(d,"mem");
  fs.writeFileSync(bad,"");
  fs.writeFileSync(ok,good);
  fs.writeFileSync(mem,'{"name":"mine"}');
  const cli=(...args)=>require("../bin/falseok.js").main(args,()=>{},()=>{});
  const opts=["--url",url,"--fail-rate","0.3"];
  assert.equal(cli("page",...Array(50).fill(bad),...Array(50).fill(ok),...opts),1);
  assert.equal(cli("page",...Array(20).fill(bad),bad+"x",...opts),2);
  assert.equal(cli("page",ok,"--url",url,"--memory",mem),2);
  assert.equal(fs.readFileSync(mem,"utf8"),'{"name":"mine"}');
  assert.equal(cli("page",ok,"--jobs","1"),2);
  assert.equal(cli("api",bad,ok,"--expect-more"),1);
});
test("status without error words", () => {
  for (const status of [401,403,404,429,500]) for (const b of ["[]","",Buffer.alloc(32)]) {
    const pick = r => [r.verdict,r.confidence,r.action];
    assert.deepEqual(pick(f.checkApi(b,{status})),pick(f.checkPage(b,{status})));
  }
});
test("retry seconds in JSON", () => assert.equal(f.checkApi({retry_after:15},{status:429}).retry_after,15));
test("atomic save", t => {
  const d=fs.mkdtempSync(path.join(require("os").tmpdir(),"falseok-"));
  t.after(()=>fs.rmSync(d,{recursive:true}));
  const file=path.join(d,"memory");
  new f.SiteMemory().save(file);
  const rename = fs.renameSync;
  try {
    fs.renameSync=()=>{throw new Error("interrupted");};
    assert.throws(()=>new f.SiteMemory(1).save(file),/interrupted/);
  } finally { fs.renameSync=rename; }
  assert.equal(f.SiteMemory.load(file).perHost,200);
  assert.deepEqual(fs.readdirSync(d),["memory"]);
});
test("brake rate spelling", () => {
  const cli = require("../bin/falseok.js").main;
  assert.equal(cli(["page",__filename,"--status","403","--brake-rate","0.3","--fail-rate-min","1"],()=>{},()=>{}),3);
});
test("redact URL values in API error text", () => {
  const r = f.checkApi({error:"denied at /foo?auth=foo'SAMPLE&b=SAMPLE2"});
  assert.doesNotMatch(f.buildReport([r]), /SAMPLE/);
});
test("request retains non-JSON input support", () => {
  assert.equal(new f.SiteMemory().checkApi([], {url, request:{q:1n}}).ok, true);
});
test("an unknown response is not evidence of earlier items", () => {
  const memory = new f.SiteMemory();
  memory.checkApi({}, {url});
  for (let i=0; i<5; i++) {
    assert.equal(memory.checkApi([], {url, request:String(i)}).verdict, "ok");
  }
});
test("object requests ignore key order at every depth", () => {
  const memory = new f.SiteMemory();
  memory.checkApi([1], {url});
  for (const request of [{a:{x:1,y:2}}, {a:{y:2,x:1}}, {a:2}, {a:3}]) {
    assert.equal(memory.checkApi([], {url, request}).verdict, "ok");
  }
  assert.equal(memory.checkApi([], {url, request:{a:4}}).verdict, "empty_shell");
});
for (const [body, status, verdict, confidence, action] of require("./fixtures/data-wording.json")) {
  test(`data wording ${status} ${body}`, () => {
    const r = f.checkPage(body, {status});
    assert.deepEqual([r.verdict, r.confidence, r.action, r.content_kind], [verdict, confidence, action, "data"]);
  });
}

test("memory permissions", {skip: process.platform === "win32"}, t => {
  const d = fs.mkdtempSync(path.join(require("os").tmpdir(), "falseok-"));
  t.after(() => fs.rmSync(d, {recursive:true}));
  const file = path.join(d, "memory"), reference = path.join(d, "reference");
  fs.writeFileSync(reference, "");
  const m = new f.SiteMemory();
  m.save(file);
  const created = fs.statSync(file).mode & 0o777;
  fs.chmodSync(file, 0o640);
  m.save(file);
  assert.deepEqual([created, fs.statSync(file).mode & 0o777], [fs.statSync(reference).mode & 0o777, 0o640]);
});

test("unknown request ID", () => {
  const s = new f.RunStats(50, 1);
  s.add(f.checkPage("", {status:403}), url, {requestId:"other"});
  assert.throws(() => s.finalize("q7"), {message:"unknown request ID: q7"});
  assert.deepEqual([s.summary().pending, s.pages, s.tripped(0.1)], [1, 0, []]);
});
