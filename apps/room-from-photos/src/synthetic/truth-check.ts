// 正解の欠けを数える（Issue #58 の条件 2）。正解は JSON から読んだ unknown として受け、項目ごとに形を確かめる。
// 返すのは欠けた項目の道筋（camera.position.x のような書き方）の一覧で、空なら欠けは 0 件。
import { isFields, isFiniteNumber } from "../shared/narrow.ts";

export type FieldSpec =
  | { readonly kind: "number" }
  | { readonly kind: "string" }
  | { readonly kind: "boolean" }
  | { readonly kind: "object"; readonly fields: Readonly<Record<string, FieldSpec>> }
  // 1 件以上の並び。開口部と写る点は、どの部屋にも必ずある
  | { readonly kind: "list"; readonly item: FieldSpec }
  | { readonly kind: "nullable"; readonly inner: FieldSpec };

// 項目の型を組む道具。作り物の家具の正解（furniture-truth-check.ts）でも使う
export const NUMBER: FieldSpec = { kind: "number" };
export const STRING: FieldSpec = { kind: "string" };
export const BOOLEAN: FieldSpec = { kind: "boolean" };
export const object = (fields: Readonly<Record<string, FieldSpec>>): FieldSpec => ({ kind: "object", fields });
export const list = (item: FieldSpec): FieldSpec => ({ kind: "list", item });
export const nullable = (inner: FieldSpec): FieldSpec => ({ kind: "nullable", inner });
const VEC3 = object({ x: NUMBER, y: NUMBER, z: NUMBER });

// 正解の 4 つ（寸法・カメラの位置・開口部の位置・間取り図）と、写真の上の正解の点
const TRUTH_SPEC = object({
  id: STRING,
  seed: NUMBER,
  category: STRING,
  room: object({
    widthM: NUMBER,
    depthM: NUMBER,
    heightM: NUMBER,
    openings: list(object({ kind: STRING, wall: STRING, startM: NUMBER, endM: NUMBER, sillM: NUMBER, headM: NUMBER })),
  }),
  camera: object({
    position: VEC3,
    distanceToBackWallM: NUMBER,
    yawDeg: NUMBER,
    pitchDeg: NUMBER,
    lensMm: NUMBER,
    focalPx: NUMBER,
    principalPointPx: object({ x: NUMBER, y: NUMBER }),
    imageWidthPx: NUMBER,
    imageHeightPx: NUMBER,
    crop: { kind: "nullable", inner: object({ side: STRING, fraction: NUMBER }) },
  }),
  floorPlan: object({
    planErrorCm: NUMBER,
    widthM: NUMBER,
    depthM: NUMBER,
    openings: list(object({ kind: STRING, wall: STRING, startM: NUMBER, endM: NUMBER })),
  }),
  imagePoints: list(object({ label: STRING, world: VEC3, xPx: NUMBER, yPx: NUMBER, isInFrame: BOOLEAN })),
});

const joinPath = (parent: string, key: string): string => (parent === "" ? key : `${parent}.${key}`);

function collectMissing(value: unknown, spec: FieldSpec, path: string, missing: string[]): void {
  switch (spec.kind) {
    case "number":
      if (!isFiniteNumber(value)) missing.push(path);
      return;
    case "string":
      if (typeof value !== "string" || value === "") missing.push(path);
      return;
    case "boolean":
      if (typeof value !== "boolean") missing.push(path);
      return;
    case "nullable":
      if (value !== null) collectMissing(value, spec.inner, path, missing);
      return;
    case "list":
      if (!Array.isArray(value) || value.length === 0) {
        missing.push(path);
        return;
      }
      value.forEach((item: unknown, index) => {
        collectMissing(item, spec.item, `${path}[${String(index)}]`, missing);
      });
      return;
    case "object":
      if (!isFields(value)) {
        missing.push(path);
        return;
      }
      for (const [key, fieldSpec] of Object.entries(spec.fields)) collectMissing(value[key], fieldSpec, joinPath(path, key), missing);
      return;
    default: {
      const unreachable: never = spec;
      throw new Error(`知らない項目の型 ${JSON.stringify(unreachable)}`);
    }
  }
}

// 型 spec に照らして、欠けた項目の道筋を返す
export function listMissingFields(value: unknown, spec: FieldSpec): string[] {
  const missing: string[] = [];
  collectMissing(value, spec, "", missing);
  return missing;
}

export function listMissingTruthFields(value: unknown): string[] {
  if (!isFields(value)) return ["truth"];
  const missing: string[] = [];
  collectMissing(value, TRUTH_SPEC, "", missing);
  // 間取り図の開口部は、部屋の開口部と 1 対 1 に並ぶ
  const { room, floorPlan } = value;
  if (isFields(room) && isFields(floorPlan) && Array.isArray(room.openings) && Array.isArray(floorPlan.openings)) {
    if (room.openings.length !== floorPlan.openings.length) missing.push("floorPlan.openings（部屋の開口部と数が違う）");
  }
  return missing;
}
