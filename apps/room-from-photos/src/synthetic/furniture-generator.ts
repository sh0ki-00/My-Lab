// 一覧の 1 行と、読み込んだ本物の CC0 の立体から、作り物の家具の正解（Issue #59）を作る。
// 正解は、寸法（頂点の外接箱）・入れる寸法・部品（目録の切り方で断面を測る）・材質（粗さと照り返しの広さ）・基本色のばらつき・
// 光 2 つ・背景・8 方向のカメラと輪郭（不透明な画素の集まり）。種から引くのは、入れる寸法の誤差・光の向き・影の濃さとぼけの幅だけ。
// 同じ種と同じ立体なら、何度作っても同じ正解と同じ絵になる。
import type { Cc0Asset } from "./cc0/manifest.ts";
import { VIEW_COUNT, viewCamera } from "./furniture-camera.ts";
import { countTextures, countTriangles } from "./furniture-model.ts";
import { measurePart } from "./furniture-parts.ts";
import { renderMask, silhouetteFromMask } from "./furniture-render.ts";
import { groundShadowFor, visibleGroundShadowBounds } from "./furniture-shadow.ts";
import { baseColorVariation, materialTruths, sampleSurface } from "./furniture-surface.ts";
import { REQUIRED_PARTS_BY_KIND } from "./furniture-truth-check.ts";
import { createSeededDraws, type SeededDraws } from "./seeded-draws.ts";
import type {
  Backdrop,
  Bounds,
  DirectionalLight,
  FurnitureCatalogEntry,
  FurnitureLicense,
  FurnitureLight,
  FurnitureScene,
  FurnitureTruth,
  ModelSummary,
  PartMeasurement,
  PartsTruth,
  RenderModel,
  SizeTruth,
  ViewTruth,
} from "./furniture-types.ts";
import type { Rgb } from "./render-photo.ts";
import type { Vec3 } from "./room-types.ts";

// 入れる寸法の誤差。仕様書 8 章の「1cm までの誤差」。1mm に丸めると最大 0.5mm ずれるので、足す誤差は ±9.5mm にし、丸めた後も 1cm 以内に収める
const LABEL_ERROR_RANGE_M = [-0.0095, 0.0095] as const;
const MM_PER_M = 1000;
const RAD_PER_DEG = Math.PI / 180;
const ROUND_DIGITS = 1e6;
// 模様のある物の基準。基本色の平均の色からの ΔE2000 の中央値が、仕様書 8 章の「写った側」の色の差の線 5 以上の物
export const PATTERN_DELTA_E2000 = 5;

// 写真の光: 主光は左前の上から白、補助光は右前の低い所から弱く、環境光は上が白、下は白い床の照り返し
const PHOTO_KEY_AZIMUTH_DEG = [30, 60] as const;
const PHOTO_KEY_ELEVATION_DEG = [40, 60] as const;
const PHOTO_KEY: Omit<DirectionalLight, "directionToLight"> = { rgb: [1, 1, 1], intensity: 2.4 };
const PHOTO_FILL_AZIMUTH_DEG = 60;
const PHOTO_FILL_ELEVATION_DEG = 20;
const PHOTO_FILL: Omit<DirectionalLight, "directionToLight"> = { rgb: [1, 1, 1], intensity: 0.45 };
const PHOTO_AMBIENT: FurnitureLight["ambient"] = { skyRgb: [1, 1, 1], groundRgb: [0.8, 0.8, 0.8], intensity: 0.55 };
// 入れ替える光: 主光は右後ろの低い所から暖かい色、補助光は左前から青みの色
const ALTERNATE_KEY_AZIMUTH_DEG = [120, 160] as const;
const ALTERNATE_KEY_ELEVATION_DEG = [25, 40] as const;
const ALTERNATE_KEY: Omit<DirectionalLight, "directionToLight"> = { rgb: [1, 0.86, 0.72], intensity: 2.4 };
const ALTERNATE_FILL_AZIMUTH_DEG = 40;
const ALTERNATE_FILL_ELEVATION_DEG = 30;
const ALTERNATE_FILL: Omit<DirectionalLight, "directionToLight"> = { rgb: [0.85, 0.92, 1], intensity: 0.35 };
const ALTERNATE_AMBIENT: FurnitureLight["ambient"] = { skyRgb: [1, 0.95, 0.9], groundRgb: [0.75, 0.72, 0.7], intensity: 0.45 };

