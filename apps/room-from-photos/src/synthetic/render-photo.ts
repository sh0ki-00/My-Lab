// 正解の立体から、作り物の部屋の写真を描く（Issue #58）。GPU も外の部品も使わない、画素ごとの光線の計算。
// 部屋は凸な箱で、カメラはその中にあるので、どの画素の光線も箱の 6 面のどれか 1 つに当たり、隠れる面は無い。
// 面は区別できる色で塗り、部屋の角の線と開口部の縁を、幅 3px の線で上から描く。
import { cameraSpaceToPixel, openingEdgePoints, rayDirection, toCameraSpace } from "./camera-view.ts";
import type { CameraTruth, Opening, Photo, RoomShape, RoomTruth, Vec3, Wall } from "./room-types.ts";

export type Rgb = readonly [number, number, number];

// 写真の色。面ごとに明るさと色合いを変え、開口部の縁は面のどれとも離れた色にする
const FLOOR_RGB: Rgb = [150, 111, 72];
const CEILING_RGB: Rgb = [238, 238, 232];
const BACK_WALL_RGB: Rgb = [204, 214, 226];
const LEFT_WALL_RGB: Rgb = [224, 206, 178];
const RIGHT_WALL_RGB: Rgb = [188, 214, 186];
const FRONT_WALL_RGB: Rgb = [214, 196, 216];
const WINDOW_RGB: Rgb = [116, 170, 232];
const DOOR_RGB: Rgb = [120, 78, 48];
const ROOM_EDGE_RGB: Rgb = [48, 48, 48];
const OPENING_EDGE_RGB: Rgb = [232, 64, 32];

export const PHOTO_PALETTE = {
  floor: FLOOR_RGB,
  ceiling: CEILING_RGB,
  back: BACK_WALL_RGB,
  left: LEFT_WALL_RGB,
  right: RIGHT_WALL_RGB,
  front: FRONT_WALL_RGB,
  window: WINDOW_RGB,
  door: DOOR_RGB,
  roomEdge: ROOM_EDGE_RGB,
  openingEdge: OPENING_EDGE_RGB,
} as const satisfies Readonly<Record<string, Rgb>>;

const RGB_CHANNELS = 3;
const BLUE_OFFSET = 2;
const PIXEL_CENTER = 0.5;
// 線の太さは、中心の画素と上下左右 1 画素ずつの 3px
const LINE_RADIUS_PX = 1;
// 線を打つ間隔。半画素ごとに打てば、斜めの線にも隙間ができない
const LINE_STEP_PX = 0.5;
// カメラのすぐ前で線を切る距離（m）。後ろに回る線の端を、ここまで縮めてから投影する
const NEAR_CLIP_M = 0.01;

const exitDistance = (start: number, step: number, low: number, high: number): number => {
  if (step > 0) return (high - start) / step;
  if (step < 0) return (low - start) / step;
  return Number.POSITIVE_INFINITY;
};

// 箱の内側から出る光線が最初に当たる面の色。軸ごとに出口までの距離を比べ、いちばん近い面を採る。
// 壁なら、当たった点が開口部の中かも見る。画素ごとに呼ぶので、物を作らずに数だけで計算する
function surfaceColor(room: RoomShape, origin: Vec3, directionX: number, directionY: number, directionZ: number): Rgb {
  const tx = exitDistance(origin.x, directionX, 0, room.widthM);
  const ty = exitDistance(origin.y, directionY, 0, room.heightM);
  const tz = exitDistance(origin.z, directionZ, -room.depthM, 0);
  const t = Math.min(tx, ty, tz);
  if (t === ty) return directionY > 0 ? PHOTO_PALETTE.ceiling : PHOTO_PALETTE.floor;
  let wall: Wall;
  if (t === tx) wall = directionX > 0 ? "right" : "left";
  else wall = directionZ > 0 ? "back" : "front";
  const hitX = origin.x + t * directionX;
  const hitY = origin.y + t * directionY;
  const hitZ = origin.z + t * directionZ;
  const alongM = wall === "left" || wall === "right" ? -hitZ : hitX;
  for (const opening of room.openings) {
    if (opening.wall !== wall) continue;
    const isInside = alongM >= opening.startM && alongM <= opening.endM && hitY >= opening.sillM && hitY <= opening.headM;
    if (isInside) return PHOTO_PALETTE[opening.kind];
  }
  return PHOTO_PALETTE[wall];
}

// 面を塗る。光線の向きは画素の位置の一次式なので、左上の画素の向きと、1 画素ずつの増分から作る
function fillSurfaces(photo: Photo, room: RoomShape, camera: CameraTruth): void {
  const first = rayDirection(camera, PIXEL_CENTER, PIXEL_CENTER);
  const nextColumn = rayDirection(camera, PIXEL_CENTER + 1, PIXEL_CENTER);
  const nextRow = rayDirection(camera, PIXEL_CENTER, PIXEL_CENTER + 1);
  const columnStep = { x: nextColumn.x - first.x, y: nextColumn.y - first.y, z: nextColumn.z - first.z };
  const rowStep = { x: nextRow.x - first.x, y: nextRow.y - first.y, z: nextRow.z - first.z };
  let offset = 0;
  for (let row = 0; row < photo.heightPx; row += 1) {
    const rowX = first.x + row * rowStep.x;
    const rowY = first.y + row * rowStep.y;
    const rowZ = first.z + row * rowStep.z;
    for (let column = 0; column < photo.widthPx; column += 1) {
      const color = surfaceColor(room, camera.position, rowX + column * columnStep.x, rowY + column * columnStep.y, rowZ + column * columnStep.z);
      const [red, green, blue] = color;
      photo.rgb[offset] = red;
      photo.rgb[offset + 1] = green;
      photo.rgb[offset + BLUE_OFFSET] = blue;
      offset += RGB_CHANNELS;
    }
  }
}

