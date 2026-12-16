// 条件 3: 画面と Worker の間の受け渡し。境目で unknown を受けて形を確かめる。
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { parseSampleRequest, parseSampleResponse } from "../../src/protocol/sample-messages.ts";

describe("Worker への頼み（条件 3）", () => {
  it("形の合う頼みを、そのまま受け取る", () => {
    const request = { kind: "start", seed: 20261215, sampleCount: 1000, minDurationMs: 3000 };
    assert.deepEqual(parseSampleRequest(request), request);
  });

  it("種が文字列の頼みは、undefined を返して受け取らない", () => {
    assert.equal(parseSampleRequest({ kind: "start", seed: "1", sampleCount: 1000, minDurationMs: 3000 }), undefined);
  });
});

describe("Worker からの返事（条件 3）", () => {
  it("終わりの返事を受け取る", () => {
    const response = {
      kind: "done",
      elapsedMs: 3004,
      result: { seed: 1, sampleCount: 10, insideCount: 8, estimate: 3.2 },
    };
    assert.deepEqual(parseSampleResponse(response), response);
  });

  it("失敗の返事を受け取る", () => {
    assert.deepEqual(parseSampleResponse({ kind: "failed" }), { kind: "failed" });
  });

  it("知らない種類の返事は、undefined を返して受け取らない", () => {
    assert.equal(parseSampleResponse({ kind: "progress" }), undefined);
  });
});
