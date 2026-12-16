// 作り物の部屋の値を種から引く道具。乱数の本体は core の種つきの乱数（模擬計算と同じ線形合同法）を使う。
import { createSeededRandom } from "../core/seeded-random.ts";

// 線形合同法は、隣り合う種（5801 と 5802）の最初の値がほぼ同じになる。
// そこで種を MurmurHash3 の仕上げの式で混ぜてから渡し、隣の部屋と似た値が出ないようにする
const MIX_MULTIPLIER_1 = 0x85ebca6b;
const MIX_MULTIPLIER_2 = 0xc2b2ae35;
const MIX_SHIFT_1 = 16;
const MIX_SHIFT_2 = 13;
const BOX_MULLER_SCALE = 2;
const FULL_TURN_RAD = 2 * Math.PI;
const COIN_THRESHOLD = 0.5;

export function mixSeed(seed: number): number {
  let mixed = seed >>> 0;
  mixed = Math.imul(mixed ^ (mixed >>> MIX_SHIFT_1), MIX_MULTIPLIER_1);
  mixed = Math.imul(mixed ^ (mixed >>> MIX_SHIFT_2), MIX_MULTIPLIER_2);
  return (mixed ^ (mixed >>> MIX_SHIFT_1)) >>> 0;
}

export interface SeededDraws {
  uniform(min: number, max: number): number;
  // 平均 0、標準偏差 1 の正規分布。模擬計算と同じ Box-Muller の式
  gauss(): number;
  pick<T>(choices: readonly [T, ...T[]]): T;
  sign(): 1 | -1;
}

export function createSeededDraws(seed: number): SeededDraws {
  const next = createSeededRandom(mixSeed(seed));
  return {
    uniform: (min, max) => min + (max - min) * next(),
    gauss: () => Math.sqrt(-BOX_MULLER_SCALE * Math.log(next())) * Math.cos(FULL_TURN_RAD * next()),
    pick: (choices) => choices[Math.floor(next() * choices.length)] ?? choices[0],
    sign: () => (next() < COIN_THRESHOLD ? -1 : 1),
  };
}
