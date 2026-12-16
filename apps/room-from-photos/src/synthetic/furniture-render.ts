// 作り物の家具を 1 方向から描く（Issue #59）。GPU も外の部品も使わない、画素ごとの光線の計算。
// 1 回目に、箱ごとに写る範囲の画素だけ光線を当て、いちばん近い箱と面を決める。2 回目に、その面の色を塗る。
// 色は Blinn-Phong の式（環境の光 + 拡散 + 照り返し）で、模様は色の倍率、凹凸は面の向きの揺れとして足す。
// 正解の絵（色・面の向き・材料の番号）は、写真と同じ計算の途中の値をそのまま書くので、写真とずれない。
import { cameraBasis, projectToPixel, type CameraBasis } from "./furniture-camera.ts";
import type { Rgb } from "./render-photo.ts";
import type { Photo, Vec3 } from "./room-types.ts";
import type {
  FurnitureBox,
  FurnitureCamera,
  FurnitureLight,
  FurnitureMaterial,
  FurnitureRender,
  FurnitureScene,
  ShadowSpec,
  SilhouetteTruth,
  TruthMaps,
} from "./furniture-types.ts";

const RGB_CHANNELS = 3;
const MAX_CHANNEL = 255;
const NO_MATERIAL = 255;
const NO_BOX = -1;
const PIXEL_CENTER = 0.5;
const AXES = 3;
const FACES = 6;
// 面の番号は、軸の番号 × 2 に、低い側なら 0、高い側なら 1 を足した値
const SIDES_PER_AXIS = 2;
const ALL_AXES: readonly number[] = [0, 1, 2];
const BLUE = 2;
const Z_AXIS = 2;
const DOUBLE = 2;
const HIGHLIGHT_FLOOR = 0.001;
const SHADOW_REACH_SQUARED = 9;
const FULL_TURN_RAD = 2 * Math.PI;
// 木目の揺らぎ。木目の向きに沿って、周期の 7 倍の長さでゆるく曲げる
const GRAIN_WAVE_RAD = 0.8;
const GRAIN_STRETCH = 7;

// 箱に貼る絵（画像を箱に貼っただけの偽物）。face は面の番号（-X, +X, -Y, +Y, -Z, +Z の順に 0〜5）
export interface PastedTexture {
  readonly photo: Photo;
  readonly cropPx: { readonly left: number; readonly top: number; readonly right: number; readonly bottom: number };
  readonly rightAxis: Vec3;
}
export interface PastedFaces {
  readonly sides: ReadonlyMap<number, PastedTexture>;
  readonly capRgb: Rgb;
}

export interface RenderOptions {
  readonly light?: "photo" | "alternate";
  readonly withMaps?: boolean;
  readonly pasted?: PastedFaces;
}

interface Raster {
  readonly depth: Float64Array;
  readonly box: Int32Array;
  readonly face: Uint8Array;
}

interface RayFrame {
  readonly origin: Vec3;
  readonly first: Vec3;
  readonly column: Vec3;
  readonly row: Vec3;
}

const clampChannel = (value: number): number => (value <= 0 ? 0 : value >= MAX_CHANNEL ? MAX_CHANNEL : Math.round(value));
const pick = (axis: number, x: number, y: number, z: number): number => (axis === 0 ? x : axis === 1 ? y : z);
const axisOfFace = (face: number): number => Math.floor(face / SIDES_PER_AXIS);
const isLowFace = (face: number): boolean => face % SIDES_PER_AXIS === 0;
const otherAxes = (axis: number): readonly [number, number] => {
  const [first = 0, second = 0] = ALL_AXES.filter((other) => other !== axis);
  return [first, second];
};

// 光線の向きは画素の位置の一次式。左上の画素の向きと、1 画素ずつの増分を作る
function rayFrame(camera: FurnitureCamera, basis: CameraBasis): RayFrame {
  const { forward, right, up } = basis;
  const firstRight = PIXEL_CENTER - camera.principalPointPx.x;
  const firstUp = camera.principalPointPx.y - PIXEL_CENTER;
  const f = camera.focalPx;
  return {
    origin: camera.position,
    first: {
      x: forward.x * f + right.x * firstRight + up.x * firstUp,
      y: forward.y * f + right.y * firstRight + up.y * firstUp,
      z: forward.z * f + right.z * firstRight + up.z * firstUp,
    },
    column: right,
    row: { x: -up.x, y: -up.y, z: -up.z },
  };
}

