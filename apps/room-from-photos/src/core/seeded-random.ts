// 種つきの乱数。模擬計算（docs/room-from-photos/camera-check.mjs）と同じ線形合同法で、同じ並びを出す。
// 同じ種なら、どの機械でも同じ並びになる（仕様書 10.5 節の「乱数」）。

const MULTIPLIER = 1664525;
const INCREMENT = 1013904223;
const STATE_COUNT = 2 ** 32;
// 状態の整数を [0, 1) の中央に寄せる半目盛り。模擬計算と同じ値にする
const HALF_STEP = 0.5;

export function createSeededRandom(seed: number): () => number {
  if (!Number.isInteger(seed) || seed < 0 || seed >= STATE_COUNT) {
    throw new RangeError(`種は 0 以上 2 の 32 乗未満の整数にする（受け取った値: ${String(seed)}）`);
  }
  let state = seed;
  return () => {
    // 積は 2 の 53 乗より小さいので、浮動小数でも誤差なく計算できる
    state = (state * MULTIPLIER + INCREMENT) >>> 0;
    return (state + HALF_STEP) / STATE_COUNT;
  };
}
