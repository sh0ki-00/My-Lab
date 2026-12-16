// 作り物の部屋のカメラ。投影の式は模擬計算 camera-check.mjs の project と同じで、写真の上の画素に直す所だけを足した。
// 写真の座標は左上が原点で、右へ x、下へ y が増える。カメラの座標の上向きは、写真では y が減る向きになる。
import type { CameraTruth, CropTruth, LensMm, Opening, RoomTruth, Vec3 } from "./room-types.ts";

// 模擬計算と同じ写真の形。35mm 判の対角 43.267mm を、1,280×960px の対角に合わせて 1mm あたりの画素数を決める
export const PHOTO_WIDTH_PX = 1280;
export const UNCROPPED_HEIGHT_PX = 960;
const FULL_FRAME_DIAGONAL_MM = 43.267;
const PX_PER_MM = Math.hypot(PHOTO_WIDTH_PX, UNCROPPED_HEIGHT_PX) / FULL_FRAME_DIAGONAL_MM;
const RAD_PER_DEG = Math.PI / 180;
const HALF = 0.5;

export interface Intrinsics {
  readonly focalPx: number;
  readonly principalPointPx: { readonly x: number; readonly y: number };
  readonly imageWidthPx: number;
  readonly imageHeightPx: number;
}

export interface ProjectedPoint {
  readonly xPx: number;
  readonly yPx: number;
  // カメラの向く軸に沿った距離。0 以下なら、カメラの後ろにある
  readonly depthM: number;
}

export interface VisibleEdge {
  readonly opening: Opening;
  readonly openingIndex: number;
  readonly end: "start" | "end";
  readonly distanceFromBackWallM: number;
}

// 切り落としは、4:3 で撮った写真の片側を切り、残りを幅 1,280px に引き伸ばしたものとして扱う。
// 引き伸ばした後の元の写真の幅は 1,280 ÷（1 − 切った割合）で、焦点距離も同じ倍率で大きくなる
export function cameraIntrinsics(lensMm: LensMm, crop: CropTruth | null): Intrinsics {
  const keptFraction = crop === null ? 1 : 1 - crop.fraction;
  const fullWidthPx = PHOTO_WIDTH_PX / keptFraction;
  const fullHeightPx = UNCROPPED_HEIGHT_PX / keptFraction;
  const leftCutPx = crop?.side === "left" ? crop.fraction * fullWidthPx : 0;
  return {
    focalPx: lensMm * PX_PER_MM / keptFraction,
    principalPointPx: { x: fullWidthPx * HALF - leftCutPx, y: fullHeightPx * HALF },
    imageWidthPx: PHOTO_WIDTH_PX,
    imageHeightPx: Math.round(fullHeightPx),
  };
}

// 部屋の座標の点を、カメラの座標に直す。x が右、y が上、z がカメラの向く軸に沿った奥行き
export function toCameraSpace(camera: CameraTruth, point: Vec3): Vec3 {
  const yaw = camera.yawDeg * RAD_PER_DEG;
  const pitch = camera.pitchDeg * RAD_PER_DEG;
  const dx = point.x - camera.position.x;
  const dy = point.y - camera.position.y;
  const dz = point.z - camera.position.z;
  const ahead = Math.sin(yaw) * dx + Math.cos(yaw) * dz;
  return {
    x: Math.cos(yaw) * dx - Math.sin(yaw) * dz,
    y: Math.cos(pitch) * dy - Math.sin(pitch) * ahead,
    z: Math.sin(pitch) * dy + Math.cos(pitch) * ahead,
  };
}

// カメラの座標の点を、写真の画素に直す
export function cameraSpaceToPixel(camera: CameraTruth, point: Vec3): readonly [number, number] {
  return [
    camera.principalPointPx.x + (camera.focalPx * point.x) / point.z,
    camera.principalPointPx.y - (camera.focalPx * point.y) / point.z,
  ];
}