// 面の 4 つの角。face は -X, +X, -Y, +Y, -Z, +Z の順に 0〜5
function faceCorners(box: FurnitureBox, face: number): readonly Vec3[] {
  const axis = axisOfFace(face);
  const plane = isLowFace(face) ? box.min : box.max;
  const corners: Vec3[] = [];
  for (const [first, second] of [[0, 0], [1, 0], [1, 1], [0, 1]] as const) {
    const values = [0, 0, 0];
    const [u, v] = otherAxes(axis);
    values[axis] = pick(axis, plane.x, plane.y, plane.z);
    values[u] = pick(u, first === 0 ? box.min.x : box.max.x, first === 0 ? box.min.y : box.max.y, first === 0 ? box.min.z : box.max.z);
    values[v] = pick(v, second === 0 ? box.min.x : box.max.x, second === 0 ? box.min.y : box.max.y, second === 0 ? box.min.z : box.max.z);
    const [x = 0, y = 0, z = 0] = values;
    corners.push({ x, y, z });
  }
  return corners;
}

// カメラから見える面か。面の外側にカメラがあれば見える（箱の面は 3 つまで見える）
const isFaceVisible = (box: FurnitureBox, face: number, origin: Vec3): boolean => {
  const axis = axisOfFace(face);
  const start = pick(axis, origin.x, origin.y, origin.z);
  return isLowFace(face) ? start < pick(axis, box.min.x, box.min.y, box.min.z) : start > pick(axis, box.max.x, box.max.y, box.max.z);
};

// 投影した四角形の、行の中心の高さでの左右の端。行が四角形に掛からなければ null
function rowExtent(corners: readonly { readonly xPx: number; readonly yPx: number }[], centerY: number): readonly [number, number] | null {
  let left = Number.POSITIVE_INFINITY;
  let right = Number.NEGATIVE_INFINITY;
  corners.forEach((from, index) => {
    const to = corners[(index + 1) % corners.length] ?? from;
    if ((centerY < from.yPx && centerY < to.yPx) || (centerY > from.yPx && centerY > to.yPx) || from.yPx === to.yPx) return;
    const x = from.xPx + ((centerY - from.yPx) * (to.xPx - from.xPx)) / (to.yPx - from.yPx);
    left = Math.min(left, x);
    right = Math.max(right, x);
  });
  return left <= right ? [left, right] : null;
}

// 1 つの面を塗る候補の画素に光線を当て、面の長方形に当たる画素だけを、近い順に残す。
// 候補は投影した四角形の行ごとの範囲を 1 画素ずつ広げた物で、当たるかどうかは光線と面の交点で決める
function rasterizeFace(raster: Raster, frame: RayFrame, camera: FurnitureCamera, basis: CameraBasis, box: FurnitureBox, boxIndex: number, face: number): void {
  const axis = axisOfFace(face);
  const [u, v] = otherAxes(axis);
  const plane = pick(axis, (isLowFace(face) ? box.min : box.max).x, (isLowFace(face) ? box.min : box.max).y, (isLowFace(face) ? box.min : box.max).z);
  const corners = faceCorners(box, face).map((corner) => projectToPixel(camera, basis, corner));
  const top = Math.max(0, Math.floor(Math.min(...corners.map((corner) => corner.yPx))) - 1);
  const bottom = Math.min(camera.imageHeightPx - 1, Math.ceil(Math.max(...corners.map((corner) => corner.yPx))) + 1);
  const { first, column: stepColumn, row: stepRow, origin } = frame;
  const start = pick(axis, origin.x, origin.y, origin.z);
  for (let row = top; row <= bottom; row += 1) {
    const extent = rowExtent(corners, row + PIXEL_CENTER) ?? rowExtent(corners, row) ?? rowExtent(corners, row + 1);
    if (extent === null) continue;
    const left = Math.max(0, Math.floor(extent[0]) - 1);
    const right = Math.min(camera.imageWidthPx - 1, Math.ceil(extent[1]) + 1);
    for (let column = left; column <= right; column += 1) {
      const dx = first.x + column * stepColumn.x + row * stepRow.x;
      const dy = first.y + column * stepColumn.y + row * stepRow.y;
      const dz = first.z + column * stepColumn.z + row * stepRow.z;
      const distance = (plane - start) / pick(axis, dx, dy, dz);
      const pixel = row * camera.imageWidthPx + column;
      if (!(distance > 0) || distance >= (raster.depth[pixel] ?? 0)) continue;
      const hitU = pick(u, origin.x + distance * dx, origin.y + distance * dy, origin.z + distance * dz);
      const hitV = pick(v, origin.x + distance * dx, origin.y + distance * dy, origin.z + distance * dz);
      const isInsideU = hitU >= pick(u, box.min.x, box.min.y, box.min.z) && hitU <= pick(u, box.max.x, box.max.y, box.max.z);
      const isInsideV = hitV >= pick(v, box.min.x, box.min.y, box.min.z) && hitV <= pick(v, box.max.x, box.max.y, box.max.z);
      if (!isInsideU || !isInsideV) continue;
      raster.depth[pixel] = distance;
      raster.box[pixel] = boxIndex;
      raster.face[pixel] = face;
    }
  }
}