// 背景は 3 条件とも白。足した影は、濃さと、ぼけの幅（m）
const WHITE_RGB: Rgb = [255, 255, 255];
const SHADOW_STRENGTH_RANGE = [0.4, 0.55] as const;
const SHADOW_SOFTNESS_RANGE_M = [0.05, 0.1] as const;
// 枠に入れる影の濃さの下限（白を 1 とした線形の値で、白から暗くなる割合）。sRGB の 255 から 1 段下がる手前の値
const VISIBLE_DARKENING = 1 / 255;

const round6 = (value: number): number => Math.round(value * ROUND_DIGITS) / ROUND_DIGITS;
// 入れる寸法は 1mm より小さくしない。敷物の厚み（8〜10mm）に 9.5mm までの誤差を足すと、0 や負になりうるため
const MIN_LABEL_M = 0.001;
const toMm = (meters: number): number => Math.max(MIN_LABEL_M, Math.round(meters * MM_PER_M) / MM_PER_M);

function sizeOfModel(model: RenderModel): SizeTruth {
  const { min, max } = model.bounds;
  return { widthM: max.x - min.x, depthM: max.z - min.z, heightM: max.y - min.y };
}

// 入れる寸法: 正解に 9.5mm までの誤差を足し、1mm に丸める（商品の表示の寸法に当たる）。丸めた後の誤差は 1cm 以内。下限は 1mm
function labelSize(size: SizeTruth, draws: SeededDraws): SizeTruth {
  return {
    widthM: toMm(size.widthM + draws.uniform(...LABEL_ERROR_RANGE_M)),
    depthM: toMm(size.depthM + draws.uniform(...LABEL_ERROR_RANGE_M)),
    heightM: toMm(size.heightM + draws.uniform(...LABEL_ERROR_RANGE_M)),
  };
}

// 方位は正面（+Z）から測り、side が -1 なら左（-X）、1 なら右（+X）へ回す。長さ 1 にして返す
function direction(side: -1 | 1, azimuthDeg: number, elevationDeg: number): Vec3 {
  const azimuth = azimuthDeg * RAD_PER_DEG;
  const elevation = elevationDeg * RAD_PER_DEG;
  const raw = { x: side * Math.sin(azimuth) * Math.cos(elevation), y: Math.sin(elevation), z: Math.cos(azimuth) * Math.cos(elevation) };
  const length = Math.hypot(raw.x, raw.y, raw.z);
  return { x: round6(raw.x / length), y: round6(raw.y / length), z: round6(raw.z / length) };
}

function drawLights(draws: SeededDraws): FurnitureScene["lights"] {
  const photoKey = direction(-1, round6(draws.uniform(...PHOTO_KEY_AZIMUTH_DEG)), round6(draws.uniform(...PHOTO_KEY_ELEVATION_DEG)));
  const alternateKey = direction(1, round6(draws.uniform(...ALTERNATE_KEY_AZIMUTH_DEG)), round6(draws.uniform(...ALTERNATE_KEY_ELEVATION_DEG)));
  return {
    photo: {
      key: { ...PHOTO_KEY, directionToLight: photoKey },
      fill: { ...PHOTO_FILL, directionToLight: direction(1, PHOTO_FILL_AZIMUTH_DEG, PHOTO_FILL_ELEVATION_DEG) },
      ambient: PHOTO_AMBIENT,
    },
    alternate: {
      key: { ...ALTERNATE_KEY, directionToLight: alternateKey },
      fill: { ...ALTERNATE_FILL, directionToLight: direction(-1, ALTERNATE_FILL_AZIMUTH_DEG, ALTERNATE_FILL_ELEVATION_DEG) },
      ambient: ALTERNATE_AMBIENT,
    },
  };
}

function drawBackdrop(entry: FurnitureCatalogEntry, draws: SeededDraws): Backdrop {
  if (entry.condition !== "drop-shadow") return { rgb: WHITE_RGB, shadow: null };
  return { rgb: WHITE_RGB, shadow: { strength: round6(draws.uniform(...SHADOW_STRENGTH_RANGE)), softnessM: round6(draws.uniform(...SHADOW_SOFTNESS_RANGE_M)) } };
}

