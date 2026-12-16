// 条件 5 と仕様書 6.1 節: 宛先の一覧から CSP を作る。広い指定は受け付けない。
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { loadDestinations } from "../../config/destinations.ts";
import { buildCsp, parseDestinations } from "../../src/security/csp.ts";

const BASE_POLICY =
  "default-src 'self'; connect-src 'self'; img-src 'self' blob:; object-src 'none'; base-uri 'none'; form-action 'self'";

describe("CSP を宛先の一覧から作る（条件 5）", () => {
  it("一覧が空なら、connect-src は 'self' だけになる", () => {
    assert.equal(buildCsp([]), BASE_POLICY);
  });

  it("宛先を足すと、connect-src にその住所だけが並ぶ", () => {
    const api = { name: "api", origin: "https://abc123.execute-api.ap-northeast-1.amazonaws.com" };
    assert.match(buildCsp([api]), /connect-src 'self' https:\/\/abc123\.execute-api\.ap-northeast-1\.amazonaws\.com;/);
  });

  it("* を含む宛先は、受け付けない", () => {
    assert.throws(() => parseDestinations({ destinations: [{ name: "api", origin: "https://*.amazonaws.com" }] }), /広い指定/);
  });

  it("https でない宛先は、受け付けない", () => {
    assert.throws(() => parseDestinations({ destinations: [{ name: "api", origin: "http://example.com" }] }), /https/);
  });

  it("道や問いの付いた宛先は、受け付けない", () => {
    assert.throws(() => parseDestinations({ destinations: [{ name: "api", origin: "https://example.com/api" }] }), /住所だけ/);
  });

  it("設定ファイルの一覧は今は空で、CSP は基本の形と同じになる", () => {
    assert.equal(buildCsp(loadDestinations()), BASE_POLICY);
  });
});