// 1 回目の結果の置き場は、描くたびに作らず使い回す（同じ大きさなら、前の中身を消して使う）
let rasterCache: Raster | null = null;
function reusedRaster(pixels: number): Raster {
  if (rasterCache?.box.length !== pixels) {
    rasterCache = { depth: new Float64Array(pixels), box: new Int32Array(pixels), face: new Uint8Array(pixels) };
  }
  rasterCache.depth.fill(Number.POSITIVE_INFINITY);
  rasterCache.box.fill(NO_BOX);
  rasterCache.face.fill(0);
  return rasterCache;
}

function rasterize(scene: FurnitureScene, camera: FurnitureCamera, basis: CameraBasis, frame: RayFrame): Raster {
  const raster = reusedRaster(camera.imageWidthPx * camera.imageHeightPx);
  scene.boxes.forEach((box, index) => {
    for (let face = 0; face < FACES; face += 1) {
      if (isFaceVisible(box, face, frame.origin)) rasterizeFace(raster, frame, camera, basis, box, index, face);
    }
  });
  return raster;
}

// 面の上の 2 つの軸を、箱ごと・面ごとに先に決める。face の軸を除いた 2 つを、箱の長い向き（along）と短い向き（across）に並べる
function surfaceAxesTable(scene: FurnitureScene): Uint8Array {
  const table = new Uint8Array(scene.boxes.length * FACES * SIDES_PER_AXIS);
  scene.boxes.forEach((box, index) => {
    for (let face = 0; face < FACES; face += 1) {
      const normalAxis = axisOfFace(face);
      const [first, second] = otherAxes(normalAxis);
      const firstLength = pick(first, box.max.x, box.max.y, box.max.z) - pick(first, box.min.x, box.min.y, box.min.z);
      const secondLength = pick(second, box.max.x, box.max.y, box.max.z) - pick(second, box.min.x, box.min.y, box.min.z);
      const offset = (index * FACES + face) * SIDES_PER_AXIS;
      table[offset] = firstLength >= secondLength ? first : second;
      table[offset + 1] = firstLength >= secondLength ? second : first;
    }
  });
  return table;
}

// 正弦の表。1 回りを 4,096 に分けた値を持ち、間は線で結ぶ。模様と凹凸の正弦を画素ごとに何度も引くので、表で速くする。
// 表は Math.sin から作るので、同じ版の Node.js なら、どの機械でも同じ値になる
const SINE_STEPS = 4096;
const QUARTER_TURN = 0.25;
const SINE_TABLE = new Float64Array(SINE_STEPS + 1);
for (let step = 0; step <= SINE_STEPS; step += 1) SINE_TABLE[step] = Math.sin((FULL_TURN_RAD * step) / SINE_STEPS);

