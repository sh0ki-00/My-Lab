// Issue #84 の完了の条件 2 の CSP の半分と仕様書 9 章の「送らない」: 配る HTML の CSP を宛先の一覧と比べる。
// 違反を入れた偽の CSP と偽の dist で落ち、本物の一覧から作った CSP で通ることを確かめる。通信の記録の半分は画面の試験にある。
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";
import { loadDestinations } from "../../config/destinations.ts";
import { evaluateBuiltHtml, evaluateCsp, readBuiltCsp } from "../../scripts/promises/no-send-csp.ts";
import { evaluateHtmlNavigation, evaluateScripts, isOutsideUrl } from "../../scripts/promises/no-send-html.ts";
import { AFTER_OPERATIONS_PHASE, parseTrafficRecord, trafficFindings, type TrafficRecord } from "../../scripts/promises/traffic-record.ts";
import { buildCsp } from "../../src/security/csp.ts";

const API = { name: "api", origin: "https://abc123.execute-api.ap-northeast-1.amazonaws.com" };
const BASE = "default-src 'self'; base-uri 'none'; form-action 'self'";

function withConnect(connect: string, rest = BASE): string {
  return `${rest}; connect-src ${connect}`;
}

function metaTag(policy: string): string {
  return `<meta http-equiv="Content-Security-Policy" content="${policy.replaceAll("'", "&#39;")}">`;
}

function metaHtml(policy: string): string {
  return `<head>${metaTag(policy)}<script src="/a.js"></script></head>`;
}

const GOOD_POLICY = buildCsp([]);
const EMPTY_RECORD: TrafficRecord = {
  mode: "CSP あり",
  origin: "http://127.0.0.1:4173",
  operations: ["押す: a"],
  requests: [],
  outside: [],
  navigations: [],
  consoleErrors: [],
  guardedCalls: [],
  liveHtmlFindings: [],
  workers: 1,
};

describe("配る HTML の CSP（送らない）", () => {
  it("本物の宛先の一覧から作った CSP は、指摘 0 件", () => {
    const destinations = loadDestinations();
    assert.deepEqual(evaluateCsp(buildCsp(destinations), destinations), []);
  });

  it("宛先を足して作った CSP も、同じ一覧と比べれば指摘 0 件", () => {
    assert.deepEqual(evaluateCsp(buildCsp([API]), [API]), []);
  });

  const wideSources: readonly (readonly [string, RegExp])[] = [
    ["*", /connect-src の \* は広い指定/],
    ["https:", /connect-src の https: は、その方式の全部の住所を許す/],
    ["http:", /connect-src の http: は、その方式の全部の住所を許す/],
    ["ws:", /connect-src の ws: は、その方式の全部の住所を許す/],
    ["wss:", /connect-src の wss: は、その方式の全部の住所を許す/],
    ["data:", /connect-src の data: は、送り先を住所で絞れない/],
    ["blob:", /connect-src の blob: は、送り先を住所で絞れない/],
    ["https://*.example.com", /connect-src の https:\/\/\*\.example\.com は広い指定/],
    ["https://*.amazonaws.com", /connect-src の https:\/\/\*\.amazonaws\.com は広い指定/],
  ];
  for (const [source, expected] of wideSources) {
    it(`connect-src の ${source} を落とす`, () => {
      assert.match(evaluateCsp(withConnect(`'self' ${source}`), []).join("\n"), expected);
    });
  }

});

describe("CSP の connect-src とほかの指示子（送らない）", () => {
  it("connect-src が一覧と一致しないと落とす（一覧の外の住所、一覧の宛先の欠け、'self' の欠け）", () => {
    assert.match(evaluateCsp(withConnect("'self' https://evil.example.com"), []).join("\n"), /一覧の外の https:\/\/evil\.example\.com/);
    assert.match(evaluateCsp(withConnect("'self'"), [API]).join("\n"), /connect-src に一覧の https:\/\/abc123/);
    assert.match(evaluateCsp(withConnect(API.origin), [API]).join("\n"), /connect-src に一覧の 'self' が無い/);
  });

  it("default-src・connect-src・base-uri・form-action が無いと落とす", () => {
    const findings = evaluateCsp("img-src 'self'", []).join("\n");
    for (const name of ["default-src", "connect-src", "base-uri", "form-action"]) assert.match(findings, new RegExp(`${name} が無い`));
  });

  it("ほかの指示子が外を許していても落とす", () => {
    const policy = withConnect("'self'", "default-src 'self' https:; base-uri *; form-action https://forms.example.com");
    const findings = evaluateCsp(`${policy}; img-src 'self' https://cdn.example.com; script-src 'self' 'strict-dynamic'`, []).join("\n");
    assert.match(findings, /default-src の https: は、その方式の全部の住所を許す/);
    assert.match(findings, /base-uri の \* は広い指定/);
    assert.match(findings, /form-action の https:\/\/forms\.example\.com は宛先の一覧の外/);
    assert.match(findings, /img-src の https:\/\/cdn\.example\.com は宛先の一覧の外/);
    assert.match(findings, /script-src の 'strict-dynamic' は、読み込んだスクリプトに住所の決まりを効かせない/);
  });

  it("img-src の blob: と data: は手元の画像なので落とさず、違反の報告の送り先と、2 回書いた指示子は落とす", () => {
    assert.deepEqual(evaluateCsp(withConnect("'self'", `${BASE}; img-src 'self' blob: data:`), []), []);
    const findings = evaluateCsp(`${withConnect("'self'")}; report-uri https://report.example.com; connect-src *`, []).join("\n");
    assert.match(findings, /report-uri は違反の報告を https:\/\/report\.example\.com へ送る/);
    assert.match(findings, /connect-src が 2 回ある/);
  });
});