const lerp = (from: Vec3, to: Vec3, ratio: number): Vec3 => ({
  x: from.x + (to.x - from.x) * ratio,
  y: from.y + (to.y - from.y) * ratio,
  z: from.z + (to.z - from.z) * ratio,
});

// 線分を写真の枠で切る（Liang-Barsky の方法）。枠に入る部分が無ければ null
function clipToFrame(
  [x0, y0]: readonly [number, number],
  [x1, y1]: readonly [number, number],
  widthPx: number,
  heightPx: number,
): readonly [readonly [number, number], readonly [number, number]] | null {
  const dx = x1 - x0;
  const dy = y1 - y0;
  let enter = 0;
  let leave = 1;
  const limits: readonly (readonly [number, number])[] = [
    [-dx, x0 + LINE_RADIUS_PX],
    [dx, widthPx + LINE_RADIUS_PX - x0],
    [-dy, y0 + LINE_RADIUS_PX],
    [dy, heightPx + LINE_RADIUS_PX - y0],
  ];
  for (const [p, q] of limits) {
    if (p === 0) {
      if (q < 0) return null;
      continue;
    }
    const ratio = q / p;
    if (p < 0) enter = Math.max(enter, ratio);
    else leave = Math.min(leave, ratio);
    if (enter > leave) return null;
  }
  return [
    [x0 + enter * dx, y0 + enter * dy],
    [x0 + leave * dx, y0 + leave * dy],
  ];
}

function paintPixel(photo: Photo, column: number, row: number, color: Rgb): void {
  if (column < 0 || row < 0 || column >= photo.widthPx || row >= photo.heightPx) return;
  const offset = (row * photo.widthPx + column) * RGB_CHANNELS;
  photo.rgb.set(color, offset);
}

function drawSegment(photo: Photo, camera: CameraTruth, from: Vec3, to: Vec3, color: Rgb): void {
  let near = toCameraSpace(camera, from);
  let far = toCameraSpace(camera, to);
  if (near.z < NEAR_CLIP_M && far.z < NEAR_CLIP_M) return;
  if (near.z < NEAR_CLIP_M) near = lerp(near, far, (NEAR_CLIP_M - near.z) / (far.z - near.z));
  if (far.z < NEAR_CLIP_M) far = lerp(far, near, (NEAR_CLIP_M - far.z) / (near.z - far.z));
  const clipped = clipToFrame(cameraSpaceToPixel(camera, near), cameraSpaceToPixel(camera, far), photo.widthPx, photo.heightPx);
  if (clipped === null) return;
  const [[startX, startY], [endX, endY]] = clipped;
  const steps = Math.ceil(Math.hypot(endX - startX, endY - startY) / LINE_STEP_PX);
  for (let step = 0; step <= steps; step += 1) {
    const ratio = steps === 0 ? 0 : step / steps;
    const column = Math.floor(startX + (endX - startX) * ratio);
    const row = Math.floor(startY + (endY - startY) * ratio);
    for (let dy = -LINE_RADIUS_PX; dy <= LINE_RADIUS_PX; dy += 1) {
      for (let dx = -LINE_RADIUS_PX; dx <= LINE_RADIUS_PX; dx += 1) paintPixel(photo, column + dx, row + dy, color);
    }
  }
}

// 箱の 12 本の辺。床の 4 本、天井の 4 本、縦の 4 本
function roomEdges(room: RoomShape): readonly (readonly [Vec3, Vec3])[] {
  const { widthM: w, depthM: d, heightM: h } = room;
  const corners = (y: number): readonly Vec3[] => [
    { x: 0, y, z: 0 },
    { x: w, y, z: 0 },
    { x: w, y, z: -d },
    { x: 0, y, z: -d },
  ];
  const floor = corners(0);
  const ceiling = corners(h);
  return floor.flatMap((corner, index) => {
    const next = floor[(index + 1) % floor.length] ?? corner;
    const above = ceiling[index] ?? corner;
    const nextAbove = ceiling[(index + 1) % ceiling.length] ?? above;
    return [
      [corner, next],
      [above, nextAbove],
      [corner, above],
    ] as const;
  });
}

// 開口部の縁の 4 本。縦の 2 本が、仕様書 10.1 節で物差しにする「辺」
function openingOutline(room: RoomShape, opening: Opening): readonly (readonly [Vec3, Vec3])[] {
  const [startSill, startHead] = openingEdgePoints(room, opening, "start");
  const [endSill, endHead] = openingEdgePoints(room, opening, "end");
  return [
    [startSill, startHead],
    [endSill, endHead],
    [startSill, endSill],
    [startHead, endHead],
  ];
}

export function renderRoomPhoto(truth: Pick<RoomTruth, "room" | "camera">): Photo {
  const { room, camera } = truth;
  const photo: Photo = {
    widthPx: camera.imageWidthPx,
    heightPx: camera.imageHeightPx,
    rgb: new Uint8Array(camera.imageWidthPx * camera.imageHeightPx * RGB_CHANNELS),
  };
  fillSurfaces(photo, room, camera);
  for (const [from, to] of roomEdges(room)) drawSegment(photo, camera, from, to, PHOTO_PALETTE.roomEdge);
  for (const opening of room.openings) {
    for (const [from, to] of openingOutline(room, opening)) drawSegment(photo, camera, from, to, PHOTO_PALETTE.openingEdge);
  }
  return photo;
}
