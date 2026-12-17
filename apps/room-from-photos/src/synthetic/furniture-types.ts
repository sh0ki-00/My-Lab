// 作り物の家具（Issue #59）の型。家具の座標は模擬計算（docs/room-from-photos/furniture-check.mjs）と同じにする。
// 床の中央が原点で、X が幅（右が正）、Y が高さ（上が正）、Z が奥行き（家具の正面が正）。長さの単位は m。
// 2026-12-16 の依頼者の指示で、形は Poly Haven の CC0 の立体（三角形の集まり）に替えた。箱の式の形は使わない。
import type { Rgb } from "./render-photo.ts";
import type { Photo, Vec3 } from "./room-types.ts";
import type { AlphaMode, TextureSampler, TextureTransform } from "./cc0/gltf.ts";

// 仕様書 8 章の内訳: 机 3・椅子 3・ソファ 3・棚 3・たんす 3・ベッド 2・照明 2・敷物 2
export type FurnitureKind = "desk" | "chair" | "sofa" | "shelf" | "chest" | "bed" | "lamp" | "rug";

// 仕様書 8 章の、商品の画像に近づける 3 つの条件。1 個の家具の 8 枚は、同じ条件で描く
export type PhotoCondition = "white-background" | "drop-shadow" | "telephoto";

// 許諾。立体は Poly Haven から取った物（external）。敷物は形をこのリポジトリの式で作り、模様だけを Poly Haven から取った
export type LicenseOrigin = "external" | "self-made-shape-external-texture";
export interface FurnitureLicense {
  readonly spdx: "CC0-1.0";
  readonly origin: LicenseOrigin;
  // 元のページ（https://polyhaven.com/a/<id>）
  readonly source: string;
  readonly authors: readonly string[];
}

// 一覧の 1 行。assetId は目録（tests/fixtures/cc0-furniture-manifest.json）の id
export interface FurnitureCatalogEntry {
  readonly id: string;
  readonly kind: FurnitureKind;
  readonly assetId: string;
  readonly seed: number;
  readonly condition: PhotoCondition;
}

// ---- 描く層が受け取る形（立体・材質・模様） ----

// 模様 1 枚の 1 段。値は 0〜1 の線形の値で、channels 個ずつ行優先に並ぶ
export interface MipLevel {
  readonly widthPx: number;
  readonly heightPx: number;
  readonly data: Float32Array;
}

// 模様 1 枚。色の模様は sRGB から線形に直してから縮小の段（mip）を作る
export interface Texture {
  readonly name: string;
  readonly channels: 1 | 3 | 4;
  readonly levels: readonly MipLevel[];
}

export interface TextureBinding {
  readonly texture: Texture;
  readonly texCoord: number;
  readonly sampler: TextureSampler;
  readonly transform: TextureTransform | null;
}

// 描くための材質。glTF の材質を、模様を読み込んだ形に直した物
export interface RenderMaterial {
  readonly name: string;
  readonly baseColorFactor: readonly [number, number, number, number];
  readonly baseColor: TextureBinding | null;
  readonly metallicFactor: number;
  readonly roughnessFactor: number;
  // 緑が粗さ、青が金属らしさ
  readonly metallicRoughness: TextureBinding | null;
  // 赤が遮蔽。Poly Haven の arm の模様は赤に遮蔽を持つので、occlusionTexture が無くても使う
  readonly occlusion: (TextureBinding & { readonly strength: number }) | null;
  readonly normal: (TextureBinding & { readonly scale: number }) | null;
  // emissiveFactor × emissiveStrength（線形）
  readonly emissive: readonly [number, number, number];
  readonly emissiveTexture: TextureBinding | null;
  readonly alphaMode: AlphaMode;
  readonly alphaCutoff: number;
  readonly doubleSided: boolean;
  // 光で塗り直さない材質（箱の偽物に貼った絵）
  readonly unlit: boolean;
}

// 三角形の集まり 1 つ。家具の座標で、接線は必ず持つ（無ければ UV から作る）
export interface RenderPrimitive {
  readonly name: string;
  readonly positions: Float32Array;
  readonly normals: Float32Array;
  readonly tangents: Float32Array;
  readonly texcoords0: Float32Array | null;
  readonly texcoords1: Float32Array | null;
  readonly indices: Uint32Array;
  readonly material: number;
}

export interface Bounds {
  readonly min: Vec3;
  readonly max: Vec3;
}

export interface RenderModel {
  readonly primitives: readonly RenderPrimitive[];
  readonly materials: readonly RenderMaterial[];
  readonly bounds: Bounds;
}