// turns 回り（1 が 1 回り）の角の正弦
function sineOfTurns(turns: number): number {
  const position = (turns - Math.floor(turns)) * SINE_STEPS;
  const index = Math.floor(position);
  const low = SINE_TABLE[index] ?? 0;
  const high = SINE_TABLE[index + 1] ?? 0;
  return low + (high - low) * (position - index);
}
const cosineOfTurns = (turns: number): number => sineOfTurns(turns + QUARTER_TURN);
const signOf = (value: number): number => (value >= 0 ? 1 : -1);

// 模様の色の倍率。along と across は面の上の長い向きと短い向きの位置（m）
function patternFactor(material: FurnitureMaterial, along: number, across: number): number {
  const { kind, periodM, contrast, phase } = material.pattern;
  if (kind === "none") return 1;
  const phaseTurns = phase / FULL_TURN_RAD;
  const alongTurns = along / periodM + phaseTurns;
  const acrossTurns = across / periodM + phaseTurns;
  switch (kind) {
    case "wood-grain":
      return 1 + contrast * sineOfTurns(acrossTurns + (GRAIN_WAVE_RAD / FULL_TURN_RAD) * sineOfTurns(along / (periodM * GRAIN_STRETCH)));
    case "stripes":
      return 1 + contrast * signOf(sineOfTurns(acrossTurns));
    case "checker":
      return 1 + contrast * signOf(sineOfTurns(alongTurns)) * signOf(sineOfTurns(acrossTurns));
    case "weave":
      return 1 + contrast * sineOfTurns(alongTurns) * sineOfTurns(acrossTurns);
    default: {
      const unreachable: never = kind;
      throw new Error(`知らない模様 ${String(unreachable)}`);
    }
  }
}

// 画素ごとに使い回す、面の色と向き。物を作らずに数だけで計算するため
const surface = { red: 0, green: 0, blue: 0, normal: new Float64Array(AXES) };

// 当たった点の色（模様を掛けた色）と向き（凹凸で傾けた面の向き）を surface に書く
function computeSurface(material: FurnitureMaterial, face: number, alongAxis: number, acrossAxis: number, hit: Vec3): void {
  const along = pick(alongAxis, hit.x, hit.y, hit.z);
  const across = pick(acrossAxis, hit.x, hit.y, hit.z);
  const factor = patternFactor(material, along, across);
  surface.red = clampChannel(material.baseRgb[0] * factor);
  surface.green = clampChannel(material.baseRgb[1] * factor);
  surface.blue = clampChannel(material.baseRgb[BLUE] * factor);
  const { kind, periodM, slope, phase } = material.bump;
  let alongSlope = 0;
  let acrossSlope = 0;
  if (kind !== "none") {
    const acrossTurns = across / periodM + phase / FULL_TURN_RAD;
    const alongTurns = along / periodM + phase / FULL_TURN_RAD;
    alongSlope = kind === "grain" ? 0 : slope * cosineOfTurns(alongTurns) * sineOfTurns(acrossTurns);
    acrossSlope = kind === "grain" ? slope * cosineOfTurns(acrossTurns) : slope * sineOfTurns(alongTurns) * cosineOfTurns(acrossTurns);
  }
  const { normal } = surface;
  normal[axisOfFace(face)] = isLowFace(face) ? -1 : 1;
  normal[alongAxis] = -alongSlope;
  normal[acrossAxis] = -acrossSlope;
  const nx = normal[0] ?? 0;
  const ny = normal[1] ?? 0;
  const nz = normal[Z_AXIS] ?? 0;
  const length = Math.sqrt(nx * nx + ny * ny + nz * nz);
  normal[0] = nx / length;
  normal[1] = ny / length;
  normal[Z_AXIS] = nz / length;
}

