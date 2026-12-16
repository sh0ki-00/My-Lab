// Issue #58 の条件 1: 34 個が、仕様書 8 章の内訳の表どおりにある。
// 一覧の札だけでなく、種から作った立体とカメラを投影して、表の条件を数え直す。
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { listVisibleSideEdges } from "../../src/synthetic/camera-view.ts";
import { ROOM_CATALOG } from "../../src/synthetic/room-catalog.ts";
import { buildRoomTruth } from "../../src/synthetic/room-generator.ts";
import type { RoomCategory, RoomTruth } from "../../src/synthetic/room-types.ts";

// 仕様書 8 章の表の値。一覧の側の定数を使わず、ここに書き写して突き合わせる
const SPEC_COUNTS: Readonly<Record<RoomCategory, number>> = {
  "frontal-two-edges": 13,
  oblique: 8,
  "frontal-few-edges": 5,
  "cropped-one-side": 3,
  "near-square": 5,
};
const SPEC_CATEGORIES: readonly RoomCategory[] = ["frontal-two-edges", "oblique", "frontal-few-edges", "cropped-one-side", "near-square"];
const SPEC_TOTAL = 34;
const SPEC_LENSES_MM = [16, 20, 24];
const SPEC_PLAN_ERRORS_CM = [2, 5, 10];
const NEAR_LIMIT_M = 3.3;
const FAR_DISTANCE_M = 4.5;
const OBLIQUE_MIN_DEG = 5;
const PITCHED_DEG = 5;
// 正面と呼ぶ向きの幅。斜めの下限 5 度より十分小さく置く（生成器の決め）
const FRONTAL_MAX_DEG = 2;
const NEAR_SQUARE_MAX_RATIO_GAP = 0.05;
const PHOTO_WIDTH_PX = 1280;
const UNCROPPED_HEIGHT_PX = 960;
const LENGTH_TOLERANCE_M = 1e-9;

const truths: readonly RoomTruth[] = ROOM_CATALOG.map((entry) => buildRoomTruth(entry));
const inCategory = (category: RoomCategory): readonly RoomTruth[] => truths.filter((truth) => truth.category === category);
const sortedUnique = (values: readonly number[]): number[] => [...new Set(values)].sort((a, b) => a - b);
const isFrontal = (truth: RoomTruth): boolean =>
  Math.abs(truth.camera.yawDeg) <= FRONTAL_MAX_DEG && Math.abs(truth.camera.pitchDeg) <= FRONTAL_MAX_DEG;

describe("作り物の部屋 34 個の内訳（Issue #58 の条件 1）", () => {
  it("全部で 34 個あり、ID と種が重ならない", () => {
    assert.equal(ROOM_CATALOG.length, SPEC_TOTAL);
    assert.equal(new Set(ROOM_CATALOG.map((entry) => entry.id)).size, SPEC_TOTAL);
    assert.equal(new Set(ROOM_CATALOG.map((entry) => entry.seed)).size, SPEC_TOTAL);
  });

  it("内訳ごとの個数が、13・8・5・3・5 になる", () => {
    for (const [category, count] of Object.entries(SPEC_COUNTS)) {
      assert.equal(truths.filter((truth) => truth.category === category).length, count, category);
    }
  });

  it("どの内訳にも、レンズ 3 種と間取り図の誤差 3 種が入る", () => {
    for (const category of SPEC_CATEGORIES) {
      const members = inCategory(category);
      assert.deepEqual(sortedUnique(members.map((truth) => truth.camera.lensMm)), SPEC_LENSES_MM, category);
      assert.deepEqual(sortedUnique(members.map((truth) => truth.floorPlan.planErrorCm)), SPEC_PLAN_ERRORS_CM, category);
    }
  });

  it("どのカメラも部屋の中にあり、奥の壁までの距離が位置と一致する", () => {
    for (const { id, room, camera } of truths) {
      const { x, y, z } = camera.position;
      assert.ok(x > 0 && x < room.widthM && y > 0 && y < room.heightM && z < 0 && z > -room.depthM, `${id} のカメラが部屋の外`);
      assert.ok(Math.abs(camera.distanceToBackWallM + z) < LENGTH_TOLERANCE_M, id);
    }
  });
});

