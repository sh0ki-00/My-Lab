// 作り物の家具の形（Issue #59）。種類と形の型から、箱の集まり・材料・部品の正解を作る。
// 21 個とも、この式とその続き（furniture-shapes-seating.ts）で作り、外から取った立体は使わない。許諾は CC0 にする。
// ここには机・棚・たんす・照明・敷物を置き、座る家具（椅子・ソファ・ベッド）は furniture-shapes-seating.ts に置く。
import { box, centered, cornerLegs, drawMm, half, NO_PARTS, span, splitSpan, type ShapeResult } from "./furniture-shape-kit.ts";
import { metalMaterial, rugMaterial, shadeMaterial, woodMaterial } from "./furniture-materials.ts";
import { buildBed, buildChair, buildSofa } from "./furniture-shapes-seating.ts";
import type { SeededDraws } from "./seeded-draws.ts";
import type { FurnitureBox, FurnitureCatalogEntry, VariantByKind } from "./furniture-types.ts";

// 机（m）
const DESK_WIDTH_RANGE_M = [1.0, 1.6] as const;
const DESK_DEPTH_RANGE_M = [0.5, 0.75] as const;
const DESK_HEIGHT_RANGE_M = [0.7, 0.76] as const;
const DESK_TOP_RANGE_M = [0.02, 0.04] as const;
const DESK_LEG_RANGE_M = [0.04, 0.06] as const;
const DESK_INSET_RANGE_M = [0.02, 0.06] as const;
const PEDESTAL_WIDTH_RANGE_M = [0.36, 0.42] as const;
const MODESTY_PANEL_HEIGHT_M = 0.3;
const THIN_PANEL_M = 0.015;
const DRAWER_FRONT_M = 0.012;
const DRAWER_GAP_M = 0.004;
const PEDESTAL_DRAWERS = 3;

// 棚（m）。仕切りの数は、上下の板の間を分ける数
const SHELF_WIDTH_RANGE_M = [0.6, 1.2] as const;
const LOW_SHELF_WIDTH_RANGE_M = [1.2, 1.6] as const;
const SHELF_DEPTH_RANGE_M = [0.25, 0.4] as const;
const SHELF_HEIGHT_RANGE_M = [1.2, 1.8] as const;
const LOW_SHELF_HEIGHT_RANGE_M = [0.7, 0.9] as const;
const SHELF_SIDE_RANGE_M = [0.015, 0.025] as const;
const SHELF_TOP_RANGE_M = [0.02, 0.03] as const;
const SHELF_PLINTH_RANGE_M = [0.05, 0.08] as const;
const SHELF_BACK_M = 0.006;
const SHELF_BOARD_RECESS_M = 0.01;
const PLINTH_RECESS_M = 0.02;
const SHELF_COMPARTMENTS: Readonly<Record<VariantByKind["shelf"], number>> = { bookcase: 5, "open-frame": 4, "low-wide": 2 };

// たんす（m）。引き出しは行と列
const CHEST_WIDTH_RANGE_M = [0.6, 1.2] as const;
const CHEST_DEPTH_RANGE_M = [0.4, 0.5] as const;
const CHEST_HEIGHT_RANGE_M = [0.7, 1.0] as const;
const TALL_CHEST_HEIGHT_RANGE_M = [0.95, 1.2] as const;
const CHEST_LEG_HEIGHT_RANGE_M = [0.05, 0.1] as const;
const CHEST_LEG_RANGE_M = [0.03, 0.05] as const;
const CHEST_TOP_RANGE_M = [0.02, 0.03] as const;
const CHEST_OVERHANG_RANGE_M = [0.01, 0.02] as const;
const CHEST_LEG_INSET_M = 0.02;
const CHEST_DRAWERS: Readonly<Record<VariantByKind["chest"], readonly [number, number]>> = {
  "three-drawers": [3, 1],
  "four-drawers": [4, 1],
  "two-by-three": [3, 2],
};

// 照明（m）
const LAMP_SIZES = {
  floor: { height: [1.4, 1.65], base: [0.25, 0.32], baseThickness: [0.025, 0.035], pole: [0.025, 0.035], shade: [0.35, 0.45], shadeHeight: [0.28, 0.35] },
  table: { height: [0.4, 0.55], base: [0.12, 0.16], baseThickness: [0.02, 0.03], pole: [0.015, 0.025], shade: [0.22, 0.3], shadeHeight: [0.16, 0.22] },
} as const;

// 敷物（m）
const RUG_WIDTH_RANGE_M = [1.2, 2.0] as const;
const RUG_DEPTH_RANGE_M = [0.8, 1.4] as const;
const RUG_THICKNESS_RANGE_M = [0.008, 0.015] as const;

