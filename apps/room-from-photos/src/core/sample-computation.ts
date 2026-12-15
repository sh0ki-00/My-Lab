// 見本の計算。道具の組み合わせ（Worker・種つきの乱数・試験）を確かめるためだけの、仮の計算。
// 正方形の中に点を打ち、4 分の 1 の円に入った割合から円周率を見積もる。DOM にも three.js にも依らない。
import { createSeededRandom } from "./seeded-random.ts";

export interface SampleInput {
  readonly seed: number;
  readonly sampleCount: number;
}

export interface SampleResult {
  readonly seed: number;
  readonly sampleCount: number;
  readonly insideCount: number;
  readonly estimate: number;
}

// 4 分の 1 の円の面積は、正方形の π/4 なので、割合を 4 倍すると円周率になる
const QUARTER_CIRCLE_FACTOR = 4;

export function runSampleComputation(input: SampleInput): SampleResult {
  const { seed, sampleCount } = input;
  if (!Number.isInteger(sampleCount) || sampleCount <= 0) {
    throw new RangeError(`回数は 1 以上の整数にする（受け取った値: ${String(sampleCount)}）`);
  }
  const nextRandom = createSeededRandom(seed);
  let insideCount = 0;
  for (let drawn = 0; drawn < sampleCount; drawn += 1) {
    const x = nextRandom();
    const y = nextRandom();
    if (x * x + y * y < 1) insideCount += 1;
  }
  return { seed, sampleCount, insideCount, estimate: (QUARTER_CIRCLE_FACTOR * insideCount) / sampleCount };
}
