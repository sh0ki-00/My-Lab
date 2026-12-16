// 一覧の 1 行と種から、作り物の家具の正解（Issue #59）を作る。
// 正解は、形（箱）・寸法・入れる寸法・部品・材料（模様・凹凸・光沢）・光 2 つ・背景・8 方向のカメラと輪郭。
// 値は全部、同じ種の乱数の続きから引くので、同じ種なら何度作っても同じ家具になる。
import { FURNITURE_IMAGE_HEIGHT_PX, FURNITURE_IMAGE_WIDTH_PX, VIEW_COUNT, viewCamera } from "./furniture-camera.ts";
import { renderMask, silhouetteFromMask } from "./furniture-render.ts";
import { drawMm, toMm } from "./furniture-shape-kit.ts";
import { buildFurnitureShape } from "./furniture-shapes.ts";
import { createSeededDraws, type SeededDraws } from "./seeded-draws.ts";
import type {
  Backdrop,
  FurnitureBox,
  FurnitureCatalogEntry,
  FurnitureLight,
  FurnitureMaterial,
  FurnitureScene,
  FurnitureTruth,
  SizeTruth,
  ViewTruth,
} from "./furniture-types.ts";
import type { Rgb } from "./render-photo.ts";

// 入れる寸法の誤差。仕様書 8 章の「1cm までの誤差」
const LABEL_ERROR_RANGE_M = [-0.01, 0.01] as const;
const RAD_PER_DEG = Math.PI / 180;
const ROUND_DIGITS = 1e6;

// 写真の光は左前の上から、入れ替える光は右後ろの低い所から当てる（度）
const PHOTO_AZIMUTH_RANGE_DEG = [30, 60] as const;
const PHOTO_ELEVATION_RANGE_DEG = [40, 60] as const;
const PHOTO_LIGHT_RGB = [1, 1, 1] as const;
const PHOTO_INTENSITY = 0.7;
const PHOTO_AMBIENT = 0.35;
const ALTERNATE_AZIMUTH_RANGE_DEG = [120, 160] as const;
const ALTERNATE_ELEVATION_RANGE_DEG = [25, 40] as const;
const ALTERNATE_LIGHT_RGB = [1, 0.86, 0.72] as const;
const ALTERNATE_INTENSITY = 0.8;
const ALTERNATE_AMBIENT = 0.25;

// 背景は 3 条件とも白。足した影は、濃さ・ぼけの幅（m）・光と反対へのずれ（m）
const WHITE_RGB: Rgb = [255, 255, 255];
const SHADOW_STRENGTH_RANGE = [0.25, 0.35] as const;
const SHADOW_SOFTNESS_RANGE_M = [0.08, 0.15] as const;
const SHADOW_OFFSET_M = 0.05;

const round6 = (value: number): number => Math.round(value * ROUND_DIGITS) / ROUND_DIGITS;

export function sizeOfBoxes(boxes: readonly FurnitureBox[]): SizeTruth {
  const extent = (pick: (box: FurnitureBox) => readonly [number, number]): number =>
    Math.max(...boxes.map((box) => pick(box)[1])) - Math.min(...boxes.map((box) => pick(box)[0]));
  return {
    widthM: extent((box) => [box.min.x, box.max.x]),
    depthM: extent((box) => [box.min.z, box.max.z]),
    heightM: extent((box) => [box.min.y, box.max.y]),
  };
}

// 入れる寸法: 正解に 1cm までの誤差を足し、1mm に丸める（商品の表示の寸法に当たる）
function labelSize(size: SizeTruth, draws: SeededDraws): SizeTruth {
  return {
    widthM: toMm(size.widthM + draws.uniform(...LABEL_ERROR_RANGE_M)),
    depthM: toMm(size.depthM + draws.uniform(...LABEL_ERROR_RANGE_M)),
    heightM: toMm(size.heightM + draws.uniform(...LABEL_ERROR_RANGE_M)),
  };
}

