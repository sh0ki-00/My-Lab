// 作り物の部屋のカメラの式（Issue #58 の土台）。模擬計算 camera-check.mjs と同じ投影になるか、光線が投影の逆になるかを見る。
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { cameraIntrinsics, projectPoint, rayDirection } from "../../src/synthetic/camera-view.ts";
import type { CameraTruth, Vec3 } from "../../src/synthetic/room-types.ts";

// 模擬計算の 1 mm あたりの画素数。35mm 判の対角 43.267mm を、1,280×960px の対角に合わせる
const PX_PER_MM = Math.hypot(1280, 960) / 43.267;
const DEG = Math.PI / 180;
const PIXEL_TOLERANCE = 1e-6;

const camera = (overrides: Partial<CameraTruth> = {}): CameraTruth => ({
  position: { x: 1.65, y: 1.3, z: -3.3 },
  distanceToBackWallM: 3.3,
  yawDeg: 7,
  pitchDeg: -5,
  lensMm: 20,
  ...cameraIntrinsics(20, null),
  crop: null,
  ...overrides,
});

// camera-check.mjs の project を、そのまま写した物
const referenceProject = (point: Vec3, pose: CameraTruth): [number, number] => {
  const dx = point.x - pose.position.x;
  const dy = point.y - pose.position.y;
  const dz = point.z - pose.position.z;
  const yaw = pose.yawDeg * DEG;
  const pitch = pose.pitchDeg * DEG;
  const right = Math.cos(yaw) * dx - Math.sin(yaw) * dz;
  const ahead = Math.sin(yaw) * dx + Math.cos(yaw) * dz;
  const up = Math.cos(pitch) * dy - Math.sin(pitch) * ahead;
  const depth = Math.sin(pitch) * dy + Math.cos(pitch) * ahead;
  return [(pose.focalPx * right) / depth, (pose.focalPx * up) / depth];
};

describe("作り物の部屋のカメラの内部の値", () => {
  it("35mm 換算 20mm は、幅 1,280px の写真で焦点距離 20 × 36.98px になる", () => {
    const { focalPx, imageWidthPx, imageHeightPx, principalPointPx } = cameraIntrinsics(20, null);
    assert.ok(Math.abs(focalPx - 20 * PX_PER_MM) < PIXEL_TOLERANCE);
    assert.deepEqual([imageWidthPx, imageHeightPx], [1280, 960]);
    assert.deepEqual(principalPointPx, { x: 640, y: 480 });
  });

  it("左を 20% 切り落とすと、幅は 1,280px のまま、高さ 1,200px、中心は幅の 10% 左へずれる", () => {
    const { focalPx, imageWidthPx, imageHeightPx, principalPointPx } = cameraIntrinsics(20, { side: "left", fraction: 0.2 });
    assert.equal(imageWidthPx, 1280);
    assert.equal(imageHeightPx, 1200);
    assert.ok(Math.abs(focalPx - (20 * PX_PER_MM) / 0.8) < PIXEL_TOLERANCE);
    assert.ok(Math.abs(principalPointPx.x - (640 - 160)) < PIXEL_TOLERANCE);
    assert.ok(Math.abs(principalPointPx.y - 600) < PIXEL_TOLERANCE);
  });

  it("右を切り落とすと、中心は右へずれる", () => {
    const { principalPointPx } = cameraIntrinsics(16, { side: "right", fraction: 0.1 });
    assert.ok(principalPointPx.x > 640);
  });

});

describe("作り物の部屋のカメラの投影", () => {
  it("投影が、模擬計算 camera-check.mjs の式と同じ値になる", () => {
    const pose = camera();
    for (const point of [
      { x: 0, y: 0, z: 0 },
      { x: 2.7, y: 2.4, z: 0 },
      { x: 2.7, y: 0.9, z: -1.2 },
    ]) {
      const [u, v] = referenceProject(point, pose);
      const projected = projectPoint(pose, point);
      assert.ok(Math.abs(projected.xPx - (pose.principalPointPx.x + u)) < PIXEL_TOLERANCE);
      assert.ok(Math.abs(projected.yPx - (pose.principalPointPx.y - v)) < PIXEL_TOLERANCE);
    }
  });

  it("画素から出した光線の上の点を投影すると、元の画素に戻る", () => {
    const pose = camera({ yawDeg: -12, pitchDeg: 5 });
    for (const [xPx, yPx] of [
      [0.5, 0.5],
      [640, 480],
      [1279.5, 959.5],
      [100.25, 800.75],
    ] as const) {
      const direction = rayDirection(pose, xPx, yPx);
      const distanceM = 2.5;
      const point = {
        x: pose.position.x + direction.x * distanceM,
        y: pose.position.y + direction.y * distanceM,
        z: pose.position.z + direction.z * distanceM,
      };
      const projected = projectPoint(pose, point);
      assert.ok(Math.abs(projected.xPx - xPx) < PIXEL_TOLERANCE, `x ${String(projected.xPx)}`);
      assert.ok(Math.abs(projected.yPx - yPx) < PIXEL_TOLERANCE, `y ${String(projected.yPx)}`);
      assert.ok(projected.depthM > 0);
    }
  });
});
