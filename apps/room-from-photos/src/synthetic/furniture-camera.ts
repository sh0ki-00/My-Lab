// 作り物の家具を撮るカメラ（Issue #59）。家具の外形（頂点の外接箱）を包む球の中心を見て、8 方向から撮る。
// 向き 0 度は家具の正面（+Z の側）から撮り、90 度は右（+X の側）から撮る。上下は見下ろす角で、正が下向き。
// 写真の座標は左上が原点で、右へ x、下へ y が増える（作り物の部屋の写真と同じ）。
import type { Bounds, FurnitureCamera, FurnitureKind, PhotoCondition } from "./furniture-types.ts";
import type { Vec3 } from "./room-types.ts";

// 仕様書 8 章: 輪郭は画像の幅 1,000px で測る。高さは 4:3
const FURNITURE_IMAGE_WIDTH_PX = 1000;
const FURNITURE_IMAGE_HEIGHT_PX = 750;
export const VIEW_COUNT = 8;
const YAW_STEP_DEG = 360 / VIEW_COUNT;
// 35mm 判の横幅 36mm を、画像の幅 1,000px に合わせる
const FULL_FRAME_WIDTH_MM = 36;
// 標準のレンズと望遠のレンズ（35mm 換算）
const STANDARD_LENS_MM = 50;
const TELEPHOTO_LENS_MM = 150;
// 見下ろす角。敷物は薄いので、上から見る
const PITCH_DEG = 20;
const RUG_PITCH_DEG = 50;
// 包む球が、画像の短い辺の 85% に収まる距離から撮る
const FILL_RATIO = 0.85;
// 足した影は、画像の中央から幅と高さの半分の 95% の内に収める（枠との間に 2.5% ずつ白を残す）
const SHADOW_FILL_RATIO = 0.95;
const RAD_PER_DEG = Math.PI / 180;
const HALF = 0.5;

export interface CameraBasis {
  readonly forward: Vec3;
  readonly right: Vec3;
  readonly up: Vec3;
}

const sub = (a: Vec3, b: Vec3): Vec3 => ({ x: a.x - b.x, y: a.y - b.y, z: a.z - b.z });
const dot = (a: Vec3, b: Vec3): number => a.x * b.x + a.y * b.y + a.z * b.z;

// 外接箱を包む球。中心は外形の中心、半径は外形の対角の半分
function boundingSphere(bounds: Bounds): { readonly center: Vec3; readonly radius: number } {
  const { min, max } = bounds;
  const center = { x: (min.x + max.x) * HALF, y: (min.y + max.y) * HALF, z: (min.z + max.z) * HALF };
  return { center, radius: Math.hypot(max.x - min.x, max.y - min.y, max.z - min.z) * HALF };
}

const corners = (box: Bounds): Vec3[] =>
  [box.min.x, box.max.x].flatMap((x) => [box.min.y, box.max.y].flatMap((y) => [box.min.z, box.max.z].map((z) => ({ x, y, z }))));

// 箱の角が全部、画像の中央から幅と高さの半分 × SHADOW_FILL_RATIO の内に写る、いちばん近い距離。
// 点 p の写る位置は focalPx × (p − 中心)・右 ÷ (距離 + (p − 中心)・前) なので、角ごとに距離の下限が式で決まる
function fitDistance(boxes: readonly Bounds[], center: Vec3, basis: CameraBasis, focalPx: number): number {
  const halfWidth = FURNITURE_IMAGE_WIDTH_PX * HALF * SHADOW_FILL_RATIO;
  const halfHeight = FURNITURE_IMAGE_HEIGHT_PX * HALF * SHADOW_FILL_RATIO;
  let needed = 0;
  for (const point of boxes.flatMap(corners)) {
    const offset = sub(point, center);
    const along = dot(offset, basis.forward);
    needed = Math.max(needed, (focalPx * Math.abs(dot(offset, basis.right))) / halfWidth - along, (focalPx * Math.abs(dot(offset, basis.up))) / halfHeight - along);
  }
  return needed;
}

// alsoFramed は家具と一緒に枠に入れる箱（足した影の見える範囲）。家具を包む球の距離で影が枠からはみ出す向きだけ、離れて撮る
export function viewCamera(bounds: Bounds, kind: FurnitureKind, condition: PhotoCondition, index: number, alsoFramed: readonly Bounds[] = []): FurnitureCamera {
  const lensMm = condition === "telephoto" ? TELEPHOTO_LENS_MM : STANDARD_LENS_MM;
  const focalPx = (lensMm * FURNITURE_IMAGE_WIDTH_PX) / FULL_FRAME_WIDTH_MM;
  const yawDeg = index * YAW_STEP_DEG;
  const pitchDeg = kind === "rug" ? RUG_PITCH_DEG : PITCH_DEG;
  const { center, radius } = boundingSphere(bounds);
  // 球の見かけの半径が、短い辺の半分 × FILL_RATIO になる距離
  const halfAngle = Math.atan((Math.min(FURNITURE_IMAGE_WIDTH_PX, FURNITURE_IMAGE_HEIGHT_PX) * HALF * FILL_RATIO) / focalPx);
  const sphereDistance = radius / Math.sin(halfAngle);
  const yaw = yawDeg * RAD_PER_DEG;
  const pitch = pitchDeg * RAD_PER_DEG;
  const at = (distance: number): FurnitureCamera => ({
    yawDeg,
    pitchDeg,
    lensMm,
    focalPx,
    position: {
      x: center.x + distance * Math.sin(yaw) * Math.cos(pitch),
      y: center.y + distance * Math.sin(pitch),
      z: center.z + distance * Math.cos(yaw) * Math.cos(pitch),
    },
    target: center,
    principalPointPx: { x: FURNITURE_IMAGE_WIDTH_PX * HALF, y: FURNITURE_IMAGE_HEIGHT_PX * HALF },
    imageWidthPx: FURNITURE_IMAGE_WIDTH_PX,
    imageHeightPx: FURNITURE_IMAGE_HEIGHT_PX,
  });
  const nearest = at(sphereDistance);
  if (alsoFramed.length === 0) return nearest;
  return at(Math.max(sphereDistance, fitDistance(alsoFramed, center, cameraBasis(nearest), focalPx)));
}

// カメラの前・右・上の向き（長さ 1）。右は水平で、上は前と右に直交する
export function cameraBasis(camera: FurnitureCamera): CameraBasis {
  const toTarget = sub(camera.target, camera.position);
  const length = Math.hypot(toTarget.x, toTarget.y, toTarget.z);
  const forward = { x: toTarget.x / length, y: toTarget.y / length, z: toTarget.z / length };
  const horizontal = Math.hypot(forward.x, forward.z);
  const right = { x: -forward.z / horizontal, y: 0, z: forward.x / horizontal };
  const up = {
    x: right.y * forward.z - right.z * forward.y,
    y: right.z * forward.x - right.x * forward.z,
    z: right.x * forward.y - right.y * forward.x,
  };
  return { forward, right, up };
}

// 家具の座標の点を、写真の画素に直す。depth はカメラの前向きの距離
export function projectToPixel(camera: FurnitureCamera, basis: CameraBasis, point: Vec3): { readonly xPx: number; readonly yPx: number; readonly depth: number } {
  const offset = sub(point, camera.position);
  const depth = dot(offset, basis.forward);
  return {
    xPx: camera.principalPointPx.x + (camera.focalPx * dot(offset, basis.right)) / depth,
    yPx: camera.principalPointPx.y - (camera.focalPx * dot(offset, basis.up)) / depth,
    depth,
  };
}
