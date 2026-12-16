// 作り物の家具 21 個の一覧（Issue #59）。仕様書 8 章の内訳（机 3・椅子 3・ソファ 3・棚 3・たんす 3・ベッド 2・照明 2・敷物 2）を、
// 1 行 1 個に写した。ここで決めるのは、種類・形の型・写真の条件・許諾だけで、寸法と色と模様は種から furniture-generator.ts が決める。
// 21 個とも、このリポジトリの式（furniture-shapes.ts と furniture-materials.ts）で作った物で、許諾は CC0 にする。
// 外の配布元から取った立体は 0 個。決めた理由は tmp/flow/room-impl/59/plan.md の「Q-008 の決め方」にある。
import type { FurnitureCatalogEntry, FurnitureLicense } from "./furniture-types.ts";

// 種の 59xx は Issue の番号から取った。部屋の種（5801〜5834、58000〜58999）と重ならない
const FIRST_SEED = 5901;

export const SELF_MADE_LICENSE: FurnitureLicense = {
  spdx: "CC0-1.0",
  origin: "self-made",
  source: "apps/room-from-photos/src/synthetic/furniture-shapes.ts（このリポジトリの式）",
};

// 種類と形の型の組を保つため、和の型の 1 つずつから種と許諾を外す
type WithoutSeed<T> = T extends unknown ? Omit<T, "seed" | "license"> : never;
type CatalogRow = WithoutSeed<FurnitureCatalogEntry>;

// 写真の条件は、白い背景・足した影・望遠を 7 個ずつにし、3 個ある種類には 3 つとも入れる
const ROWS: readonly CatalogRow[] = [
  { id: "F01", kind: "desk", variant: "four-legs", condition: "white-background" },
  { id: "F02", kind: "desk", variant: "side-panels", condition: "drop-shadow" },
  { id: "F03", kind: "desk", variant: "pedestal", condition: "telephoto" },
  { id: "F04", kind: "chair", variant: "side-chair", condition: "drop-shadow" },
  { id: "F05", kind: "chair", variant: "slat-back", condition: "telephoto" },
  { id: "F06", kind: "chair", variant: "armchair", condition: "white-background" },
  { id: "F07", kind: "sofa", variant: "two-seat", condition: "telephoto" },
  { id: "F08", kind: "sofa", variant: "three-seat", condition: "white-background" },
  { id: "F09", kind: "sofa", variant: "high-arms", condition: "drop-shadow" },
  { id: "F10", kind: "shelf", variant: "bookcase", condition: "white-background" },
  { id: "F11", kind: "shelf", variant: "open-frame", condition: "drop-shadow" },
  { id: "F12", kind: "shelf", variant: "low-wide", condition: "telephoto" },
  { id: "F13", kind: "chest", variant: "three-drawers", condition: "drop-shadow" },
  { id: "F14", kind: "chest", variant: "four-drawers", condition: "telephoto" },
  { id: "F15", kind: "chest", variant: "two-by-three", condition: "white-background" },
  { id: "F16", kind: "bed", variant: "headboard", condition: "drop-shadow" },
  { id: "F17", kind: "bed", variant: "low-frame", condition: "telephoto" },
  { id: "F18", kind: "lamp", variant: "floor", condition: "white-background" },
  { id: "F19", kind: "lamp", variant: "table", condition: "telephoto" },
  { id: "F20", kind: "rug", variant: "striped", condition: "white-background" },
  { id: "F21", kind: "rug", variant: "checkered", condition: "drop-shadow" },
];

const withSeedAndLicense = (row: CatalogRow, index: number): FurnitureCatalogEntry => ({
  ...row,
  seed: FIRST_SEED + index,
  license: SELF_MADE_LICENSE,
});

export const FURNITURE_CATALOG: readonly FurnitureCatalogEntry[] = ROWS.map(withSeedAndLicense);
