// 家具の形を箱で組むための道具（Issue #59）。寸法は種から引き、1mm に丸める。
import type { SeededDraws } from "./seeded-draws.ts";
import type { FurnitureBox, FurnitureMaterial, PartName, PartsTruth } from "./furniture-types.ts";

const MM_PER_M = 1000;
const HALF = 0.5;

export interface ShapeResult {
  readonly boxes: readonly FurnitureBox[];
  readonly materials: readonly FurnitureMaterial[];
  readonly parts: PartsTruth;
}

export const toMm = (valueM: number): number => Math.round(valueM * MM_PER_M) / MM_PER_M;

// 寸法を幅の中から引き、1mm に丸める
export const drawMm = (draws: SeededDraws, [min, max]: readonly [number, number]): number => toMm(draws.uniform(min, max));

export const half = (valueM: number): number => valueM * HALF;

export interface Span {
  readonly from: number;
  readonly to: number;
}

export const span = (from: number, to: number): Span => ({ from, to });

// 中心 0 で幅 size の区間
export const centered = (size: number): Span => span(-half(size), half(size));

export function box(part: PartName, material: number, x: Span, y: Span, z: Span): FurnitureBox {
  return { part, material, min: { x: x.from, y: y.from, z: z.from }, max: { x: x.to, y: y.to, z: z.to } };
}

// 四隅の脚。中心から outerX と outerZ までの所に、太さ thickness の角の脚を立てる
export function cornerLegs(material: number, outerX: number, outerZ: number, thickness: number, height: number): FurnitureBox[] {
  const legs: FurnitureBox[] = [];
  for (const sideX of [-1, 1] as const) {
    for (const sideZ of [-1, 1] as const) {
      const x = sideX < 0 ? span(-outerX, -outerX + thickness) : span(outerX - thickness, outerX);
      const z = sideZ < 0 ? span(-outerZ, -outerZ + thickness) : span(outerZ - thickness, outerZ);
      legs.push(box("leg", material, x, span(0, height), z));
    }
  }
  return legs;
}

// 区間を count 個に等しく分け、間に gap の隙間を空ける
export function splitSpan(whole: Span, count: number, gap: number): Span[] {
  const size = (whole.to - whole.from - gap * (count - 1)) / count;
  return Array.from({ length: count }, (_, index) => {
    const from = whole.from + index * (size + gap);
    return span(from, from + size);
  });
}

export const NO_PARTS: PartsTruth = { topThicknessM: null, legThicknessM: null, seatHeightM: null };
