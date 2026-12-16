// Issue #58 の条件 2: 全部の部屋に、写真と正解（寸法・カメラの位置・開口部の位置・間取り図）の組がある。
// 正解は JSON の文字にしてから読み直し、外から来た値と同じに unknown で調べる。写真は描いて、正解の点の色を見る。
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { projectPoint } from "../../src/synthetic/camera-view.ts";
import { PHOTO_PALETTE, renderRoomPhoto, type Rgb } from "../../src/synthetic/render-photo.ts";
import { ROOM_CATALOG } from "../../src/synthetic/room-catalog.ts";
import { buildRoomTruth } from "../../src/synthetic/room-generator.ts";
import type { Photo, RoomTruth, Vec3 } from "../../src/synthetic/room-types.ts";
import { listMissingTruthFields } from "../../src/synthetic/truth-check.ts";

const RGB_CHANNELS = 3;
// 奥の壁の色を見る点の高さ。窓の下端（0.8m 以上）より低く、床との境目の線から離れた高さ
const BACK_WALL_PROBE_HEIGHT_M = 0.3;

const truths: readonly RoomTruth[] = ROOM_CATALOG.map((entry) => buildRoomTruth(entry));

const colorAt = (photo: Photo, xPx: number, yPx: number): Rgb => {
  const offset = (Math.floor(yPx) * photo.widthPx + Math.floor(xPx)) * RGB_CHANNELS;
  return [photo.rgb[offset] ?? -1, photo.rgb[offset + 1] ?? -1, photo.rgb[offset + 2] ?? -1];
};

const isInPhoto = (photo: Photo, xPx: number, yPx: number): boolean =>
  xPx >= 0 && yPx >= 0 && xPx < photo.widthPx && yPx < photo.heightPx;

describe("写真と正解の組（Issue #58 の条件 2）", () => {
  it("34 個の正解を JSON から読み直すと、欠けた項目が 0 件", () => {
    assert.equal(truths.length, 34);
    const missing = truths.flatMap((truth) => {
      const reread: unknown = JSON.parse(JSON.stringify(truth));
      return listMissingTruthFields(reread).map((field) => `${truth.id}: ${field}`);
    });
    assert.deepEqual(missing, []);
  });

  it("欠けの検査は、項目を 1 つ消すと見つける", () => {
    const [first] = truths;
    assert.ok(first !== undefined);
    // 試験のために正解の写しを壊す。写しは RoomTruth を JSON にした物なので、この形を当ててよい
    const broken = JSON.parse(JSON.stringify(first)) as { camera: { position: Record<string, unknown> }; floorPlan?: unknown };
    delete broken.camera.position.x;
    delete broken.floorPlan;
    const missing = listMissingTruthFields(broken);
    assert.ok(missing.includes("camera.position.x"), missing.join("、"));
    assert.ok(missing.includes("floorPlan"), missing.join("、"));
    assert.deepEqual(listMissingTruthFields(null), ["truth"]);
  });

});

describe("写真と正解の一致（Issue #58 の条件 2）", () => {
  it("34 個の写真を描くと、大きさが正解のカメラと同じで、幅は 1,280px", () => {
    assert.equal(truths.length, 34);
    for (const truth of truths) {
      const photo = renderRoomPhoto(truth);
      assert.equal(photo.widthPx, 1280, truth.id);
      assert.equal(photo.widthPx, truth.camera.imageWidthPx, truth.id);
      assert.equal(photo.heightPx, truth.camera.imageHeightPx, truth.id);
      assert.equal(photo.rgb.length, photo.widthPx * photo.heightPx * RGB_CHANNELS, truth.id);
    }
  });

  it("写真の上で、正解の開口部の辺と奥の壁が、正解の位置に正解の色で写る", () => {
    let checkedEdges = 0;
    for (const truth of truths) {
      const photo = renderRoomPhoto(truth);
      for (const point of truth.imagePoints.filter((candidate) => candidate.label.endsWith("-sill"))) {
        const head = truth.imagePoints.find((candidate) => candidate.label === point.label.replace(/-sill$/, "-head"));
        assert.ok(head !== undefined, `${truth.id} の ${point.label} に対の点が無い`);
        if (!point.isInFrame || !head.isInFrame) continue;
        const color = colorAt(photo, (point.xPx + head.xPx) / 2, (point.yPx + head.yPx) / 2);
        assert.deepEqual(color, PHOTO_PALETTE.openingEdge, `${truth.id} の ${point.label}`);
        checkedEdges += 1;
      }
      const probe: Vec3 = { x: truth.room.widthM / 2, y: BACK_WALL_PROBE_HEIGHT_M, z: 0 };
      const projected = projectPoint(truth.camera, probe);
      if (projected.depthM > 0 && isInPhoto(photo, projected.xPx, projected.yPx)) {
        assert.deepEqual(colorAt(photo, projected.xPx, projected.yPx), PHOTO_PALETTE.back, `${truth.id} の奥の壁`);
      }
    }
    assert.ok(checkedEdges >= 26, `色を確かめた辺は ${String(checkedEdges)} 本`);
  });
});
