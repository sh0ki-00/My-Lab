// 作り物の家具 21 個の一覧（Issue #59）。仕様書 8 章の内訳（机 3・椅子 3・ソファ 3・棚 3・たんす 3・ベッド 2・照明 2・敷物 2）を、
// 1 行 1 個に写した。ここで決めるのは、種類・使う立体（目録の id）・写真の条件・種だけ。
// 2026-12-16 の依頼者の指示で、形は Poly Haven の CC0 の立体 19 個と、CC0 の布の模様を貼った自作の板の敷物 2 個に替えた（Q-008）。
// 許諾・作者・元のページは目録（tests/fixtures/cc0-furniture-manifest.json）にあり、正解を作るときに目録から写す。
import type { FurnitureCatalogEntry } from "./furniture-types.ts";

// 種の 59xx は Issue の番号から取った。部屋の種（5801〜5834、58000〜58999）と重ならない
const FIRST_SEED = 5901;

type CatalogRow = Omit<FurnitureCatalogEntry, "seed">;

// 写真の条件は、白い背景・足した影・望遠を 7 個ずつにし、3 個ある種類には 3 つとも入れる
const ROWS: readonly CatalogRow[] = [
  { id: "F01", kind: "desk", assetId: "SchoolDesk_01", condition: "white-background" },
  { id: "F02", kind: "desk", assetId: "metal_office_desk", condition: "drop-shadow" },
  { id: "F03", kind: "desk", assetId: "round_wooden_table_01", condition: "telephoto" },
  { id: "F04", kind: "chair", assetId: "SchoolChair_01", condition: "drop-shadow" },
  { id: "F05", kind: "chair", assetId: "plastic_monobloc_chair_01", condition: "telephoto" },
  { id: "F06", kind: "chair", assetId: "GreenChair_01", condition: "white-background" },
  { id: "F07", kind: "sofa", assetId: "Sofa_01", condition: "telephoto" },
  { id: "F08", kind: "sofa", assetId: "sofa_02", condition: "white-background" },
  { id: "F09", kind: "sofa", assetId: "sofa_03", condition: "drop-shadow" },
  { id: "F10", kind: "shelf", assetId: "wooden_display_shelves_01", condition: "white-background" },
  { id: "F11", kind: "shelf", assetId: "wooden_bookshelf_worn", condition: "drop-shadow" },
  { id: "F12", kind: "shelf", assetId: "painted_wooden_shelves", condition: "telephoto" },
  { id: "F13", kind: "chest", assetId: "GothicCommode_01", condition: "drop-shadow" },
  { id: "F14", kind: "chest", assetId: "ClassicNightstand_01", condition: "telephoto" },
  { id: "F15", kind: "chest", assetId: "vintage_wooden_drawer_01", condition: "white-background" },
  { id: "F16", kind: "bed", assetId: "GothicBed_01", condition: "drop-shadow" },
  { id: "F17", kind: "bed", assetId: "vintage_day_bed", condition: "telephoto" },
  { id: "F18", kind: "lamp", assetId: "modern_ceiling_lamp_01", condition: "white-background" },
  { id: "F19", kind: "lamp", assetId: "industrial_pipe_lamp", condition: "telephoto" },
  { id: "F20", kind: "rug", assetId: "dirty_carpet", condition: "white-background" },
  { id: "F21", kind: "rug", assetId: "floral_jacquard", condition: "drop-shadow" },
];

export const FURNITURE_CATALOG: readonly FurnitureCatalogEntry[] = ROWS.map((row, index) => ({ ...row, seed: FIRST_SEED + index }));
