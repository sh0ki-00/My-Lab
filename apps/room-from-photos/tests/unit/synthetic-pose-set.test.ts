// Issue #58 の条件 4: 間取り図の誤差 2・5・10cm を同じ数ずつ混ぜた 1,000 枚の組がある（立ち位置の正しさを測る用）。
// 1,000 は 3 で割り切れないので、余りの 1 枚を最も厳しい 10cm に回し、334・333・333 にする。
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { listBackCornersInFrame } from "../../src/synthetic/camera-view.ts";
import { buildPoseSampleTruth, listPoseSamples, type PoseSample } from "../../src/synthetic/pose-set.ts";
import { renderRoomPhoto } from "../../src/synthetic/render-photo.ts";
import { ROOM_CATALOG } from "../../src/synthetic/room-catalog.ts";
import { buildRoomTruth } from "../../src/synthetic/room-generator.ts";
import type { PlanErrorCm, RoomTruth } from "../../src/synthetic/room-types.ts";
import { listMissingTruthFields } from "../../src/synthetic/truth-check.ts";

const POSE_SET_SIZE = 1000;
const EXPECTED_COUNTS: Readonly<Record<PlanErrorCm, number>> = { 10: 334, 2: 333, 5: 333 };
const CM_PER_M = 100;
// 誤差の実際の大きさ（二乗平均の平方根）が、名目の値からずれてよい割合
const RMS_TOLERANCE_RATIO = 0.15;
const MIN_BACK_CORNERS_IN_FRAME = 2;

const baseTruths = new Map<string, RoomTruth>(ROOM_CATALOG.map((entry) => [entry.id, buildRoomTruth(entry)]));
const samples: readonly PoseSample[] = listPoseSamples();

const baseOf = (sample: PoseSample): RoomTruth => {
  const base = baseTruths.get(sample.roomId);
  assert.ok(base !== undefined, `一覧に無い部屋 ${sample.roomId}`);
  return base;
};

const sampleTruths: readonly RoomTruth[] = samples.map((sample) => buildPoseSampleTruth(sample, baseOf(sample)));

// 間取り図の長さと、正解の長さの差を全部並べる（m）
const planDeviationsM = (truth: RoomTruth): number[] => {
  const { room, floorPlan } = truth;
  const openingDeviations = room.openings.flatMap((opening, index) => {
    const planned = floorPlan.openings[index];
    assert.ok(planned !== undefined, `${truth.id} の間取り図に開口部 ${String(index)} が無い`);
    return [planned.startM - opening.startM, planned.endM - opening.endM];
  });
  return [floorPlan.widthM - room.widthM, floorPlan.depthM - room.depthM, ...openingDeviations];
};

describe("立ち位置を測る 1,000 枚の組（Issue #58 の条件 4）", () => {
  it("1,000 枚あり、番号と種が重ならない", () => {
    assert.equal(samples.length, POSE_SET_SIZE);
    assert.deepEqual(
      samples.map((sample) => sample.index),
      Array.from({ length: POSE_SET_SIZE }, (_, index) => index),
    );
    assert.equal(new Set(samples.map((sample) => sample.seed)).size, POSE_SET_SIZE);
  });

  it("間取り図の誤差の内訳が、10cm 334 枚・2cm 333 枚・5cm 333 枚", () => {
    const counts = { 2: 0, 5: 0, 10: 0 };
    for (const truth of sampleTruths) counts[truth.floorPlan.planErrorCm] += 1;
    assert.deepEqual(counts, EXPECTED_COUNTS);
    assert.deepEqual(
      sampleTruths.map((truth) => truth.floorPlan.planErrorCm),
      samples.map((sample) => sample.planErrorCm),
    );
  });

  it("同じ 34 個の部屋から作り、どの部屋にも誤差 3 種が混ざる", () => {
    const errorsByRoom = new Map<string, Set<number>>();
    for (const sample of samples) {
      const errors = errorsByRoom.get(sample.roomId) ?? new Set<number>();
      errors.add(sample.planErrorCm);
      errorsByRoom.set(sample.roomId, errors);
    }
    assert.deepEqual([...errorsByRoom.keys()].sort(), ROOM_CATALOG.map((entry) => entry.id).sort());
    for (const [roomId, errors] of errorsByRoom) assert.equal(errors.size, 3, roomId);
  });

  it("誤差の実際の大きさが、内訳ごとに名目の値の ±15% に入る", () => {
    for (const planErrorCm of [2, 5, 10] as const) {
      const deviations = sampleTruths.filter((truth) => truth.floorPlan.planErrorCm === planErrorCm).flatMap(planDeviationsM);
      const rmsCm = CM_PER_M * Math.sqrt(deviations.reduce((sum, value) => sum + value * value, 0) / deviations.length);
      assert.ok(Math.abs(rmsCm / planErrorCm - 1) <= RMS_TOLERANCE_RATIO, `${String(planErrorCm)}cm の組の実際の誤差 ${rmsCm.toFixed(2)}cm`);
    }
  });

});

describe("立ち位置を測る 1,000 枚の 1 枚ずつ（Issue #58 の条件 4）", () => {
  it("1,000 枚とも、正解に欠けが無く、部屋の中に立ち、奥の壁の角が 2 つ以上写る", () => {
    for (const truth of sampleTruths) {
      const reread: unknown = JSON.parse(JSON.stringify(truth));
      assert.deepEqual(listMissingTruthFields(reread), [], truth.id);
      const { x, y, z } = truth.camera.position;
      assert.ok(x > 0 && x < truth.room.widthM && y > 0 && z < 0 && z > -truth.room.depthM, `${truth.id} のカメラが部屋の外`);
      assert.ok(listBackCornersInFrame(truth).length >= MIN_BACK_CORNERS_IN_FRAME, truth.id);
    }
  });

  it("立ち位置は、元の部屋のカメラから動かしてある", () => {
    const moved = samples.filter((sample, index) => {
      const truth = sampleTruths[index];
      assert.ok(truth !== undefined);
      return truth.camera.distanceToBackWallM !== baseOf(sample).camera.distanceToBackWallM;
    });
    assert.equal(moved.length, POSE_SET_SIZE);
  });

  it("描く関数で 1 枚ずつ作れ、同じ組からは同じ写真になる", () => {
    for (const index of [0, POSE_SET_SIZE - 1]) {
      const sample = samples[index];
      assert.ok(sample !== undefined);
      const first = renderRoomPhoto(buildPoseSampleTruth(sample, baseOf(sample)));
      const second = renderRoomPhoto(buildPoseSampleTruth(sample, baseOf(sample)));
      assert.equal(first.widthPx, 1280);
      assert.ok(Buffer.from(first.rgb).equals(Buffer.from(second.rgb)), `組 ${String(index)} の写真が 2 回で違う`);
    }
  });
});