// Blinn-Phong の式で、surface の色と向きから写真の色を書く。光線の向き（dx, dy, dz）の逆が、見る人への向き
function writeShaded(rgb: Uint8Array, offset: number, material: FurnitureMaterial, cutoff: number, light: FurnitureLight, dx: number, dy: number, dz: number): void {
  const { normal } = surface;
  const nx = normal[0] ?? 0;
  const ny = normal[1] ?? 0;
  const nz = normal[Z_AXIS] ?? 0;
  const toLight = light.directionToLight;
  const diffuse = Math.max(0, nx * toLight.x + ny * toLight.y + nz * toLight.z);
  const rayLength = Math.sqrt(dx * dx + dy * dy + dz * dz);
  const halfX = toLight.x - dx / rayLength;
  const halfY = toLight.y - dy / rayLength;
  const halfZ = toLight.z - dz / rayLength;
  const facing = Math.max(0, (nx * halfX + ny * halfY + nz * halfZ) / Math.sqrt(halfX * halfX + halfY * halfY + halfZ * halfZ));
  // 照り返しが強さの 1/1000 未満になる向き（cutoff 以下）では、累乗を計算せずに 0 とする（描く時間を縮めるため）
  const specular = diffuse > 0 && facing > cutoff ? material.gloss.specular * facing ** material.gloss.shininess : 0;
  const lit = light.ambient + light.intensity * diffuse;
  const shine = specular * light.intensity * MAX_CHANNEL;
  rgb[offset] = clampChannel(surface.red * lit * light.rgb[0] + shine * light.rgb[0]);
  rgb[offset + 1] = clampChannel(surface.green * lit * light.rgb[1] + shine * light.rgb[1]);
  rgb[offset + BLUE] = clampChannel(surface.blue * lit * light.rgb[BLUE] + shine * light.rgb[BLUE]);
}

// 箱に貼った絵の色を surface に書く。側面は、その面を正面から撮った絵の家具の範囲を、面いっぱいに引き伸ばして貼る。
// 貼った絵は光で塗り直さない（絵を貼っただけの偽物なので、光を変えても色が変わらない）
function computePastedSurface(pasted: PastedFaces, face: number, hit: Vec3, box: FurnitureBox): void {
  const { normal } = surface;
  normal.fill(0);
  normal[axisOfFace(face)] = isLowFace(face) ? -1 : 1;
  const texture = pasted.sides.get(face);
  if (texture === undefined) {
    [surface.red, surface.green, surface.blue] = pasted.capRgb;
    return;
  }
  const { min, max } = box;
  const { rightAxis, cropPx, photo } = texture;
  const faceWidth = Math.abs(rightAxis.x) * (max.x - min.x) + Math.abs(rightAxis.z) * (max.z - min.z);
  const u = ((hit.x - (min.x + max.x) * PIXEL_CENTER) * rightAxis.x + (hit.z - (min.z + max.z) * PIXEL_CENTER) * rightAxis.z) / faceWidth + PIXEL_CENTER;
  const v = (max.y - hit.y) / (max.y - min.y);
  const column = Math.min(cropPx.right, Math.max(cropPx.left, Math.floor(cropPx.left + u * (cropPx.right - cropPx.left + 1))));
  const row = Math.min(cropPx.bottom, Math.max(cropPx.top, Math.floor(cropPx.top + v * (cropPx.bottom - cropPx.top + 1))));
  const offset = (row * photo.widthPx + column) * RGB_CHANNELS;
  surface.red = photo.rgb[offset] ?? 0;
  surface.green = photo.rgb[offset + 1] ?? 0;
  surface.blue = photo.rgb[offset + BLUE] ?? 0;
}

interface Footprint {
  readonly minX: number;
  readonly maxX: number;
  readonly minZ: number;
  readonly maxZ: number;
}

const footprintOf = (scene: FurnitureScene): Footprint => ({
  minX: Math.min(...scene.boxes.map((box) => box.min.x)),
  maxX: Math.max(...scene.boxes.map((box) => box.max.x)),
  minZ: Math.min(...scene.boxes.map((box) => box.min.z)),
  maxZ: Math.max(...scene.boxes.map((box) => box.max.z)),
});

