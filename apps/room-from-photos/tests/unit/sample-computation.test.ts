// 条件 2 と 4: 計算の見本の試験。同じ入力と同じ種なら、2 回の結果が同じになる。
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { runSampleComputation } from "../../src/core/sample-computation.ts";
import { createSeededRandom } from "../../src/core/seeded-random.ts";

const MOCK_SEED = 20261215;
const SAMPLE_COUNT = 200_000;

describe("見本の計算（条件 4）", () => {
  it("同じ入力と同じ種なら、2 回の結果が同じになる", () => {
    const input = { seed: MOCK_SEED, sampleCount: SAMPLE_COUNT };
    const first = runSampleComputation(input);
    const second = runSampleComputation(input);
    assert.equal(JSON.stringify(second), JSON.stringify(first));
  });

  it("種を変えると、結果が変わる", () => {
    const first = runSampleComputation({ seed: MOCK_SEED, sampleCount: SAMPLE_COUNT });
    const other = runSampleComputation({ seed: MOCK_SEED + 1, sampleCount: SAMPLE_COUNT });
    assert.notEqual(other.insideCount, first.insideCount);
  });

  it("円周率の見積もりが、20 万回で 3.12 から 3.16 に入る", () => {
    const result = runSampleComputation({ seed: MOCK_SEED, sampleCount: SAMPLE_COUNT });
    assert.ok(result.estimate > 3.12 && result.estimate < 3.16, `見積もり ${String(result.estimate)}`);
  });

  it("回数が 0 以下か整数でなければ、RangeError で止まる", () => {
    assert.throws(() => runSampleComputation({ seed: MOCK_SEED, sampleCount: 0 }), RangeError);
    assert.throws(() => runSampleComputation({ seed: MOCK_SEED, sampleCount: 1.5 }), RangeError);
  });
});

describe("種つきの乱数", () => {
  it("模擬計算（camera-check.mjs）と同じ並びから始まる", () => {
    const next = createSeededRandom(MOCK_SEED);
    assert.deepEqual([next(), next(), next()], [0.5191177843371406, 0.7658479757374153, 0.33768851787317544]);
  });

  it("種が 0 から 2 の 32 乗未満の整数でなければ、RangeError で止まる", () => {
    assert.throws(() => createSeededRandom(-1), RangeError);
    assert.throws(() => createSeededRandom(2 ** 32), RangeError);
  });
});
