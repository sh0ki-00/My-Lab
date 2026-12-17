// 作り物の家具の正解の欠けを数える（Issue #59 の条件 2）。正解は JSON から読んだ unknown として受け、項目ごとに形を確かめる。
// 返すのは欠けた項目の道筋（views[3].silhouette のような書き方）の一覧で、空なら欠けは 0 件。
import { isFields } from "../shared/narrow.ts";
import { BOOLEAN, list, listMissingFields, NUMBER, nullable, object, STRING, type FieldSpec } from "./truth-check.ts";
import type { FurnitureKind, PartKey } from "./furniture-types.ts";

const VIEW_COUNT = 8;

// 種類ごとに要る部品の正解。仕様書 8 章の「部品（天板の厚み・脚の太さ・座面の高さ）」のうち、その種類にある物。
// 照明の「脚の太さ」は支柱（吊る照明はコード）の太さ、敷物の「天板の厚み」は板の厚み、ベッドの「座面の高さ」はマットレスの上の面
export const REQUIRED_PARTS_BY_KIND: Readonly<Record<FurnitureKind, readonly PartKey[]>> = {
  desk: ["topThicknessM", "legThicknessM"],
  chair: ["seatHeightM", "legThicknessM"],
  sofa: ["seatHeightM", "legThicknessM"],
  shelf: ["topThicknessM"],
  chest: ["topThicknessM", "legThicknessM"],
  bed: ["seatHeightM", "legThicknessM"],
  lamp: ["legThicknessM"],
  rug: ["topThicknessM"],
};

const VEC3 = object({ x: NUMBER, y: NUMBER, z: NUMBER });
const SIZE = object({ widthM: NUMBER, depthM: NUMBER, heightM: NUMBER });
const DIRECTIONAL = object({ directionToLight: VEC3, rgb: list(NUMBER), intensity: NUMBER });
const LIGHT = object({
  key: DIRECTIONAL,
  fill: DIRECTIONAL,
  ambient: object({ skyRgb: list(NUMBER), groundRgb: list(NUMBER), intensity: NUMBER }),
});

// 正解の 4 つ（寸法・輪郭・凹凸・光沢）と、描くのに要る物（立体の要約・光・背景・カメラ）
const FURNITURE_TRUTH_SPEC: FieldSpec = object({
  id: STRING,
  seed: NUMBER,
  kind: STRING,
  assetId: STRING,
  condition: STRING,
  license: object({ spdx: STRING, origin: STRING, source: STRING, authors: list(STRING) }),
  size: SIZE,
  labelledSize: SIZE,
  parts: object({ topThicknessM: nullable(NUMBER), legThicknessM: nullable(NUMBER), seatHeightM: nullable(NUMBER) }),
  partMeasurements: list(
    object({
      part: STRING,
      heightMm: list(NUMBER),
      xMm: list(NUMBER),
      zMm: list(NUMBER),
      valueM: NUMBER,
      samples: NUMBER,
      minM: NUMBER,
      maxM: NUMBER,
    }),
  ),
  hasPattern: BOOLEAN,
  baseColorVariation: object({ meanRgb: list(NUMBER), medianDeltaE2000: NUMBER, samples: NUMBER }),
  model: object({ triangles: NUMBER, primitives: NUMBER, materials: NUMBER, textures: NUMBER, boundsMin: VEC3, boundsMax: VEC3 }),
  materials: list(
    object({
      name: STRING,
      alphaMode: STRING,
      hasNormalMap: BOOLEAN,
      normalScale: NUMBER,
      meanRoughness: NUMBER,
      meanMetallic: NUMBER,
      highlightHalfAngleDeg: NUMBER,
      meanBaseRgb: list(NUMBER),
      surfaceAreaM2: NUMBER,
    }),
  ),
  lights: object({ photo: LIGHT, alternate: LIGHT }),
  backdrop: object({
    rgb: list(NUMBER),
    shadow: nullable(object({ strength: NUMBER, softnessM: NUMBER })),
  }),
  views: list(
    object({
      index: NUMBER,
      camera: object({
        yawDeg: NUMBER,
        pitchDeg: NUMBER,
        lensMm: NUMBER,
        focalPx: NUMBER,
        position: VEC3,
        target: VEC3,
        principalPointPx: object({ x: NUMBER, y: NUMBER }),
        imageWidthPx: NUMBER,
        imageHeightPx: NUMBER,
      }),
      silhouette: object({
        areaPx: NUMBER,
        boundsPx: object({ left: NUMBER, top: NUMBER, right: NUMBER, bottom: NUMBER }),
        runs: list(list(NUMBER)),
      }),
    }),
  ),
});

const isKind = (value: unknown): value is FurnitureKind => typeof value === "string" && Object.hasOwn(REQUIRED_PARTS_BY_KIND, value);

export function listMissingFurnitureFields(value: unknown): string[] {
  if (!isFields(value)) return ["truth"];
  const missing = listMissingFields(value, FURNITURE_TRUTH_SPEC);
  // 8 方向がそろうこと
  if (Array.isArray(value.views) && value.views.length !== VIEW_COUNT) missing.push(`views（${String(value.views.length)} 方向。8 方向でない）`);
  // 種類に要る部品が null でなく、測った記録（partMeasurements）もあること
  const { kind, parts, partMeasurements } = value;
  if (isKind(kind) && isFields(parts)) {
    const measured = new Set(Array.isArray(partMeasurements) ? partMeasurements.map((item) => (isFields(item) ? item.part : null)) : []);
    for (const key of REQUIRED_PARTS_BY_KIND[kind]) {
      if (parts[key] === null) missing.push(`parts.${key}（${kind} に要る部品）`);
      if (!measured.has(key)) missing.push(`partMeasurements の ${key}（${kind} に要る部品の測り方）`);
    }
  }
  return missing;
}