describe("dist の HTML から CSP を読む（送らない）", () => {
  it("meta の content の &#39; を戻して読む", () => {
    assert.deepEqual(readBuiltCsp(metaHtml(BASE)).policies, [BASE]);
  });

  it("本物の一覧から作った CSP を meta に入れた HTML は、指摘 0 件", () => {
    const destinations = loadDestinations();
    assert.deepEqual(evaluateBuiltHtml(metaHtml(buildCsp(destinations)), destinations), []);
  });

  it("CSP の meta が無い HTML を落とす", () => {
    assert.deepEqual(evaluateBuiltHtml("<head><script src='/a.js'></script></head>", []), [
      "CSP の meta が 0 個ある。1 個にする",
      "CSP の meta より前に <script> がある。前の要素には CSP が効かない",
    ]);
  });

  it("偽の dist の index.html（meta が 2 個、script が先、広い指定、外への先読み、meta refresh）を落とす", () => {
    const html = readFileSync(new URL("../fixtures/promises/violating-dist/index.html", import.meta.url), "utf8");
    const findings = evaluateBuiltHtml(html, []).join("\n");
    assert.match(findings, /CSP の meta が 2 個ある/);
    assert.match(findings, /CSP の meta より前に <script> がある/);
    assert.match(findings, /connect-src の \* は広い指定/);
    assert.match(findings, /default-src の https: は/);
    assert.match(findings, /img-src の https:\/\/cdn\.example\.com は宛先の一覧の外/);
    assert.match(findings, /report-uri は違反の報告を/);
    assert.match(findings, /base-uri が無い/);
    assert.match(findings, /link rel=preconnect が宛先の一覧の外の https:\/\/outside\.test/);
    assert.match(findings, /link rel=dns-prefetch が宛先の一覧の外の \/\/outside2\.test/);
    assert.match(findings, /meta refresh が宛先の一覧の外の http:\/\/127\.0\.0\.1:9911\/refresh へ移る/);
  });

});

describe("CSP の meta の置き場（送らない）", () => {
  it("meta より前の link も、前の要素として落とす", () => {
    const html = `<head><link rel="modulepreload" href="/assets/a.js">${metaTag(GOOD_POLICY)}</head>`;
    assert.deepEqual(evaluateBuiltHtml(html, []), ["CSP の meta より前に <link> がある。前の要素には CSP が効かない"]);
  });

  it("注釈と <template> の中の meta は効かないので数えず、head の外に押し出された meta も落とす", () => {
    assert.match(evaluateBuiltHtml(`<head><!-- ${metaTag(GOOD_POLICY)} --></head>`, []).join("\n"), /CSP の meta が 0 個ある/);
    assert.match(evaluateBuiltHtml(`<head><template>${metaTag(GOOD_POLICY)}</template></head>`, []).join("\n"), /CSP の meta が 0 個ある/);
    assert.deepEqual(evaluateBuiltHtml(`<html><img src="/a.png">${metaTag(GOOD_POLICY)}<head></head></html>`, []), [
      "CSP の meta より前に <img> がある。meta が head の外に出て、CSP が効かない",
    ]);
  });
});

