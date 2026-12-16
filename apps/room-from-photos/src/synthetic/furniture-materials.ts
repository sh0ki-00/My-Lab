// 作り物の家具の材料（Issue #59）。色・模様・凹凸・光沢を種から引く。
// 模様は色の倍率で、平均がほぼ 1 になる形（正弦と、正負が同じ幅の縞と市松）にする。単色の偽物は、元の色の平均で塗るため。
import type { Rgb } from "./render-photo.ts";
import type { SeededDraws } from "./seeded-draws.ts";
import type { BumpKind, BumpSpec, FurnitureMaterial, GlossSpec, PatternKind, PatternSpec } from "./furniture-types.ts";

const RAD_PER_DEG = Math.PI / 180;
const FULL_TURN_RAD = 2 * Math.PI;
const HALF = 0.5;
const ROUND_DIGITS = 1e6;

// 色の候補（RGB）。木・布・塗り・金属・笠・敷物
const WOOD_RGB: readonly [Rgb, ...Rgb[]] = [[156, 110, 70], [190, 150, 105], [120, 82, 52], [208, 176, 136]];
const FABRIC_RGB: readonly [Rgb, ...Rgb[]] = [[86, 108, 140], [150, 64, 62], [108, 128, 98], [176, 166, 146], [72, 72, 80]];
const PAINT_RGB: readonly [Rgb, ...Rgb[]] = [[44, 44, 48], [226, 224, 218], [70, 100, 92]];
const METAL_RGB: readonly [Rgb, ...Rgb[]] = [[172, 172, 178], [64, 64, 68], [184, 150, 96]];
const SHADE_RGB: readonly [Rgb, ...Rgb[]] = [[240, 230, 208], [226, 226, 220]];
const RUG_RGB: readonly [Rgb, ...Rgb[]] = [[168, 72, 58], [62, 88, 130], [196, 170, 120]];

// 模様の値の幅。周期は m、濃さは色の倍率の揺れ幅
const GRAIN_PERIOD_RANGE_M = [0.006, 0.012] as const;
const GRAIN_CONTRAST_RANGE = [0.1, 0.18] as const;
const WEAVE_PERIOD_RANGE_M = [0.008, 0.016] as const;
const WEAVE_CONTRAST_RANGE = [0.06, 0.1] as const;
const RUG_PERIOD_RANGE_M = [0.12, 0.24] as const;
const RUG_CONTRAST_RANGE = [0.22, 0.32] as const;

// 凹凸の傾きの幅（度）
const GRAIN_TILT_RANGE_DEG = [6, 10] as const;
const WEAVE_TILT_RANGE_DEG = [8, 12] as const;
const SHADE_TILT_RANGE_DEG = [3, 5] as const;

// 光沢の幅。強さは 0〜1、鋭さは Blinn-Phong の指数
const WOOD_SPECULAR_RANGE = [0.15, 0.3] as const;
const WOOD_SHININESS_RANGE = [20, 40] as const;
const FABRIC_SPECULAR_RANGE = [0.03, 0.08] as const;
const FABRIC_SHININESS_RANGE = [4, 10] as const;
const PAINT_SPECULAR_RANGE = [0.3, 0.5] as const;
const PAINT_SHININESS_RANGE = [40, 80] as const;
const METAL_SPECULAR_RANGE = [0.6, 0.8] as const;
const METAL_SHININESS_RANGE = [80, 150] as const;

const round6 = (value: number): number => Math.round(value * ROUND_DIGITS) / ROUND_DIGITS;
const drawRange = (draws: SeededDraws, [min, max]: readonly [number, number]): number => round6(draws.uniform(min, max));

const NO_PATTERN: PatternSpec = { kind: "none", periodM: 0, contrast: 0, phase: 0 };
const NO_BUMP: BumpSpec = { kind: "none", periodM: 0, slope: 0, tiltDeg: 0, phase: 0 };

function pattern(draws: SeededDraws, kind: PatternKind, periodRange: readonly [number, number], contrastRange: readonly [number, number]): PatternSpec {
  return { kind, periodM: drawRange(draws, periodRange), contrast: drawRange(draws, contrastRange), phase: drawRange(draws, [0, FULL_TURN_RAD]) };
}