// 背景の色の明るさ（1 が元の色）。足した影は、床の上で家具の足もとの長方形から離れるほど薄くなる
function backgroundShade(shadow: ShadowSpec, origin: Vec3, dx: number, dy: number, dz: number, footprint: Footprint): number {
  if (dy >= 0) return 1;
  const distance = -origin.y / dy;
  const groundX = origin.x + distance * dx - shadow.offsetXM;
  const groundZ = origin.z + distance * dz - shadow.offsetZM;
  const outsideX = Math.max(footprint.minX - groundX, groundX - footprint.maxX, 0);
  const outsideZ = Math.max(footprint.minZ - groundZ, groundZ - footprint.maxZ, 0);
  const ratio = (outsideX * outsideX + outsideZ * outsideZ) / (shadow.softnessM * shadow.softnessM);
  // ぼけの幅の 3 倍より遠い所の影は、濃さの 1/8,000 未満なので 0 とする（描く時間を縮めるため）
  return ratio > SHADOW_REACH_SQUARED ? 1 : 1 - shadow.strength * Math.exp(-ratio);
}

// 画素の並びを 1 色で塗る。最初の 1 画素を書き、書いた所を倍々に写す
function fillRgb(rgb: Uint8Array, color: Rgb): void {
  rgb.set(color, 0);
  for (let filled = RGB_CHANNELS; filled < rgb.length; filled *= DOUBLE) rgb.copyWithin(filled, 0, Math.min(filled, rgb.length - filled));
}

function emptyMaps(pixels: number): TruthMaps {
  return { albedo: new Uint8Array(pixels * RGB_CHANNELS), normals: new Float32Array(pixels * RGB_CHANNELS), materialIndex: new Uint8Array(pixels).fill(NO_MATERIAL) };
}

function writeMaps(maps: TruthMaps, pixel: number, materialIndex: number): void {
  const offset = pixel * RGB_CHANNELS;
  maps.albedo[offset] = surface.red;
  maps.albedo[offset + 1] = surface.green;
  maps.albedo[offset + BLUE] = surface.blue;
  maps.normals.set(surface.normal, offset);
  maps.materialIndex[pixel] = materialIndex;
}

interface ShadeContext {
  readonly scene: FurnitureScene;
  readonly frame: RayFrame;
  readonly raster: Raster;
  readonly axes: Uint8Array;
  readonly cutoffs: readonly number[];
  readonly light: FurnitureLight;
  readonly photo: Photo;
  readonly maps: TruthMaps | null;
  readonly pasted: PastedFaces | undefined;
}

// 画素ごとに使い回す、光線が当たった点
const hit = { x: 0, y: 0, z: 0 };

function shadeFurniturePixel(context: ShadeContext, pixel: number, dx: number, dy: number, dz: number): void {
  const { scene, frame, raster } = context;
  const boxIndex = raster.box[pixel] ?? NO_BOX;
  const box = scene.boxes[boxIndex];
  const material = box === undefined ? undefined : scene.materials[box.material];
  if (box === undefined || material === undefined) throw new RangeError(`箱 ${String(boxIndex)} か、その材料が無い`);
  const distance = raster.depth[pixel] ?? 0;
  hit.x = frame.origin.x + distance * dx;
  hit.y = frame.origin.y + distance * dy;
  hit.z = frame.origin.z + distance * dz;
  const face = raster.face[pixel] ?? 0;
  const offset = pixel * RGB_CHANNELS;
  if (context.pasted === undefined) {
    const axesOffset = (boxIndex * FACES + face) * SIDES_PER_AXIS;
    computeSurface(material, face, context.axes[axesOffset] ?? 0, context.axes[axesOffset + 1] ?? 0, hit);
    writeShaded(context.photo.rgb, offset, material, context.cutoffs[box.material] ?? 0, context.light, dx, dy, dz);
  } else {
    computePastedSurface(context.pasted, face, hit, box);
    context.photo.rgb[offset] = surface.red;
    context.photo.rgb[offset + 1] = surface.green;
    context.photo.rgb[offset + BLUE] = surface.blue;
  }
  if (context.maps !== null) writeMaps(context.maps, pixel, box.material);
}