function buildDesk(variant: VariantByKind["desk"], draws: SeededDraws): ShapeResult {
  const width = drawMm(draws, DESK_WIDTH_RANGE_M);
  const depth = drawMm(draws, DESK_DEPTH_RANGE_M);
  const height = drawMm(draws, DESK_HEIGHT_RANGE_M);
  const top = drawMm(draws, DESK_TOP_RANGE_M);
  const leg = drawMm(draws, DESK_LEG_RANGE_M);
  const inset = drawMm(draws, DESK_INSET_RANGE_M);
  const underTop = height - top;
  const boxes: FurnitureBox[] = [box("top", 0, centered(width), span(underTop, height), centered(depth))];
  const legMaterial = variant === "four-legs" ? 1 : 0;
  const materials = variant === "four-legs" ? [woodMaterial(draws, "天板の木"), metalMaterial(draws, "脚の金属")] : [woodMaterial(draws, "木")];
  const innerZ = span(-half(depth) + inset, half(depth) - inset);
  if (variant === "four-legs") boxes.push(...cornerLegs(legMaterial, half(width) - inset, half(depth) - inset, leg, underTop));
  if (variant === "side-panels") {
    boxes.push(box("leg", 0, span(-half(width) + inset, -half(width) + inset + leg), span(0, underTop), innerZ));
    boxes.push(box("leg", 0, span(half(width) - inset - leg, half(width) - inset), span(0, underTop), innerZ));
    const between = span(-half(width) + inset + leg, half(width) - inset - leg);
    boxes.push(box("panel", 0, between, span(underTop - MODESTY_PANEL_HEIGHT_M, underTop), span(innerZ.from, innerZ.from + THIN_PANEL_M)));
  }
  if (variant === "pedestal") boxes.push(...deskPedestal(draws, { width, depth, underTop, leg, inset }));
  return { boxes, materials, parts: { ...NO_PARTS, topThicknessM: top, legThicknessM: leg } };
}

// 片袖の机: 左に脚 2 本、右に引き出しの箱
function deskPedestal(
  draws: SeededDraws,
  desk: { readonly width: number; readonly depth: number; readonly underTop: number; readonly leg: number; readonly inset: number },
): FurnitureBox[] {
  const pedestalWidth = drawMm(draws, PEDESTAL_WIDTH_RANGE_M);
  const outerX = half(desk.width) - desk.inset;
  const outerZ = half(desk.depth) - desk.inset;
  const leftLegs = cornerLegs(0, outerX, outerZ, desk.leg, desk.underTop).filter((leg) => leg.max.x < 0);
  const pedestalX = span(outerX - pedestalWidth, outerX);
  const frontZ = span(outerZ, outerZ + DRAWER_FRONT_M);
  const drawers = splitSpan(span(DRAWER_GAP_M, desk.underTop - DRAWER_GAP_M), PEDESTAL_DRAWERS, DRAWER_GAP_M).map((rows) =>
    box("drawer", 0, span(pedestalX.from + DRAWER_GAP_M, pedestalX.to - DRAWER_GAP_M), rows, frontZ),
  );
  return [...leftLegs, box("base", 0, pedestalX, span(0, desk.underTop), span(-outerZ, outerZ)), ...drawers];
}

function buildShelf(variant: VariantByKind["shelf"], draws: SeededDraws): ShapeResult {
  const isLow = variant === "low-wide";
  const width = drawMm(draws, isLow ? LOW_SHELF_WIDTH_RANGE_M : SHELF_WIDTH_RANGE_M);
  const depth = drawMm(draws, SHELF_DEPTH_RANGE_M);
  const height = drawMm(draws, isLow ? LOW_SHELF_HEIGHT_RANGE_M : SHELF_HEIGHT_RANGE_M);
  const side = drawMm(draws, SHELF_SIDE_RANGE_M);
  const top = drawMm(draws, SHELF_TOP_RANGE_M);
  const plinth = drawMm(draws, SHELF_PLINTH_RANGE_M);
  const hasBack = variant !== "open-frame";
  const innerX = span(-half(width) + side, half(width) - side);
  const boardZ = span(-half(depth) + (hasBack ? SHELF_BACK_M : 0), half(depth) - SHELF_BOARD_RECESS_M);
  const boxes: FurnitureBox[] = [
    box("panel", 0, span(-half(width), -half(width) + side), span(0, height - top), centered(depth)),
    box("panel", 0, span(half(width) - side, half(width)), span(0, height - top), centered(depth)),
    box("top", 0, centered(width), span(height - top, height), centered(depth)),
    box("base", 0, innerX, span(0, plinth), span(-half(depth), half(depth) - PLINTH_RECESS_M)),
    box("shelf-board", 0, innerX, span(plinth, plinth + side), boardZ),
  ];
  const compartments = SHELF_COMPARTMENTS[variant];
  const inside = span(plinth + side, height - top);
  const step = (inside.to - inside.from) / compartments;
  for (let index = 1; index < compartments; index += 1) {
    const level = inside.from + index * step;
    boxes.push(box("shelf-board", 0, innerX, span(level - half(side), level + half(side)), boardZ));
  }
  if (hasBack) boxes.push(box("back", 0, innerX, span(plinth, height - top), span(-half(depth), -half(depth) + SHELF_BACK_M)));
  if (isLow) boxes.push(box("panel", 0, centered(side), inside, boardZ));
  return { boxes, materials: [woodMaterial(draws, "木")], parts: { ...NO_PARTS, topThicknessM: top } };
}