// 傾きは度で引き、正接を slope に持つ。試験は tiltDeg と slope の対応を確かめる
function bump(draws: SeededDraws, kind: BumpKind, periodM: number, tiltRange: readonly [number, number]): BumpSpec {
  const tiltDeg = drawRange(draws, tiltRange);
  return { kind, periodM, slope: Math.tan(tiltDeg * RAD_PER_DEG), tiltDeg, phase: drawRange(draws, [0, FULL_TURN_RAD]) };
}

// 照り返しの広さ: 半分の角 θ は cos(θ)^shininess = 0.5 を満たす角
export function glossSpec(specular: number, shininess: number): GlossSpec {
  return { specular, shininess, highlightHalfAngleDeg: Math.acos(HALF ** (1 / shininess)) / RAD_PER_DEG };
}

function drawGloss(draws: SeededDraws, specularRange: readonly [number, number], shininessRange: readonly [number, number]): GlossSpec {
  return glossSpec(drawRange(draws, specularRange), drawRange(draws, shininessRange));
}

export function woodMaterial(draws: SeededDraws, name: string): FurnitureMaterial {
  const grain = pattern(draws, "wood-grain", GRAIN_PERIOD_RANGE_M, GRAIN_CONTRAST_RANGE);
  return {
    name,
    baseRgb: draws.pick(WOOD_RGB),
    pattern: grain,
    bump: bump(draws, "grain", grain.periodM, GRAIN_TILT_RANGE_DEG),
    gloss: drawGloss(draws, WOOD_SPECULAR_RANGE, WOOD_SHININESS_RANGE),
  };
}

export function fabricMaterial(draws: SeededDraws, name: string): FurnitureMaterial {
  const weave = pattern(draws, "weave", WEAVE_PERIOD_RANGE_M, WEAVE_CONTRAST_RANGE);
  return {
    name,
    baseRgb: draws.pick(FABRIC_RGB),
    pattern: weave,
    bump: bump(draws, "weave", weave.periodM, WEAVE_TILT_RANGE_DEG),
    gloss: drawGloss(draws, FABRIC_SPECULAR_RANGE, FABRIC_SHININESS_RANGE),
  };
}

// 塗りの材料。模様も凹凸も無い
export function paintMaterial(draws: SeededDraws, name: string): FurnitureMaterial {
  return { name, baseRgb: draws.pick(PAINT_RGB), pattern: NO_PATTERN, bump: NO_BUMP, gloss: drawGloss(draws, PAINT_SPECULAR_RANGE, PAINT_SHININESS_RANGE) };
}

export function metalMaterial(draws: SeededDraws, name: string): FurnitureMaterial {
  return { name, baseRgb: draws.pick(METAL_RGB), pattern: NO_PATTERN, bump: NO_BUMP, gloss: drawGloss(draws, METAL_SPECULAR_RANGE, METAL_SHININESS_RANGE) };
}

// 照明の笠。色の模様は無く、布目の浅い凹凸だけがある
export function shadeMaterial(draws: SeededDraws, name: string): FurnitureMaterial {
  const periodM = drawRange(draws, WEAVE_PERIOD_RANGE_M);
  return {
    name,
    baseRgb: draws.pick(SHADE_RGB),
    pattern: NO_PATTERN,
    bump: bump(draws, "weave", periodM, SHADE_TILT_RANGE_DEG),
    gloss: drawGloss(draws, FABRIC_SPECULAR_RANGE, FABRIC_SHININESS_RANGE),
  };
}

// 敷物。縞か市松の大きな模様に、布目の凹凸を重ねる
export function rugMaterial(draws: SeededDraws, name: string, kind: "stripes" | "checker"): FurnitureMaterial {
  const motif = pattern(draws, kind, RUG_PERIOD_RANGE_M, RUG_CONTRAST_RANGE);
  return {
    name,
    baseRgb: draws.pick(RUG_RGB),
    pattern: motif,
    bump: bump(draws, "weave", drawRange(draws, WEAVE_PERIOD_RANGE_M), WEAVE_TILT_RANGE_DEG),
    gloss: drawGloss(draws, FABRIC_SPECULAR_RANGE, FABRIC_SHININESS_RANGE),
  };
}

export { NO_BUMP, NO_PATTERN };
