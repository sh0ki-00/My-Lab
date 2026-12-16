// 座る家具（椅子・ソファ・ベッド）の形（Issue #59）。座面の高さの正解は、座面の箱の上の面の高さにする。
import { box, centered, cornerLegs, drawMm, half, NO_PARTS, span, splitSpan, type ShapeResult } from "./furniture-shape-kit.ts";
import { fabricMaterial, paintMaterial, woodMaterial } from "./furniture-materials.ts";
import type { SeededDraws } from "./seeded-draws.ts";
import type { FurnitureBox, VariantByKind } from "./furniture-types.ts";

// 椅子（m）
const CHAIR_WIDTH_RANGE_M = [0.42, 0.52] as const;
const CHAIR_DEPTH_RANGE_M = [0.44, 0.52] as const;
const ARMCHAIR_WIDTH_RANGE_M = [0.56, 0.66] as const;
const ARMCHAIR_DEPTH_RANGE_M = [0.52, 0.6] as const;
const CHAIR_SEAT_HEIGHT_RANGE_M = [0.43, 0.47] as const;
const CHAIR_SEAT_THICKNESS_RANGE_M = [0.03, 0.05] as const;
const ARMCHAIR_CUSHION_RANGE_M = [0.08, 0.12] as const;
const CHAIR_LEG_RANGE_M = [0.03, 0.045] as const;
const CHAIR_BACK_HEIGHT_RANGE_M = [0.8, 0.92] as const;
const ARMCHAIR_BACK_HEIGHT_RANGE_M = [0.75, 0.85] as const;
const CHAIR_RAIL_HEIGHT_RANGE_M = [0.07, 0.11] as const;
const CHAIR_RAIL_DEPTH_M = 0.02;
const CHAIR_MID_RAIL_RISE_M = 0.16;
const SLAT_COUNT = 3;
const SLAT_WIDTH_M = 0.03;
const ARMCHAIR_ARM_RANGE_M = [0.06, 0.09] as const;
const ARMCHAIR_ARM_RISE_M = 0.2;
const ARMCHAIR_BACK_RANGE_M = [0.06, 0.1] as const;
const ARMCHAIR_FRAME_M = 0.05;

// ソファ（m）
const SOFA_WIDTH_RANGES_M: Readonly<Record<VariantByKind["sofa"], readonly [number, number]>> = {
  "two-seat": [1.4, 1.7],
  "three-seat": [1.9, 2.2],
  "high-arms": [1.5, 1.9],
};
const SOFA_CUSHIONS: Readonly<Record<VariantByKind["sofa"], number>> = { "two-seat": 2, "three-seat": 3, "high-arms": 2 };
const SOFA_DEPTH_RANGE_M = [0.8, 0.95] as const;
const SOFA_HEIGHT_RANGE_M = [0.75, 0.9] as const;
const SOFA_SEAT_HEIGHT_RANGE_M = [0.4, 0.45] as const;
const SOFA_LEG_HEIGHT_RANGE_M = [0.08, 0.14] as const;
const SOFA_LEG_RANGE_M = [0.04, 0.06] as const;
const SOFA_ARM_WIDTH_RANGE_M = [0.12, 0.2] as const;
const SOFA_ARM_HEIGHT_RANGE_M = [0.55, 0.65] as const;
const HIGH_ARM_DROP_M = 0.04;
const SOFA_BACK_RANGE_M = [0.18, 0.25] as const;
const SOFA_CUSHION_RANGE_M = [0.12, 0.16] as const;
const SOFA_LEG_INSET_M = 0.03;
const SOFA_CUSHION_GAP_M = 0.006;

// ベッド（m）
const BED_WIDTH_RANGES_M: Readonly<Record<VariantByKind["bed"], readonly [number, number]>> = {
  headboard: [0.97, 1.2],
  "low-frame": [1.4, 1.6],
};
const BED_LENGTH_RANGE_M = [1.95, 2.1] as const;
const BED_LEG_HEIGHT_RANGE_M = [0.1, 0.18] as const;
const BED_LEG_RANGE_M = [0.05, 0.08] as const;
const BED_FRAME_RANGE_M = [0.1, 0.15] as const;
const BED_MATTRESS_RANGE_M = [0.15, 0.25] as const;
const BED_HEADBOARD_THICKNESS_RANGE_M = [0.04, 0.06] as const;
const BED_HEADBOARD_HEIGHT_RANGE_M = [0.85, 1.0] as const;
const LOW_HEADBOARD_RISE_RANGE_M = [0.1, 0.2] as const;
const MATTRESS_INSET_M = 0.02;

