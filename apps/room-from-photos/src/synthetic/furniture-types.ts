// 作り物の家具（Issue #59）の型。家具の座標は模擬計算（docs/room-from-photos/furniture-check.mjs）と同じにする。
// 床の中央が原点で、X が幅（右が正）、Y が高さ（上が正）、Z が奥行き（家具の正面が正）。長さの単位は m。
import type { Rgb } from "./render-photo.ts";
import type { Photo, Vec3 } from "./room-types.ts";

// 仕様書 8 章の内訳: 机 3・椅子 3・ソファ 3・棚 3・たんす 3・ベッド 2・照明 2・敷物 2
export type FurnitureKind = "desk" | "chair" | "sofa" | "shelf" | "chest" | "bed" | "lamp" | "rug";

// 種類ごとの形の型。同じ種類の中で形を変え、楽な形に偏らないようにする
export interface VariantByKind {
  readonly desk: "four-legs" | "side-panels" | "pedestal";
  readonly chair: "side-chair" | "slat-back" | "armchair";
  readonly sofa: "two-seat" | "three-seat" | "high-arms";
  readonly shelf: "bookcase" | "open-frame" | "low-wide";
  readonly chest: "three-drawers" | "four-drawers" | "two-by-three";
  readonly bed: "headboard" | "low-frame";
  readonly lamp: "floor" | "table";
  readonly rug: "striped" | "checkered";
}

// 仕様書 8 章の、商品の画像に近づける 3 つの条件。1 個の家具の 8 枚は、同じ条件で描く
export type PhotoCondition = "white-background" | "drop-shadow" | "telephoto";

// 許諾。外から取った物は出どころの URL を持つ。このリポジトリの式で作った物は、式のファイルを出どころにする
export interface FurnitureLicense {
  readonly spdx: "CC0-1.0";
  readonly origin: "self-made" | "external";
  readonly source: string;
}

interface CatalogBase {
  readonly id: string;
  readonly seed: number;
  readonly condition: PhotoCondition;
  readonly license: FurnitureLicense;
}

export type FurnitureCatalogEntry = {
  readonly [K in FurnitureKind]: CatalogBase & { readonly kind: K; readonly variant: VariantByKind[K] };
}[FurnitureKind];

// 部品の名前。寸法の正解（天板の厚み・脚の太さ・座面の高さ）を、どの箱から測るかを決める
export type PartName =
  | "top"
  | "leg"
  | "seat"
  | "back"
  | "arm"
  | "panel"
  | "shelf-board"
  | "drawer"
  | "base"
  | "cushion"
  | "mattress"
  | "headboard"
  | "pole"
  | "shade"
  | "pile";

// 家具は向きをそろえた箱の集まり。min と max は箱の対角の 2 点
export interface FurnitureBox {
  readonly part: PartName;
  readonly material: number;
  readonly min: Vec3;
  readonly max: Vec3;
}

// 模様は色の倍率で、1 を中心に contrast の幅で揺れる。周期は m で、面の上の長さで測る
export type PatternKind = "none" | "wood-grain" | "stripes" | "checker" | "weave";
export interface PatternSpec {
  readonly kind: PatternKind;
  readonly periodM: number;
  readonly contrast: number;
  readonly phase: number;
}

// 凹凸は面の向きの揺れ。slope は傾きの正接の最大値で、tiltDeg はそれを度に直した値
export type BumpKind = "none" | "grain" | "weave";
export interface BumpSpec {
  readonly kind: BumpKind;
  readonly periodM: number;
  readonly slope: number;
  readonly tiltDeg: number;
  readonly phase: number;
}

// 光沢は Blinn-Phong の式。照り返しの広さは、強さが半分になる半分の角（度）で持つ
export interface GlossSpec {
  readonly specular: number;
  readonly shininess: number;
  readonly highlightHalfAngleDeg: number;
}

export interface FurnitureMaterial {
  readonly name: string;
  readonly baseRgb: Rgb;
  readonly pattern: PatternSpec;
  readonly bump: BumpSpec;
  readonly gloss: GlossSpec;
}

// 光は家具の座標に固定した平行な光。directionToLight は家具から光へ向かう長さ 1 の向き
export interface FurnitureLight {
  readonly directionToLight: Vec3;
  readonly rgb: readonly [number, number, number];
  readonly intensity: number;
  readonly ambient: number;
}

export interface SizeTruth {
  readonly widthM: number;
  readonly depthM: number;
  readonly heightM: number;
}

// 部品の正解。種類に無い部品は null（照明の天板など）。どの種類にどれがあるかは furniture-truth-check.ts の表
export interface PartsTruth {
  readonly topThicknessM: number | null;
  readonly legThicknessM: number | null;
  readonly seatHeightM: number | null;
}

// 足した影。床の上の、家具の足もとの長方形から離れるほど薄くなる
export interface ShadowSpec {
  readonly strength: number;
  readonly softnessM: number;
  readonly offsetXM: number;
  readonly offsetZM: number;
}

export interface Backdrop {
  readonly rgb: Rgb;
  readonly shadow: ShadowSpec | null;
}

export interface FurnitureCamera {
  readonly yawDeg: number;
  readonly pitchDeg: number;
  readonly lensMm: number;
  readonly focalPx: number;
  readonly position: Vec3;
  readonly target: Vec3;
  readonly principalPointPx: { readonly x: number; readonly y: number };
  readonly imageWidthPx: number;
  readonly imageHeightPx: number;
}

// 輪郭の正解。家具の写る画素を、行ごとの区間 [行, 始まり, 終わり（含まない）] で持つ
export interface SilhouetteTruth {
  readonly areaPx: number;
  readonly boundsPx: { readonly left: number; readonly top: number; readonly right: number; readonly bottom: number };
  readonly runs: readonly (readonly [number, number, number])[];
}

export interface ViewTruth {
  readonly index: number;
  readonly camera: FurnitureCamera;
  readonly silhouette: SilhouetteTruth;
}

// 描くのに要る物。本物の家具の正解も、偽物も、この形で描く
export interface FurnitureScene {
  readonly boxes: readonly FurnitureBox[];
  readonly materials: readonly FurnitureMaterial[];
  readonly lights: { readonly photo: FurnitureLight; readonly alternate: FurnitureLight };
  readonly backdrop: Backdrop;
  readonly views: readonly ViewTruth[];
}

export interface FurnitureTruth extends FurnitureScene {
  readonly id: string;
  readonly seed: number;
  readonly kind: FurnitureKind;
  readonly variant: string;
  readonly condition: PhotoCondition;
  readonly license: FurnitureLicense;
  readonly size: SizeTruth;
  readonly labelledSize: SizeTruth;
  readonly parts: PartsTruth;
  readonly hasPattern: boolean;
}

// 描いた結果。mask は家具の写る画素が 1。maps は正解の絵（色・面の向き・材料の番号）で、頼んだときだけ作る
export interface TruthMaps {
  readonly albedo: Uint8Array;
  readonly normals: Float32Array;
  readonly materialIndex: Uint8Array;
}

export interface FurnitureRender {
  readonly photo: Photo;
  readonly mask: Uint8Array;
  readonly maps: TruthMaps | null;
}

// 物差しの確かめの偽物。単色は模様のある家具から、箱は椅子とソファから作る
export type FakeKind = "solid-color" | "image-box";
export interface FakeEntry {
  readonly id: string;
  readonly fakeKind: FakeKind;
  readonly sourceId: string;
}