describe("CSP の外の抜け道（送らない）", () => {
  const rels = ["preconnect", "dns-prefetch", "prefetch", "preload", "prerender", "modulepreload"];
  for (const rel of rels) {
    it(`link rel=${rel} で外の住所を指すと落とし、自分の道は落とさない`, () => {
      assert.equal(evaluateHtmlNavigation(`<link rel="${rel}" href="https://outside.test/a">`, []).length, 1);
      assert.deepEqual(evaluateHtmlNavigation(`<link rel="${rel}" href="/assets/a.js">`, []), []);
    });
  }

  it("一覧の宛先への先読みと、自分への meta refresh は落とさない", () => {
    assert.deepEqual(evaluateHtmlNavigation(`<link rel="preconnect" href="${API.origin}">`, [API]), []);
    assert.deepEqual(evaluateHtmlNavigation('<meta http-equiv="refresh" content="5;url=/next">', []), []);
    assert.deepEqual(evaluateHtmlNavigation('<meta http-equiv="refresh" content="5">', []), []);
  });

  it("meta refresh の url の書き方（引用符、url= なし）を読む", () => {
    assert.equal(evaluateHtmlNavigation(`<meta http-equiv="Refresh" content="0; URL='https://outside.test/'">`, []).length, 1);
    assert.equal(evaluateHtmlNavigation('<meta http-equiv="refresh" content="1,https://outside.test/">', []).length, 1);
  });

  it("外の住所の見分けは、網の方式で、'self' と宛先の一覧の外の物だけ", () => {
    assert.equal(isOutsideUrl("//outside.test/a", []), true);
    assert.equal(isOutsideUrl("wss://outside.test/a", []), true);
    assert.equal(isOutsideUrl("/assets/a.js", []), false);
    assert.equal(isOutsideUrl("data:text/plain,a", []), false);
    assert.equal(isOutsideUrl(`${API.origin}/x`, [API]), false);
  });

  it("配る JS の WebRTC（RTCPeerConnection）を落とす（偽の dist の assets/index.js）", () => {
    const text = readFileSync(new URL("../fixtures/promises/violating-dist/assets/index.js", import.meta.url), "utf8");
    assert.deepEqual(evaluateScripts([{ path: "dist/assets/index.js", text }]), [
      "配る JS dist/assets/index.js が RTCPeerConnection を使う。WebRTC の通信は CSP でも通信の記録でも止まらない",
    ]);
    assert.deepEqual(evaluateScripts([{ path: "dist/assets/three.js", text: "fetch('/a')" }]), []);
  });
});

describe("画面の試験が書く通信の記録（送らない）", () => {
  it("形の合う記録を読み、外への要求の一覧を返す", () => {
    assert.deepEqual(parseTrafficRecord({ ...EMPTY_RECORD, outside: ["https://x.test/"] }).outside, ["https://x.test/"]);
  });

  it("欄の欠けた記録は読まずに断る", () => {
    const withoutErrors = Object.fromEntries(Object.entries(EMPTY_RECORD).filter(([key]) => key !== "consoleErrors"));
    assert.throws(() => parseTrafficRecord(withoutErrors), /consoleErrors/);
    assert.throws(() => parseTrafficRecord({ ...EMPTY_RECORD, guardedCalls: [{ api: "Worker" }] }), /guardedCalls/);
  });

  it("何も送らなかった記録は、指摘 0 件", () => {
    const calls = [{ api: "Worker", detail: "/assets/sample-worker.js", phase: "操作「見本の計算を始める」の間" }];
    assert.deepEqual(trafficFindings({ ...EMPTY_RECORD, guardedCalls: calls }), []);
  });

  it("外への要求・移動・エラー・WebRTC・遅れた Worker・長く生きる Worker・操作の後の DOM を、1 件ずつ指摘する", () => {
    const record: TrafficRecord = {
      ...EMPTY_RECORD,
      outside: ["https://outside.test/a"],
      navigations: ["https://outside.test/moved"],
      consoleErrors: ["Refused to connect"],
      guardedCalls: [
        { api: "WebRTC", detail: "RTCPeerConnection", phase: "読み込み" },
        { api: "Worker", detail: "/assets/late.js", phase: AFTER_OPERATIONS_PHASE },
        { api: "ServiceWorker", detail: "/sw.js", phase: "読み込み" },
      ],
      liveHtmlFindings: ["link rel=preconnect が宛先の一覧の外の https://outside.test へ先に通信する"],
    };
    const findings = trafficFindings(record);
    assert.equal(findings.length, 7);
    assert.match(findings.join("\n"), /読み込みに RTCPeerConnection を作ろうとした/);
    assert.match(findings.join("\n"), /時計を進めた間に Worker（\/assets\/late\.js）が起きた/);
    assert.match(findings.join("\n"), /ページが配信の外へ移ろうとした: https:\/\/outside\.test\/moved/);
  });
});