export function buildChair(variant: VariantByKind["chair"], draws: SeededDraws): ShapeResult {
  if (variant === "armchair") return buildArmchair(draws);
  const width = drawMm(draws, CHAIR_WIDTH_RANGE_M);
  const depth = drawMm(draws, CHAIR_DEPTH_RANGE_M);
  const seatHeight = drawMm(draws, CHAIR_SEAT_HEIGHT_RANGE_M);
  const seatThickness = drawMm(draws, CHAIR_SEAT_THICKNESS_RANGE_M);
  const leg = drawMm(draws, CHAIR_LEG_RANGE_M);
  const backHeight = drawMm(draws, CHAIR_BACK_HEIGHT_RANGE_M);
  const railHeight = drawMm(draws, CHAIR_RAIL_HEIGHT_RANGE_M);
  // 前の脚は座面の下まで、後ろの脚は背もたれの上まで伸ばす
  const legs = cornerLegs(0, half(width), half(depth), leg, seatHeight - seatThickness).map((one) =>
    one.min.z < 0 ? { ...one, max: { ...one.max, y: backHeight } } : one,
  );
  const railX = span(-half(width) + leg, half(width) - leg);
  const railZ = span(-half(depth), -half(depth) + CHAIR_RAIL_DEPTH_M);
  const boxes: FurnitureBox[] = [...legs, box("seat", 0, centered(width), span(seatHeight - seatThickness, seatHeight), centered(depth))];
  boxes.push(box("back", 0, railX, span(backHeight - railHeight, backHeight), railZ));
  if (variant === "side-chair") {
    const midRail = seatHeight + CHAIR_MID_RAIL_RISE_M;
    boxes.push(box("back", 0, railX, span(midRail, midRail + railHeight), railZ));
  } else {
    const slatCenters = splitSpan(railX, SLAT_COUNT + 1, 0).slice(1).map((part) => part.from);
    for (const center of slatCenters) boxes.push(box("back", 0, span(center - half(SLAT_WIDTH_M), center + half(SLAT_WIDTH_M)), span(seatHeight, backHeight - railHeight), railZ));
  }
  const material = variant === "side-chair" ? paintMaterial(draws, "塗り") : woodMaterial(draws, "木");
  return { boxes, materials: [material], parts: { ...NO_PARTS, seatHeightM: seatHeight, legThicknessM: leg } };
}

// 肘掛け椅子: 木の脚と、布の座面・背もたれ・肘掛け
function buildArmchair(draws: SeededDraws): ShapeResult {
  const width = drawMm(draws, ARMCHAIR_WIDTH_RANGE_M);
  const depth = drawMm(draws, ARMCHAIR_DEPTH_RANGE_M);
  const seatHeight = drawMm(draws, CHAIR_SEAT_HEIGHT_RANGE_M);
  const cushion = drawMm(draws, ARMCHAIR_CUSHION_RANGE_M);
  const leg = drawMm(draws, CHAIR_LEG_RANGE_M);
  const backHeight = drawMm(draws, ARMCHAIR_BACK_HEIGHT_RANGE_M);
  const arm = drawMm(draws, ARMCHAIR_ARM_RANGE_M);
  const back = drawMm(draws, ARMCHAIR_BACK_RANGE_M);
  const frameBottom = seatHeight - cushion - ARMCHAIR_FRAME_M;
  const between = span(-half(width) + arm, half(width) - arm);
  const boxes: FurnitureBox[] = [
    ...cornerLegs(0, half(width), half(depth), leg, frameBottom),
    box("base", 1, centered(width), span(frameBottom, seatHeight - cushion), centered(depth)),
    box("seat", 1, between, span(seatHeight - cushion, seatHeight), span(-half(depth) + back, half(depth))),
    box("arm", 1, span(-half(width), -half(width) + arm), span(frameBottom, seatHeight + ARMCHAIR_ARM_RISE_M), centered(depth)),
    box("arm", 1, span(half(width) - arm, half(width)), span(frameBottom, seatHeight + ARMCHAIR_ARM_RISE_M), centered(depth)),
    box("back", 1, between, span(frameBottom, backHeight), span(-half(depth), -half(depth) + back)),
  ];
  const materials = [woodMaterial(draws, "脚の木"), fabricMaterial(draws, "布")];
  return { boxes, materials, parts: { ...NO_PARTS, seatHeightM: seatHeight, legThicknessM: leg } };
}