describe("作り物の部屋の写る辺の本数と距離（Issue #58 の条件 1）", () => {
  it("正面で辺が 2 本以上の 13 個: 窓の両端が写り、間隔は 0.8m が 7 個と 1.6m が 6 個", () => {
    const members = inCategory("frontal-two-edges");
    const spacings: number[] = [];
    for (const truth of members) {
      assert.ok(isFrontal(truth), `${truth.id} が正面でない`);
      const visible = listVisibleSideEdges(truth);
      assert.ok(visible.length >= 2, `${truth.id} の写る辺は ${String(visible.length)} 本`);
      const windowEdges = visible.filter((edge) => edge.opening.kind === "window");
      assert.equal(windowEdges.length, 2, `${truth.id} の窓の両端が写っていない`);
      const [first, second] = windowEdges;
      assert.ok(first !== undefined && second !== undefined);
      spacings.push(Math.round(Math.abs(first.distanceFromBackWallM - second.distanceFromBackWallM) * 10) / 10);
    }
    assert.equal(spacings.filter((spacing) => spacing === 0.8).length, 7);
    assert.equal(spacings.filter((spacing) => spacing === 1.6).length, 6);
  });

  it("正面で辺が 2 本以上の 13 個: 奥の壁まで 3.3m 以下が 10 個、4.5m が 3 個", () => {
    const distances = inCategory("frontal-two-edges").map((truth) => truth.camera.distanceToBackWallM);
    assert.equal(distances.filter((distance) => distance <= NEAR_LIMIT_M).length, 10);
    assert.equal(distances.filter((distance) => Math.abs(distance - FAR_DISTANCE_M) < LENGTH_TOLERANCE_M).length, 3);
  });

  it("正面で辺が 1 本以下の 5 個: 横の壁の開口部の辺が 1 本以下しか写らず、0 本と 1 本の両方がある", () => {
    const counts = inCategory("frontal-few-edges").map((truth) => {
      assert.ok(isFrontal(truth), `${truth.id} が正面でない`);
      return listVisibleSideEdges(truth).length;
    });
    assert.ok(counts.every((count) => count <= 1), `写る辺の本数 ${counts.join("・")}`);
    assert.deepEqual(sortedUnique(counts), [0, 1]);
  });

});

describe("作り物の部屋の向き・切り落とし・形（Issue #58 の条件 1）", () => {
  it("斜めの 8 個: 左右の向きが 5 度以上で、上下の傾き 5 度を含む", () => {
    const members = inCategory("oblique");
    for (const truth of members) {
      assert.ok(Math.abs(truth.camera.yawDeg) >= OBLIQUE_MIN_DEG, `${truth.id} の向き ${String(truth.camera.yawDeg)} 度`);
    }
    const pitched = members.filter((truth) => Math.abs(Math.abs(truth.camera.pitchDeg) - PITCHED_DEG) < LENGTH_TOLERANCE_M);
    assert.ok(pitched.length >= 1, "上下に 5 度傾いた部屋が無い");
  });

  it("片側だけ切り落とした 3 個: 幅は 1,280px のまま、縦横の比が 4:3 から外れ、中心が片側へずれる", () => {
    for (const truth of inCategory("cropped-one-side")) {
      const { camera } = truth;
      assert.ok(camera.crop !== null, `${truth.id} に切り落としの正解が無い`);
      assert.equal(camera.imageWidthPx, PHOTO_WIDTH_PX);
      assert.ok(camera.imageHeightPx > UNCROPPED_HEIGHT_PX, `${truth.id} の高さ ${String(camera.imageHeightPx)}px`);
      const centerShiftPx = camera.principalPointPx.x - PHOTO_WIDTH_PX / 2;
      const expectedSign = camera.crop.side === "left" ? -1 : 1;
      assert.equal(Math.sign(centerShiftPx), expectedSign, `${truth.id} の中心のずれ ${String(centerShiftPx)}px`);
      assert.ok(isFrontal(truth));
      assert.ok(listVisibleSideEdges(truth).length >= 2, `${truth.id} で窓の辺が写っていない`);
    }
  });

  it("切り落としの 3 個のほかは、1,280×960px で切り落としが無い", () => {
    for (const truth of truths.filter((room) => room.category !== "cropped-one-side")) {
      assert.equal(truth.camera.crop, null);
      assert.equal(truth.camera.imageWidthPx, PHOTO_WIDTH_PX);
      assert.equal(truth.camera.imageHeightPx, UNCROPPED_HEIGHT_PX);
    }
  });

  it("正方形に近い 5 個: 幅と奥行きの差が 5% 以内で、正面から撮る", () => {
    for (const truth of inCategory("near-square")) {
      const ratio = truth.room.widthM / truth.room.depthM;
      assert.ok(Math.abs(ratio - 1) <= NEAR_SQUARE_MAX_RATIO_GAP, `${truth.id} の幅と奥行きの比 ${String(ratio)}`);
      assert.ok(isFrontal(truth));
    }
  });
});
