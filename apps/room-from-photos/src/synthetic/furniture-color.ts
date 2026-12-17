// 色の差の物差し（Issue #59）。仕様書 8 章の本物らしさの行は、色の差を ΔE2000（CIEDE2000）で測る。
// sRGB（0〜255）を CIE L*a*b*（D65 の白）に直し、Sharma ほか（2005）の式で ΔE2000 を求める。
import { SRGB_TO_LINEAR } from "./furniture-texture.ts";

export type Lab = readonly [number, number, number];

const RAD_PER_DEG = Math.PI / 180;
const DEG_PER_RAD = 180 / Math.PI;
// D65 の白（Y = 1）
const WHITE_X = 0.95047;
const WHITE_Z = 1.08883;
// sRGB の線形の値から XYZ への行列（IEC 61966-2-1）
const M = [
  [0.4124564, 0.3575761, 0.1804375],
  [0.2126729, 0.7151522, 0.072175],
  [0.0193339, 0.119192, 0.9503041],
] as const;
const LAB_EPSILON = 216 / 24389;
const LAB_KAPPA = 24389 / 27;
const LAB_OFFSET = 16;
const LAB_L_SCALE = 116;
const LAB_A_SCALE = 500;
const LAB_B_SCALE = 200;
// CIEDE2000 の定数
const POW7_25 = 25 ** 7;
const HALF_TURN_DEG = 180;
const FULL_TURN_DEG = 360;
const T1 = 0.17;
const T2 = 0.24;
const T3 = 0.32;
const T4 = 0.2;
const T1_DEG = 30;
const T3_DEG = 6;
const T4_DEG = 63;
const SL_CENTER = 50;
const SL_SCALE = 0.015;
const SL_OFFSET = 20;
const SC_SCALE = 0.045;
const SH_SCALE = 0.015;
const RT_CENTER_DEG = 275;
const RT_WIDTH_DEG = 25;
const RT_ANGLE = 30;
const HALF = 0.5;
const SEVEN = 7;
const TWO = 2;
const THREE = 3;
const FOUR = 4;

const labF = (t: number): number => (t > LAB_EPSILON ? Math.cbrt(t) : (LAB_KAPPA * t + LAB_OFFSET) / LAB_L_SCALE);

// 線形の sRGB（0〜1）を L*a*b* に直す
export function linearRgbToLab(red: number, green: number, blue: number): Lab {
  const x = (M[0][0] * red + M[0][1] * green + M[0][2] * blue) / WHITE_X;
  const y = M[1][0] * red + M[1][1] * green + M[1][2] * blue;
  const z = (M[2][0] * red + M[2][1] * green + M[2][2] * blue) / WHITE_Z;
  const fx = labF(x);
  const fy = labF(y);
  const fz = labF(z);
  return [LAB_L_SCALE * fy - LAB_OFFSET, LAB_A_SCALE * (fx - fy), LAB_B_SCALE * (fy - fz)];
}

export function srgbToLab(red: number, green: number, blue: number): Lab {
  return linearRgbToLab(SRGB_TO_LINEAR[red] ?? 0, SRGB_TO_LINEAR[green] ?? 0, SRGB_TO_LINEAR[blue] ?? 0);
}

const hueDeg = (b: number, a: number): number => {
  if (a === 0 && b === 0) return 0;
  const degrees = Math.atan2(b, a) * DEG_PER_RAD;
  return degrees < 0 ? degrees + FULL_TURN_DEG : degrees;
};

// CIEDE2000（kL = kC = kH = 1）
export function deltaE2000(first: Lab, second: Lab): number {
  const [l1, a1, b1] = first;
  const [l2, a2, b2] = second;
  const c1 = Math.hypot(a1, b1);
  const c2 = Math.hypot(a2, b2);
  const cMean7 = ((c1 + c2) * HALF) ** SEVEN;
  const g = HALF * (1 - Math.sqrt(cMean7 / (cMean7 + POW7_25)));
  const a1p = (1 + g) * a1;
  const a2p = (1 + g) * a2;
  const c1p = Math.hypot(a1p, b1);
  const c2p = Math.hypot(a2p, b2);
  const h1p = hueDeg(b1, a1p);
  const h2p = hueDeg(b2, a2p);
  const dL = l2 - l1;
  const dC = c2p - c1p;
  let dh = 0;
  if (c1p * c2p !== 0) {
    dh = h2p - h1p;
    if (dh > HALF_TURN_DEG) dh -= FULL_TURN_DEG;
    else if (dh < -HALF_TURN_DEG) dh += FULL_TURN_DEG;
  }
  const dH = TWO * Math.sqrt(c1p * c2p) * Math.sin((dh * HALF) * RAD_PER_DEG);
  const lMean = (l1 + l2) * HALF;
  const cMeanP = (c1p + c2p) * HALF;
  let hMean = h1p + h2p;
  if (c1p * c2p !== 0) {
    if (Math.abs(h1p - h2p) > HALF_TURN_DEG) hMean += hMean < FULL_TURN_DEG ? FULL_TURN_DEG : -FULL_TURN_DEG;
    hMean *= HALF;
  }
  const t =
    1 -
    T1 * Math.cos((hMean - T1_DEG) * RAD_PER_DEG) +
    T2 * Math.cos(TWO * hMean * RAD_PER_DEG) +
    T3 * Math.cos((THREE * hMean + T3_DEG) * RAD_PER_DEG) -
    T4 * Math.cos((FOUR * hMean - T4_DEG) * RAD_PER_DEG);
  const lShift = (lMean - SL_CENTER) ** 2;
  const sl = 1 + (SL_SCALE * lShift) / Math.sqrt(SL_OFFSET + lShift);
  const sc = 1 + SC_SCALE * cMeanP;
  const sh = 1 + SH_SCALE * cMeanP * t;
  const cMeanP7 = cMeanP ** SEVEN;
  const rc = TWO * Math.sqrt(cMeanP7 / (cMeanP7 + POW7_25));
  const rt = -Math.sin(TWO * RT_ANGLE * Math.exp(-(((hMean - RT_CENTER_DEG) / RT_WIDTH_DEG) ** 2)) * RAD_PER_DEG) * rc;
  const termL = dL / sl;
  const termC = dC / sc;
  const termH = dH / sh;
  return Math.sqrt(termL * termL + termC * termC + termH * termH + rt * termC * termH);
}

// 重みつきの中央値。重みを足して半分を超えた所の値
export function weightedMedian(values: readonly number[], weights: readonly number[]): number {
  const order = values.map((_, index) => index).sort((a, b) => (values[a] ?? 0) - (values[b] ?? 0) || a - b);
  const total = weights.reduce((sum, weight) => sum + weight, 0);
  let running = 0;
  for (const index of order) {
    running += weights[index] ?? 0;
    if (running >= total * HALF) return values[index] ?? Number.NaN;
  }
  return Number.NaN;
}