export function buildSofa(variant: VariantByKind["sofa"], draws: SeededDraws): ShapeResult {
  const width = drawMm(draws, SOFA_WIDTH_RANGES_M[variant]);
  const depth = drawMm(draws, SOFA_DEPTH_RANGE_M);
  const height = drawMm(draws, SOFA_HEIGHT_RANGE_M);
  const seatHeight = drawMm(draws, SOFA_SEAT_HEIGHT_RANGE_M);
  const legHeight = drawMm(draws, SOFA_LEG_HEIGHT_RANGE_M);
  const leg = drawMm(draws, SOFA_LEG_RANGE_M);
  const arm = drawMm(draws, SOFA_ARM_WIDTH_RANGE_M);
  const armHeight = variant === "high-arms" ? height - HIGH_ARM_DROP_M : drawMm(draws, SOFA_ARM_HEIGHT_RANGE_M);
  const back = drawMm(draws, SOFA_BACK_RANGE_M);
  const cushion = drawMm(draws, SOFA_CUSHION_RANGE_M);
  const between = span(-half(width) + arm, half(width) - arm);
  const seatZ = span(-half(depth) + back, half(depth));
  const cushions = splitSpan(between, SOFA_CUSHIONS[variant], SOFA_CUSHION_GAP_M).map((part) =>
    box("cushion", 0, part, span(seatHeight - cushion, seatHeight), seatZ),
  );
  const boxes: FurnitureBox[] = [
    ...cornerLegs(1, half(width) - SOFA_LEG_INSET_M, half(depth) - SOFA_LEG_INSET_M, leg, legHeight),
    box("base", 0, between, span(legHeight, seatHeight - cushion), seatZ),
    box("arm", 0, span(-half(width), -half(width) + arm), span(legHeight, armHeight), centered(depth)),
    box("arm", 0, span(half(width) - arm, half(width)), span(legHeight, armHeight), centered(depth)),
    box("back", 0, between, span(legHeight, height), span(-half(depth), -half(depth) + back)),
    ...cushions,
  ];
  const materials = [fabricMaterial(draws, "布"), woodMaterial(draws, "脚の木")];
  return { boxes, materials, parts: { ...NO_PARTS, seatHeightM: seatHeight, legThicknessM: leg } };
}

export function buildBed(variant: VariantByKind["bed"], draws: SeededDraws): ShapeResult {
  const width = drawMm(draws, BED_WIDTH_RANGES_M[variant]);
  const length = drawMm(draws, BED_LENGTH_RANGE_M);
  const legHeight = drawMm(draws, BED_LEG_HEIGHT_RANGE_M);
  const leg = drawMm(draws, BED_LEG_RANGE_M);
  const frame = drawMm(draws, BED_FRAME_RANGE_M);
  const mattress = drawMm(draws, BED_MATTRESS_RANGE_M);
  const headboard = drawMm(draws, BED_HEADBOARD_THICKNESS_RANGE_M);
  const mattressTop = legHeight + frame + mattress;
  const headboardTop =
    variant === "headboard" ? drawMm(draws, BED_HEADBOARD_HEIGHT_RANGE_M) : mattressTop + drawMm(draws, LOW_HEADBOARD_RISE_RANGE_M);
  const boxes: FurnitureBox[] = [
    ...cornerLegs(0, half(width), half(length), leg, legHeight),
    box("base", 0, centered(width), span(legHeight, legHeight + frame), span(-half(length) + headboard, half(length))),
    box(
      "mattress",
      1,
      span(-half(width) + MATTRESS_INSET_M, half(width) - MATTRESS_INSET_M),
      span(legHeight + frame, mattressTop),
      span(-half(length) + headboard, half(length) - MATTRESS_INSET_M),
    ),
    box("headboard", 0, centered(width), span(legHeight, headboardTop), span(-half(length), -half(length) + headboard)),
  ];
  const materials = [woodMaterial(draws, "枠の木"), fabricMaterial(draws, "掛け布")];
  return { boxes, materials, parts: { ...NO_PARTS, seatHeightM: mattressTop, legThicknessM: leg } };
}