function buildChest(variant: VariantByKind["chest"], draws: SeededDraws): ShapeResult {
  const width = drawMm(draws, CHEST_WIDTH_RANGE_M);
  const depth = drawMm(draws, CHEST_DEPTH_RANGE_M);
  const height = drawMm(draws, variant === "four-drawers" ? TALL_CHEST_HEIGHT_RANGE_M : CHEST_HEIGHT_RANGE_M);
  const legHeight = drawMm(draws, CHEST_LEG_HEIGHT_RANGE_M);
  const leg = drawMm(draws, CHEST_LEG_RANGE_M);
  const top = drawMm(draws, CHEST_TOP_RANGE_M);
  const overhang = drawMm(draws, CHEST_OVERHANG_RANGE_M);
  const legInset = overhang + CHEST_LEG_INSET_M;
  const frontZ = span(half(depth) - overhang - DRAWER_FRONT_M, half(depth) - overhang);
  const bodyX = span(-half(width) + overhang, half(width) - overhang);
  const [rowCount, columnCount] = CHEST_DRAWERS[variant];
  const rows = splitSpan(span(legHeight + DRAWER_GAP_M, height - top - DRAWER_GAP_M), rowCount, DRAWER_GAP_M);
  const columns = splitSpan(span(bodyX.from + DRAWER_GAP_M, bodyX.to - DRAWER_GAP_M), columnCount, DRAWER_GAP_M);
  const drawers = rows.flatMap((row) => columns.map((column) => box("drawer", 1, column, row, frontZ)));
  const boxes: FurnitureBox[] = [
    ...cornerLegs(0, half(width) - legInset, half(depth) - legInset, leg, legHeight),
    box("base", 0, bodyX, span(legHeight, height - top), span(-half(depth) + overhang, frontZ.from)),
    box("top", 0, centered(width), span(height - top, height), centered(depth)),
    ...drawers,
  ];
  const materials = [woodMaterial(draws, "本体の木"), woodMaterial(draws, "引き出しの木")];
  return { boxes, materials, parts: { ...NO_PARTS, topThicknessM: top, legThicknessM: leg } };
}

function buildLamp(variant: VariantByKind["lamp"], draws: SeededDraws): ShapeResult {
  const sizes = LAMP_SIZES[variant];
  const height = drawMm(draws, sizes.height);
  const base = drawMm(draws, sizes.base);
  const baseThickness = drawMm(draws, sizes.baseThickness);
  const pole = drawMm(draws, sizes.pole);
  const shade = drawMm(draws, sizes.shade);
  const shadeHeight = drawMm(draws, sizes.shadeHeight);
  const boxes: FurnitureBox[] = [
    box("base", 0, centered(base), span(0, baseThickness), centered(base)),
    box("pole", 0, centered(pole), span(baseThickness, height - half(shadeHeight)), centered(pole)),
    box("shade", 1, centered(shade), span(height - shadeHeight, height), centered(shade)),
  ];
  return { boxes, materials: [metalMaterial(draws, "金属"), shadeMaterial(draws, "笠")], parts: { ...NO_PARTS, legThicknessM: pole } };
}

function buildRug(variant: VariantByKind["rug"], draws: SeededDraws): ShapeResult {
  const width = drawMm(draws, RUG_WIDTH_RANGE_M);
  const depth = drawMm(draws, RUG_DEPTH_RANGE_M);
  const thickness = drawMm(draws, RUG_THICKNESS_RANGE_M);
  const material = rugMaterial(draws, "敷物", variant === "striped" ? "stripes" : "checker");
  return { boxes: [box("pile", 0, centered(width), span(0, thickness), centered(depth))], materials: [material], parts: { ...NO_PARTS, topThicknessM: thickness } };
}

export function buildFurnitureShape(entry: FurnitureCatalogEntry, draws: SeededDraws): ShapeResult {
  switch (entry.kind) {
    case "desk":
      return buildDesk(entry.variant, draws);
    case "chair":
      return buildChair(entry.variant, draws);
    case "sofa":
      return buildSofa(entry.variant, draws);
    case "shelf":
      return buildShelf(entry.variant, draws);
    case "chest":
      return buildChest(entry.variant, draws);
    case "bed":
      return buildBed(entry.variant, draws);
    case "lamp":
      return buildLamp(entry.variant, draws);
    case "rug":
      return buildRug(entry.variant, draws);
    default: {
      const unreachable: never = entry;
      throw new Error(`知らない種類 ${JSON.stringify(unreachable)}`);
    }
  }
}