export function renderFurnitureView(scene: FurnitureScene, viewIndex: number, options: RenderOptions = {}): FurnitureRender {
  const view = scene.views[viewIndex];
  if (view === undefined) throw new RangeError(`向きの番号は 0 から ${String(scene.views.length - 1)}（受け取った値: ${String(viewIndex)}）`);
  const { camera } = view;
  const basis = cameraBasis(camera);
  const frame = rayFrame(camera, basis);
  const raster = rasterize(scene, camera, basis, frame);
  const width = camera.imageWidthPx;
  const pixels = width * camera.imageHeightPx;
  const photo: Photo = { widthPx: width, heightPx: camera.imageHeightPx, rgb: new Uint8Array(pixels * RGB_CHANNELS) };
  const mask = new Uint8Array(pixels);
  const maps = options.withMaps === true ? emptyMaps(pixels) : null;
  const light = options.light === "alternate" ? scene.lights.alternate : scene.lights.photo;
  const context: ShadeContext = { scene, frame, raster, axes: surfaceAxesTable(scene), cutoffs: scene.materials.map((material) => HIGHLIGHT_FLOOR ** (1 / material.gloss.shininess)), light, photo, maps, pasted: options.pasted };
  const footprint = footprintOf(scene);
  const { rgb: backdrop, shadow } = scene.backdrop;
  // 影の無い背景は 1 色なので、先に全部を背景の色で塗る
  if (shadow === null) fillRgb(photo.rgb, backdrop);
  for (let row = 0; row < camera.imageHeightPx; row += 1) {
    for (let column = 0; column < width; column += 1) {
      const pixel = row * width + column;
      const isFurniture = raster.box[pixel] !== NO_BOX;
      if (!isFurniture && shadow === null) continue;
      const dx = frame.first.x + column * frame.column.x + row * frame.row.x;
      const dy = frame.first.y + column * frame.column.y + row * frame.row.y;
      const dz = frame.first.z + column * frame.column.z + row * frame.row.z;
      if (isFurniture) {
        mask[pixel] = 1;
        shadeFurniturePixel(context, pixel, dx, dy, dz);
        continue;
      }
      if (shadow === null) continue;
      const brightness = backgroundShade(shadow, frame.origin, dx, dy, dz, footprint);
      const offset = pixel * RGB_CHANNELS;
      photo.rgb[offset] = clampChannel(backdrop[0] * brightness);
      photo.rgb[offset + 1] = clampChannel(backdrop[1] * brightness);
      photo.rgb[offset + BLUE] = clampChannel(backdrop[BLUE] * brightness);
    }
  }
  return { photo, mask, maps };
}

// 家具の写る画素だけを求める（色は塗らない）。正解の輪郭を作るときに使う
export function renderMask(scene: FurnitureScene, camera: FurnitureCamera): Uint8Array {
  const basis = cameraBasis(camera);
  const raster = rasterize(scene, camera, basis, rayFrame(camera, basis));
  const mask = new Uint8Array(raster.box.length);
  for (let pixel = 0; pixel < mask.length; pixel += 1) mask[pixel] = raster.box[pixel] === NO_BOX ? 0 : 1;
  return mask;
}

// 写った画素の並びから、輪郭の正解（行ごとの区間・面積・外接の長方形）を作る
export function silhouetteFromMask(mask: Uint8Array, widthPx: number, heightPx: number): SilhouetteTruth {
  const runs: [number, number, number][] = [];
  let areaPx = 0;
  const bounds = { left: widthPx, top: heightPx, right: -1, bottom: -1 };
  for (let row = 0; row < heightPx; row += 1) {
    let start = -1;
    for (let column = 0; column <= widthPx; column += 1) {
      const isInside = column < widthPx && mask[row * widthPx + column] === 1;
      if (isInside && start < 0) start = column;
      if (isInside || start < 0) continue;
      runs.push([row, start, column]);
      areaPx += column - start;
      bounds.left = Math.min(bounds.left, start);
      bounds.right = Math.max(bounds.right, column - 1);
      bounds.top = Math.min(bounds.top, row);
      bounds.bottom = row;
      start = -1;
    }
  }
  return { areaPx, boundsPx: bounds, runs };
}

export function maskFromSilhouette(silhouette: SilhouetteTruth, widthPx: number, heightPx: number): Uint8Array {
  const mask = new Uint8Array(widthPx * heightPx);
  for (const [row, start, end] of silhouette.runs) mask.fill(1, row * widthPx + start, row * widthPx + end);
  return mask;
}
