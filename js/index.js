"use strict";
// falseok: is this "200 OK" page real content, or a block page in disguise? Zero dependencies.
const { checkPage, loadSignatures, VERDICTS } = require("./lib/page");
const { SiteMemory, checkPagesWithMemory } = require("./lib/memory");
const { checkApi } = require("./lib/api");
const { checkAnswer } = require("./lib/answer");
const { checkApiResponse, checkFetchApi, checkResponse, checkFetch } = require("./lib/adapters");
const { compare, checkRows, loadRows } = require("./lib/data");
const { RunStats } = require("./lib/run");
const { summary, buildReport, writeReport, badgeSvg, badgeMarkdown } = require("./lib/report");

const version = "1.0.0";

/** checkPage over a list of pages: each item is { html, ...options } or a bare html string/Buffer. */
function checkPages(pages, options = {}) {
  return Array.from(pages, (p) => {
    if (typeof p === "string" || p instanceof Uint8Array) return checkPage(p, options);
    const { html, ...own } = p;
    return checkPage(html, { ...options, ...own });
  });
}

module.exports = {
  checkPage, checkPages, checkAnswer, checkApi, SiteMemory, checkPagesWithMemory, loadSignatures, VERDICTS, version,
  compare, checkRows, loadRows, summary, buildReport, writeReport, badgeSvg, badgeMarkdown, checkApiResponse, checkFetchApi, checkResponse, checkFetch, RunStats,
};