// ---- 光・背景・カメラ ----

export interface DirectionalLight {
  // 家具から光へ向かう長さ 1 の向き
  readonly directionToLight: Vec3;
  readonly rgb: readonly [number, number, number];
  readonly intensity: number;
}

// 主光（影を落とす）・補助光（影なし）・環境光（上は空、下は床の照り返しの色）
export interface FurnitureLight {
  readonly key: DirectionalLight;
  readonly fill: DirectionalLight;
  readonly ambient: {
    readonly skyRgb: readonly [number, number, number];
    readonly groundRgb: readonly [number, number, number];
    readonly intensity: number;
  };
}

// 足した影。主光の向きで家具を床に写した形を、softnessM の幅でぼかす
export interface ShadowSpec {
  readonly strength: number;
  readonly softnessM: number;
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

// 輪郭の正解。家具の不透明な画素を、行ごとの区間 [行, 始まり, 終わり（含まない）] で持つ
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

// 描くのに要る物。本物の家具も偽物も、この形で描く
export interface FurnitureScene {
  readonly model: RenderModel;
  readonly lights: { readonly photo: FurnitureLight; readonly alternate: FurnitureLight };
  readonly backdrop: Backdrop;
  readonly views: readonly ViewTruth[];
}

// ---- 正解 ----

export interface SizeTruth {
  readonly widthM: number;
  readonly depthM: number;
  readonly heightM: number;
}

// 部品の正解。種類に無い部品は null。どの種類にどれがあるかは furniture-truth-check.ts の表
export interface PartsTruth {
  readonly topThicknessM: number | null;
  readonly legThicknessM: number | null;
  readonly seatHeightM: number | null;
}
export type PartKey = keyof PartsTruth;

// 材質ごとの正解。粗さと金属らしさは、立体の表面で面積の重みを付けて平均した値。
// 照り返しの広さは、GGX の山の高さが半分になる角（度）で、平均の粗さから求める
export interface MaterialTruth {
  readonly name: string;
  readonly alphaMode: AlphaMode;
  readonly hasNormalMap: boolean;
  readonly normalScale: number;
  readonly meanRoughness: number;
  readonly meanMetallic: number;
  readonly highlightHalfAngleDeg: number;
  readonly meanBaseRgb: Rgb;
  readonly surfaceAreaM2: number;
}

// 基本色のばらつき。表面で面積の重みを付けて引いた点の基本色と、その平均の色との色の差（ΔE2000）の中央値
export interface BaseColorVariation {
  readonly meanRgb: Rgb;
  readonly medianDeltaE2000: number;
  readonly samples: number;
}

export interface ModelSummary {
  readonly triangles: number;
  readonly primitives: number;
  readonly materials: number;
  readonly textures: number;
  readonly boundsMin: Vec3;
  readonly boundsMax: Vec3;
}

// 部品の切り方の指定（目録の partCuts）を、測った値と一緒に持つ
export interface PartMeasurement {
  readonly part: PartKey;
  readonly heightMm: readonly [number, number];
  readonly xMm: readonly [number, number];
  readonly zMm: readonly [number, number];
  readonly valueM: number;
  // 値を出すのに使った光線か断面の数と、その値のばらつき（最小と最大）
  readonly samples: number;
  readonly minM: number;
  readonly maxM: number;
}

export interface FurnitureTruth {
  readonly id: string;
  readonly seed: number;
  readonly kind: FurnitureKind;
  readonly assetId: string;
  readonly condition: PhotoCondition;
  readonly license: FurnitureLicense;
  readonly size: SizeTruth;
  readonly labelledSize: SizeTruth;
  readonly parts: PartsTruth;
  readonly partMeasurements: readonly PartMeasurement[];
  readonly hasPattern: boolean;
  readonly baseColorVariation: BaseColorVariation;
  readonly model: ModelSummary;
  readonly materials: readonly MaterialTruth[];
  readonly lights: FurnitureScene["lights"];
  readonly backdrop: Backdrop;
  readonly views: readonly ViewTruth[];
}

// 正解の絵。albedo は基本色（sRGB）、normals は法線の模様を効かせた面の向き、roughness は粗さ、materialIndex は材質の番号
export interface TruthMaps {
  readonly albedo: Uint8Array;
  readonly normals: Float32Array;
  readonly roughness: Float32Array;
  readonly materialIndex: Uint8Array;
}

// 描いた結果。mask は家具の不透明な画素が 1。maps は頼んだときだけ作る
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