// 写真の光の足した影が見える範囲。影の無い条件では空。
// 入れ替える光（右後ろの低い所）の影は長く、枠に入れると家具が小さくなりすぎるので入れない（入れ替えの絵では枠で切れることがある）
function shadowFrames(model: RenderModel, lights: FurnitureScene["lights"], backdrop: Backdrop): Bounds[] {
  const { shadow } = backdrop;
  if (shadow === null) return [];
  const visible = visibleGroundShadowBounds(groundShadowFor(model, lights.photo.key, shadow), shadow.strength, VISIBLE_DARKENING);
  return visible === null ? [] : [visible];
}

// 8 方向のカメラと、それぞれの輪郭の正解。輪郭は色を塗らずに、不透明な画素だけを求めて作る。
// alsoFramed は家具と一緒に枠に入れる箱（足した影の見える範囲）
function buildViews(model: RenderModel, entry: Pick<FurnitureCatalogEntry, "kind" | "condition">, alsoFramed: readonly Bounds[]): ViewTruth[] {
  return Array.from({ length: VIEW_COUNT }, (_, index) => {
    const camera = viewCamera(model.bounds, entry.kind, entry.condition, index, alsoFramed);
    const mask = renderMask({ model }, camera);
    return { index, camera, silhouette: silhouetteFromMask(mask, camera.imageWidthPx, camera.imageHeightPx) };
  });
}

function licenseOf(asset: Cc0Asset): FurnitureLicense {
  return {
    spdx: asset.license,
    origin: asset.shape.kind === "polyhaven-gltf" ? "external" : "self-made-shape-external-texture",
    source: asset.page,
    authors: asset.authors.map((author) => author.name),
  };
}

// 種類に要る部品を、目録の切り方の指定で測る。指定の無い部品と、測れなかった部品は null
function measureParts(entry: FurnitureCatalogEntry, asset: Cc0Asset, model: RenderModel): { readonly parts: PartsTruth; readonly measurements: PartMeasurement[] } {
  const parts: Record<keyof PartsTruth, number | null> = { topThicknessM: null, legThicknessM: null, seatHeightM: null };
  const measurements: PartMeasurement[] = [];
  for (const key of REQUIRED_PARTS_BY_KIND[entry.kind]) {
    const cut = asset.partCuts.find((candidate) => candidate.part === key);
    const measured = cut === undefined ? null : measurePart(model, cut);
    if (measured === null) continue;
    parts[key] = measured.valueM;
    measurements.push(measured);
  }
  return { parts, measurements };
}

function summary(model: RenderModel): ModelSummary {
  return {
    triangles: countTriangles(model),
    primitives: model.primitives.length,
    materials: model.materials.length,
    textures: countTextures(model),
    boundsMin: model.bounds.min,
    boundsMax: model.bounds.max,
  };
}

export interface BuiltFurniture {
  readonly truth: FurnitureTruth;
  readonly scene: FurnitureScene;
}

export function buildFurniture(entry: FurnitureCatalogEntry, asset: Cc0Asset, model: RenderModel): BuiltFurniture {
  if (asset.id !== entry.assetId || asset.kind !== entry.kind) throw new Error(`${entry.id} の立体は ${entry.assetId}（${entry.kind}）で、${asset.id}（${asset.kind}）ではない`);
  const draws = createSeededDraws(entry.seed);
  const size = sizeOfModel(model);
  const labelledSize = labelSize(size, draws);
  const lights = drawLights(draws);
  const backdrop = drawBackdrop(entry, draws);
  const { parts, measurements } = measureParts(entry, asset, model);
  const samples = sampleSurface(model);
  const variation = baseColorVariation(samples);
  const views = buildViews(model, entry, shadowFrames(model, lights, backdrop));
  const truth: FurnitureTruth = {
    id: entry.id,
    seed: entry.seed,
    kind: entry.kind,
    assetId: entry.assetId,
    condition: entry.condition,
    license: licenseOf(asset),
    size,
    labelledSize,
    parts,
    partMeasurements: measurements,
    hasPattern: variation.medianDeltaE2000 >= PATTERN_DELTA_E2000,
    baseColorVariation: variation,
    model: summary(model),
    materials: materialTruths(model, samples),
    lights,
    backdrop,
    views,
  };
  return { truth, scene: { model, lights, backdrop, views } };
}