export function projectPoint(camera: CameraTruth, point: Vec3): ProjectedPoint {
  const inCamera = toCameraSpace(camera, point);
  const [xPx, yPx] = cameraSpaceToPixel(camera, inCamera);
  return { xPx, yPx, depthM: inCamera.z };
}

// projectPoint の逆。画素の点を通る光線の向きを、部屋の座標で返す（長さは 1 にしない）
export function rayDirection(camera: CameraTruth, xPx: number, yPx: number): Vec3 {
  const yaw = camera.yawDeg * RAD_PER_DEG;
  const pitch = camera.pitchDeg * RAD_PER_DEG;
  const right = xPx - camera.principalPointPx.x;
  const up = camera.principalPointPx.y - yPx;
  const depth = camera.focalPx;
  const dy = Math.cos(pitch) * up + Math.sin(pitch) * depth;
  const ahead = -Math.sin(pitch) * up + Math.cos(pitch) * depth;
  return {
    x: Math.cos(yaw) * right + Math.sin(yaw) * ahead,
    y: dy,
    z: -Math.sin(yaw) * right + Math.cos(yaw) * ahead,
  };
}

// 投影した点が、カメラの前にあり、写真の枠に入るか
export function isProjectedInFrame(camera: CameraTruth, { xPx, yPx, depthM }: ProjectedPoint): boolean {
  return depthM > 0 && xPx >= 0 && yPx >= 0 && xPx < camera.imageWidthPx && yPx < camera.imageHeightPx;
}

export function isInFrame(camera: CameraTruth, point: Vec3): boolean {
  return isProjectedInFrame(camera, projectPoint(camera, point));
}

// 開口部の縦の辺の、下端と上端の 2 点。横の壁では奥の壁からの距離、奥と手前の壁では左の壁からの距離で位置を持つ
export function openingEdgePoints(
  room: RoomTruth["room"],
  opening: Opening,
  end: VisibleEdge["end"],
): readonly [Vec3, Vec3] {
  const alongM = end === "start" ? opening.startM : opening.endM;
  const toPoint = (y: number): Vec3 => {
    switch (opening.wall) {
      case "left":
        return { x: 0, y, z: -alongM };
      case "right":
        return { x: room.widthM, y, z: -alongM };
      case "back":
        return { x: alongM, y, z: 0 };
      case "front":
        return { x: alongM, y, z: -room.depthM };
      default: {
        const unreachable: never = opening.wall;
        throw new Error(`知らない壁 ${String(unreachable)}`);
      }
    }
  };
  return [toPoint(opening.sillM), toPoint(opening.headM)];
}

// 横の壁の開口部の縦の辺のうち、下端と上端の両方が写真の枠に入るもの（仕様書 10.1 節の「横の壁に写る辺」）
export function listVisibleSideEdges(truth: Pick<RoomTruth, "room" | "camera">): VisibleEdge[] {
  const edges: VisibleEdge[] = [];
  truth.room.openings.forEach((opening, openingIndex) => {
    if (opening.wall !== "left" && opening.wall !== "right") return;
    for (const end of ["start", "end"] as const) {
      const [sill, head] = openingEdgePoints(truth.room, opening, end);
      if (!isInFrame(truth.camera, sill) || !isInFrame(truth.camera, head)) continue;
      edges.push({ opening, openingIndex, end, distanceFromBackWallM: end === "start" ? opening.startM : opening.endM });
    }
  });
  return edges;
}

export function backWallCorners(room: RoomTruth["room"]): readonly Vec3[] {
  return [
    { x: 0, y: 0, z: 0 },
    { x: room.widthM, y: 0, z: 0 },
    { x: 0, y: room.heightM, z: 0 },
    { x: room.widthM, y: room.heightM, z: 0 },
  ];
}

export function listBackCornersInFrame(truth: Pick<RoomTruth, "room" | "camera">): Vec3[] {
  return backWallCorners(truth.room).filter((corner) => isInFrame(truth.camera, corner));
}
