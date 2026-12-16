// 作り物の部屋 34 個の一覧（Issue #58）。仕様書 8 章の内訳の表を、1 行 1 部屋に写した。
// ここで決めるのは、表が決める条件（内訳・レンズ・間取り図の誤差・辺の間隔・距離・傾き・切り落とし）だけで、
// 部屋の寸法・開口部の位置・カメラの細かい位置は、種から room-generator.ts が決める。
// 種の 58xx は Issue の番号から取った。種は生成器の中で混ぜるので、続き番号でも似た部屋にならない。
import type { CatalogEntry } from "./room-types.ts";

export const ROOM_CATALOG: readonly CatalogEntry[] = [
  // 正面で、開口部の辺が 2 本以上写る 13 個。間隔 0.8m が 7 個・1.6m が 6 個、奥の壁まで 3.3m 以下が 10 個・4.5m が 3 個
  { id: "A01", seed: 5801, category: "frontal-two-edges", lensMm: 16, planErrorCm: 2, edgeSpacingM: 0.8, backWallDistance: "near" },
  { id: "A02", seed: 5802, category: "frontal-two-edges", lensMm: 20, planErrorCm: 5, edgeSpacingM: 1.6, backWallDistance: "near" },
  { id: "A03", seed: 5803, category: "frontal-two-edges", lensMm: 24, planErrorCm: 10, edgeSpacingM: 0.8, backWallDistance: "near" },
  { id: "A04", seed: 5804, category: "frontal-two-edges", lensMm: 16, planErrorCm: 5, edgeSpacingM: 1.6, backWallDistance: "near" },
  { id: "A05", seed: 5805, category: "frontal-two-edges", lensMm: 20, planErrorCm: 10, edgeSpacingM: 0.8, backWallDistance: "near" },
  { id: "A06", seed: 5806, category: "frontal-two-edges", lensMm: 24, planErrorCm: 2, edgeSpacingM: 1.6, backWallDistance: "near" },
  { id: "A07", seed: 5807, category: "frontal-two-edges", lensMm: 16, planErrorCm: 10, edgeSpacingM: 0.8, backWallDistance: "near" },
  { id: "A08", seed: 5808, category: "frontal-two-edges", lensMm: 20, planErrorCm: 2, edgeSpacingM: 1.6, backWallDistance: "near" },
  { id: "A09", seed: 5809, category: "frontal-two-edges", lensMm: 24, planErrorCm: 5, edgeSpacingM: 0.8, backWallDistance: "near" },
  { id: "A10", seed: 5810, category: "frontal-two-edges", lensMm: 16, planErrorCm: 2, edgeSpacingM: 1.6, backWallDistance: "near" },
  { id: "A11", seed: 5811, category: "frontal-two-edges", lensMm: 20, planErrorCm: 5, edgeSpacingM: 0.8, backWallDistance: "far" },
  { id: "A12", seed: 5812, category: "frontal-two-edges", lensMm: 24, planErrorCm: 10, edgeSpacingM: 1.6, backWallDistance: "far" },
  { id: "A13", seed: 5813, category: "frontal-two-edges", lensMm: 16, planErrorCm: 10, edgeSpacingM: 0.8, backWallDistance: "far" },
  // 斜め（左右の向きが 5 度以上）の 8 個。3 個は上下にも 5 度傾ける
  { id: "B01", seed: 5814, category: "oblique", lensMm: 16, planErrorCm: 2, tilt: "level" },
  { id: "B02", seed: 5815, category: "oblique", lensMm: 20, planErrorCm: 5, tilt: "down-5" },
  { id: "B03", seed: 5816, category: "oblique", lensMm: 24, planErrorCm: 10, tilt: "level" },
  { id: "B04", seed: 5817, category: "oblique", lensMm: 16, planErrorCm: 5, tilt: "level" },
  { id: "B05", seed: 5818, category: "oblique", lensMm: 20, planErrorCm: 10, tilt: "up-5" },
  { id: "B06", seed: 5819, category: "oblique", lensMm: 24, planErrorCm: 2, tilt: "level" },
  { id: "B07", seed: 5820, category: "oblique", lensMm: 24, planErrorCm: 10, tilt: "down-5" },
  { id: "B08", seed: 5821, category: "oblique", lensMm: 20, planErrorCm: 2, tilt: "level" },
  // 正面で、開口部の辺が 1 本以下の 5 個。1 本が 3 個、0 本が 2 個
  { id: "C01", seed: 5822, category: "frontal-few-edges", lensMm: 20, planErrorCm: 2, visibleEdgeCount: 1 },
  { id: "C02", seed: 5823, category: "frontal-few-edges", lensMm: 24, planErrorCm: 5, visibleEdgeCount: 1 },
  { id: "C03", seed: 5824, category: "frontal-few-edges", lensMm: 16, planErrorCm: 10, visibleEdgeCount: 1 },
  { id: "C04", seed: 5825, category: "frontal-few-edges", lensMm: 20, planErrorCm: 5, visibleEdgeCount: 0 },
  { id: "C05", seed: 5826, category: "frontal-few-edges", lensMm: 24, planErrorCm: 10, visibleEdgeCount: 0 },
  // 片側だけを切り落とした 3 個。切った割合は元の写真の幅の 10・15・20% で、中心は元の幅の 5・7.5・10% ずれる
  // （幅 1,280px にそろえた後の写真では、71・113・160px のずれ）
  { id: "D01", seed: 5827, category: "cropped-one-side", lensMm: 16, planErrorCm: 5, cropSide: "left", cropFraction: 0.1 },
  { id: "D02", seed: 5828, category: "cropped-one-side", lensMm: 20, planErrorCm: 10, cropSide: "right", cropFraction: 0.2 },
  { id: "D03", seed: 5829, category: "cropped-one-side", lensMm: 24, planErrorCm: 2, cropSide: "left", cropFraction: 0.15 },
  // 正方形に近い 5 個（奥行きは幅の 0.96〜1.04 倍）
  { id: "E01", seed: 5830, category: "near-square", lensMm: 16, planErrorCm: 5 },
  { id: "E02", seed: 5831, category: "near-square", lensMm: 20, planErrorCm: 10 },
  { id: "E03", seed: 5832, category: "near-square", lensMm: 24, planErrorCm: 2 },
  { id: "E04", seed: 5833, category: "near-square", lensMm: 16, planErrorCm: 10 },
  { id: "E05", seed: 5834, category: "near-square", lensMm: 20, planErrorCm: 2 },
];