// 方位は正面（+Z）から測り、side が -1 なら左（-X）、1 なら右（+X）へ回す
function directionalLight(
  draws: SeededDraws,
  side: -1 | 1,
  azimuthRange: readonly [number, number],
  elevationRange: readonly [number, number],
): FurnitureLight["directionToLight"] {
  const azimuth = drawMm(draws, azimuthRange) * RAD_PER_DEG;
  const elevation = drawMm(draws, elevationRange) * RAD_PER_DEG;
  return {
    x: round6(side * Math.sin(azimuth) * Math.cos(elevation)),
    y: round6(Math.sin(elevation)),
    z: round6(Math.cos(azimuth) * Math.cos(elevation)),
  };
}

const normalized = (vector: FurnitureLight["directionToLight"]): FurnitureLight["directionToLight"] => {
  const length = Math.hypot(vector.x, vector.y, vector.z);
  return { x: vector.x / length, y: vector.y / length, z: vector.z / length };
};

function drawLights(draws: SeededDraws): FurnitureScene["lights"] {
  return {
    photo: {
      directionToLight: normalized(directionalLight(draws, -1, PHOTO_AZIMUTH_RANGE_DEG, PHOTO_ELEVATION_RANGE_DEG)),
      rgb: PHOTO_LIGHT_RGB,
      intensity: PHOTO_INTENSITY,
      ambient: PHOTO_AMBIENT,
    },
    alternate: {
      directionToLight: normalized(directionalLight(draws, 1, ALTERNATE_AZIMUTH_RANGE_DEG, ALTERNATE_ELEVATION_RANGE_DEG)),
      rgb: ALTERNATE_LIGHT_RGB,
      intensity: ALTERNATE_INTENSITY,
      ambient: ALTERNATE_AMBIENT,
    },
  };
}

function drawBackdrop(entry: FurnitureCatalogEntry, draws: SeededDraws, light: FurnitureLight): Backdrop {
  if (entry.condition !== "drop-shadow") return { rgb: WHITE_RGB, shadow: null };
  const horizontal = Math.hypot(light.directionToLight.x, light.directionToLight.z);
  return {
    rgb: WHITE_RGB,
    shadow: {
      strength: round6(draws.uniform(...SHADOW_STRENGTH_RANGE)),
      softnessM: round6(draws.uniform(...SHADOW_SOFTNESS_RANGE_M)),
      offsetXM: round6((-light.directionToLight.x / horizontal) * SHADOW_OFFSET_M),
      offsetZM: round6((-light.directionToLight.z / horizontal) * SHADOW_OFFSET_M),
    },
  };
}

// 8 方向のカメラと、それぞれの輪郭の正解。輪郭は色を塗らずに、写る画素だけを求めて作る
export function buildViews(scene: Omit<FurnitureScene, "views">, entry: Pick<FurnitureCatalogEntry, "kind" | "condition">): ViewTruth[] {
  return Array.from({ length: VIEW_COUNT }, (_, index) => {
    const camera = viewCamera(scene.boxes, entry.kind, entry.condition, index);
    const mask = renderMask({ ...scene, views: [] }, camera);
    return { index, camera, silhouette: silhouetteFromMask(mask, FURNITURE_IMAGE_WIDTH_PX, FURNITURE_IMAGE_HEIGHT_PX) };
  });
}

const usesPattern = (boxes: readonly FurnitureBox[], materials: readonly FurnitureMaterial[]): boolean =>
  boxes.some((box) => (materials[box.material]?.pattern.kind ?? "none") !== "none");

export function buildFurnitureTruth(entry: FurnitureCatalogEntry): FurnitureTruth {
  const draws = createSeededDraws(entry.seed);
  const { boxes, materials, parts } = buildFurnitureShape(entry, draws);
  const size = sizeOfBoxes(boxes);
  const labelledSize = labelSize(size, draws);
  const lights = drawLights(draws);
  const backdrop = drawBackdrop(entry, draws, lights.photo);
  const scene = { boxes, materials, lights, backdrop };
  return {
    id: entry.id,
    seed: entry.seed,
    kind: entry.kind,
    variant: entry.variant,
    condition: entry.condition,
    license: entry.license,
    size,
    labelledSize,
    parts,
    hasPattern: usesPattern(boxes, materials),
    ...scene,
    views: buildViews(scene, entry),
  };
}
