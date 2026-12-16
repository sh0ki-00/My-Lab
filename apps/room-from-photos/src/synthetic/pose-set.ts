// 立ち位置の正しさを測る 1,000 枚の組（Issue #58 の条件 4、仕様書 8 章の「立ち位置の正しさ」）。
// 写真は持たず、部屋・立ち位置・間取り図の誤差の定義として持つ。描くときは render-photo.ts で 1 枚ずつ描く。
import { listBackCornersInFrame } from "./camera-view.ts";
import { ROOM_CATALOG } from "./room-catalog.ts";
import { drawFloorPlan, listImagePoints } from "./room-generator.ts";
import { createSeededDraws } from "./seeded-draws.ts";
import type { CameraTruth, CatalogEntry, PlanErrorCm, RoomTruth } from "./room-types.ts";

export const POSE_SET_SIZE = 1000;
// 1,000 は 3 で割り切れない。余りの 1 枚は、最も厳しい 10cm に回す（10cm 334 枚・2cm 333 枚・5cm 333 枚）。
// 楽な条件の側に余りを置くと、立ち位置の正しさの値がわずかでも良く見える向きに偏るため
const PLAN_ERROR_ORDER: readonly [PlanErrorCm, ...PlanErrorCm[]] = [10, 2, 5];
// 組の種は 58000 から。34 個の部屋の種（5801〜5834）と重ならない
const POSE_SET_FIRST_SEED = 58_000;

// 元の部屋のカメラから動かす幅（m）。左右と前後に ±0.3m、高さに ±0.1m
const LATERAL_JITTER_M = 0.3;
const DEPTH_JITTER_M = 0.3;
const HEIGHT_JITTER_M = 0.1;
// 動かしたあとも、壁から 0.3m 以上離れて立つ
const MIN_CAMERA_TO_WALL_M = 0.3;
const MIN_BACK_CORNERS_IN_FRAME = 2;
const MAX_ATTEMPTS = 1_000;

export interface PoseSample {
  readonly index: number;
  readonly roomId: string;
  readonly planErrorCm: PlanErrorCm;
  readonly seed: number;
}

// 部屋は 34 個を順に回し、誤差は 3 種を順に回す。34 と 3 は互いに素なので、どの部屋にも 3 種の誤差が混ざる
export function listPoseSamples(catalog: readonly CatalogEntry[] = ROOM_CATALOG): PoseSample[] {
  return Array.from({ length: POSE_SET_SIZE }, (_, index) => {
    const room = catalog[index % catalog.length];
    if (room === undefined) throw new Error("部屋の一覧が空");
    return {
      index,
      roomId: room.id,
      planErrorCm: PLAN_ERROR_ORDER[index % PLAN_ERROR_ORDER.length] ?? PLAN_ERROR_ORDER[0],
      seed: POSE_SET_FIRST_SEED + index,
    };
  });
}

function isInsideRoom(base: RoomTruth, camera: CameraTruth): boolean {
  const { x, y } = camera.position;
  const { widthM, depthM, heightM } = base.room;
  const distanceM = camera.distanceToBackWallM;
  return (
    x >= MIN_CAMERA_TO_WALL_M &&
    x <= widthM - MIN_CAMERA_TO_WALL_M &&
    distanceM >= MIN_CAMERA_TO_WALL_M &&
    distanceM <= depthM - MIN_CAMERA_TO_WALL_M &&
    y >= MIN_CAMERA_TO_WALL_M &&
    y <= heightM - MIN_CAMERA_TO_WALL_M
  );
}

// 元の部屋の向きとレンズと切り落としはそのままに、立つ位置だけを動かし、間取り図をこの組の誤差で作り直す
export function buildPoseSampleTruth(sample: PoseSample, base: RoomTruth): RoomTruth {
  if (sample.roomId !== base.id) throw new Error(`組 ${String(sample.index)} の部屋 ${sample.roomId} と、渡された部屋 ${base.id} が違う`);
  const draws = createSeededDraws(sample.seed);
  for (let attempt = 0; attempt < MAX_ATTEMPTS; attempt += 1) {
    const lateralM = draws.uniform(-LATERAL_JITTER_M, LATERAL_JITTER_M);
    const depthM = draws.uniform(-DEPTH_JITTER_M, DEPTH_JITTER_M);
    const heightM = draws.uniform(-HEIGHT_JITTER_M, HEIGHT_JITTER_M);
    const distanceM = base.camera.distanceToBackWallM + depthM;
    const camera: CameraTruth = {
      ...base.camera,
      position: { x: base.camera.position.x + lateralM, y: base.camera.position.y + heightM, z: -distanceM },
      distanceToBackWallM: distanceM,
    };
    if (!isInsideRoom(base, camera)) continue;
    if (listBackCornersInFrame({ room: base.room, camera }).length < MIN_BACK_CORNERS_IN_FRAME) continue;
    return {
      id: `${base.id}-pose-${String(sample.index).padStart(4, "0")}`,
      seed: sample.seed,
      category: base.category,
      room: base.room,
      camera,
      floorPlan: drawFloorPlan(base.room, sample.planErrorCm, draws),
      imagePoints: listImagePoints(base.room, camera),
    };
  }
  throw new Error(`組 ${String(sample.index)} は ${String(MAX_ATTEMPTS)} 回動かしても、奥の壁の角が写らなかった`);
}
