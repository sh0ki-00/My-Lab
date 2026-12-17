// 影を作る（Issue #59）。2 つある。
// 1. 家具が自分に落とす影: 主光から見た深さの地図（shadow map）を作り、描く点が地図より奥なら影にする。縁は 4×4 の重みで柔らかくする。
// 2. 足した影（床の影）: 主光の向きで三角形を床（Y = 0）に写して塗り、2 つの幅でぼかして重ねる。足もとは濃く、離れると薄くなる。
// どちらも家具と光が同じなら同じなので、作った物を覚えておき、8 方向で使い回す。
import { rasterPrimitive, projectVertices, type FragmentVisitor, type ProjectionFrame } from "./furniture-raster.ts";
import type { Bounds, DirectionalLight, RenderModel, ShadowSpec } from "./furniture-types.ts";
import type { Vec3 } from "./room-types.ts";

const SHADOW_MAP_PX = 1024;
const XYZ = 3;
const HALF = 0.5;
// 深さの比べに足す余裕（地図の 1 画素の幅の倍数）。自分の面が自分に影を落とす縞を防ぐ
const DEPTH_BIAS_TEXELS = 2;
const NORMAL_OFFSET_TEXELS = 1.5;
// 4×4 の重みの合計（端の列と行の端数を足すと 3×3 の 9 画素分になる）
const KERNEL_WEIGHT = 9;
// 床の影の地図の 1 マス（m）と、ぼかしの外の余白（ぼかしの幅の倍数）
const GROUND_CELL_M = 0.005;
const GROUND_MARGIN_SOFTNESS = 3;
// 足した影は、狭いぼかし（足もとの濃い影）と広いぼかし（柔らかい影）を重ねる
const TIGHT_SOFTNESS_RATIO = 0.2;
const TIGHT_WEIGHT = 0.55;
const BOX_PASSES = 3;
// 3 回の箱のぼかしの分散は、3 ×（幅² - 1）/ 12。標準偏差 s に合う幅は √(4s² + 1)
const BOX_VARIANCE_FACTOR = 4;
// 影を落とさない材質: 不透明度がこの値より小さい BLEND（ガラス）
export const COVERAGE_ALPHA = 0.5;

const cross = (a: Vec3, b: Vec3): Vec3 => ({ x: a.y * b.z - a.z * b.y, y: a.z * b.x - a.x * b.z, z: a.x * b.y - a.y * b.x });
const normalize = (a: Vec3): Vec3 => {
  const length = Math.hypot(a.x, a.y, a.z);
  return { x: a.x / length, y: a.y / length, z: a.z / length };
};

// 影を落とす三角形を持つか。BLEND で不透明度が小さい材質（ガラス）は落とさない
const castsShadow = (model: RenderModel, materialIndex: number): boolean => {
  const material = model.materials[materialIndex];
  if (material === undefined) return false;
  return !(material.alphaMode === "BLEND" && material.baseColorFactor[XYZ] < COVERAGE_ALPHA);
};

export interface ShadowMap {
  readonly frame: ProjectionFrame;
  readonly sizePx: number;
  readonly texelM: number;
  // 鍵は -奥行き（大きいほど光に近い）。何も無い画素は -Infinity
  readonly keys: Float64Array;
}

function lightFrame(model: RenderModel, light: DirectionalLight): { readonly frame: ProjectionFrame; readonly texelM: number } {
  const { min, max } = model.bounds;
  const center = { x: (min.x + max.x) * HALF, y: (min.y + max.y) * HALF, z: (min.z + max.z) * HALF };
  const radius = Math.hypot(max.x - min.x, max.y - min.y, max.z - min.z) * HALF;
  const forward = { x: -light.directionToLight.x, y: -light.directionToLight.y, z: -light.directionToLight.z };
  const helper = Math.abs(forward.y) > Math.abs(forward.x) ? { x: 1, y: 0, z: 0 } : { x: 0, y: 1, z: 0 };
  const right = normalize(cross(helper, forward));
  const up = cross(forward, right);
  const scalePx = SHADOW_MAP_PX / (2 * radius);
  return {
    frame: { origin: center, right, up, forward, scalePx, centerPx: { x: SHADOW_MAP_PX * HALF, y: SHADOW_MAP_PX * HALF }, perspective: false },
    texelM: 1 / scalePx,
  };
}

function buildShadowMap(model: RenderModel, light: DirectionalLight): ShadowMap {
  const { frame, texelM } = lightFrame(model, light);
  const keys = new Float64Array(SHADOW_MAP_PX * SHADOW_MAP_PX).fill(Number.NEGATIVE_INFINITY);
  const write: FragmentVisitor = (pixel, key) => {
    if (key > (keys[pixel] ?? 0)) keys[pixel] = key;
  };
  for (const primitive of model.primitives) {
    if (!castsShadow(model, primitive.material)) continue;
    rasterPrimitive(primitive, projectVertices(primitive.positions, frame), SHADOW_MAP_PX, SHADOW_MAP_PX, () => write);
  }
  return { frame, sizePx: SHADOW_MAP_PX, texelM, keys };
}

const shadowMaps = new WeakMap<RenderModel, Map<DirectionalLight, ShadowMap>>();

export function shadowMapFor(model: RenderModel, light: DirectionalLight): ShadowMap {
  let byLight = shadowMaps.get(model);
  if (byLight === undefined) {
    byLight = new Map();
    shadowMaps.set(model, byLight);
  }
  const found = byLight.get(light);
  if (found !== undefined) return found;
  const made = buildShadowMap(model, light);
  byLight.set(light, made);
  return made;
}

// 点 (x, y, z)（法線 (nx, ny, nz)）が主光から見える割合。0 が影、1 が日なた
export function lightVisibility(map: ShadowMap, x: number, y: number, z: number, nx: number, ny: number, nz: number): number {
  const { frame, sizePx, texelM, keys } = map;
  const offset = texelM * NORMAL_OFFSET_TEXELS;
  const dx = x + nx * offset - frame.origin.x;
  const dy = y + ny * offset - frame.origin.y;
  const dz = z + nz * offset - frame.origin.z;
  const sx = frame.centerPx.x + (dx * frame.right.x + dy * frame.right.y + dz * frame.right.z) * frame.scalePx - HALF;
  const sy = frame.centerPx.y - (dx * frame.up.x + dy * frame.up.y + dz * frame.up.z) * frame.scalePx - HALF;
  // 鍵は大きいほど光に近い。余裕は光の側へ足し、地図の自分の面より奥と判定しないようにする
  const key = -(dx * frame.forward.x + dy * frame.forward.y + dz * frame.forward.z) + texelM * DEPTH_BIAS_TEXELS;
  const x0 = Math.floor(sx);
  const y0 = Math.floor(sy);
  const fx = sx - x0;
  const fy = sy - y0;
  // 4×4 の画素を、端の列と行だけ端数の重みにして足す（3×3 の範囲を双線形にずらした形）
  let lit = 0;
  for (let j = -1; j <= 2; j += 1) {
    const wy = j === -1 ? 1 - fy : j === 2 ? fy : 1;
    const row = y0 + j;
    for (let i = -1; i <= 2; i += 1) {
      const wx = i === -1 ? 1 - fx : i === 2 ? fx : 1;
      const column = x0 + i;
      const isInside = column >= 0 && column < sizePx && row >= 0 && row < sizePx;
      const stored = isInside ? (keys[row * sizePx + column] ?? Number.NEGATIVE_INFINITY) : Number.NEGATIVE_INFINITY;
      if (stored <= key) lit += wx * wy;
    }
  }
  return lit / KERNEL_WEIGHT;
}

// ---- 床の影 ----

export interface GroundShadow {
  readonly minX: number;
  readonly minZ: number;
  readonly cellM: number;
  readonly columns: number;
  readonly rows: number;
  // 0〜1 の影の濃さ（1 が真っ黒の影の所）
  readonly density: Float32Array;
}

// 1 本の並び（start から stride おきに count 個）を、幅 2 × radius + 1 の箱でぼかして target に書く。端の外は端の値
function blurLine(source: Float32Array, target: Float32Array, start: number, stride: number, count: number, radius: number): void {
  const width = 2 * radius + 1;
  const at = (index: number): number => source[start + Math.min(count - 1, Math.max(0, index)) * stride] ?? 0;
  let sum = 0;
  for (let k = -radius; k <= radius; k += 1) sum += at(k);
  for (let index = 0; index < count; index += 1) {
    target[start + index * stride] = sum / width;
    sum += at(index + radius + 1) - at(index - radius);
  }
}

function boxBlur(source: Float32Array, columns: number, rows: number, radius: number): Float32Array {
  if (radius <= 0) return Float32Array.from(source);
  let current = Float32Array.from(source);
  for (let pass = 0; pass < BOX_PASSES; pass += 1) {
    const horizontal = new Float32Array(current.length);
    for (let row = 0; row < rows; row += 1) blurLine(current, horizontal, row * columns, 1, columns, radius);
    const vertical = new Float32Array(current.length);
    for (let column = 0; column < columns; column += 1) blurLine(horizontal, vertical, column, columns, rows, radius);
    current = vertical;
  }
  return current;
}

const blurRadiusCells = (softnessM: number): number => Math.round((Math.sqrt(BOX_VARIANCE_FACTOR * (softnessM / GROUND_CELL_M) ** 2 + 1) - 1) * HALF);

function buildGroundShadow(model: RenderModel, light: DirectionalLight, spec: ShadowSpec): GroundShadow {
  const toLight = light.directionToLight;
  // 点 P を光の向きに沿って床へ写す: P - L × (P.y / L.y)
  const ground = (x: number, y: number, z: number): readonly [number, number] => [x - (toLight.x * y) / toLight.y, z - (toLight.z * y) / toLight.y];
  const { min, max } = model.bounds;
  const corners = [min.x, max.x].flatMap((x) => [min.y, max.y].flatMap((y) => [min.z, max.z].map((z) => ground(x, y, z))));
  const margin = spec.softnessM * GROUND_MARGIN_SOFTNESS;
  const minX = Math.min(...corners.map(([x]) => x)) - margin;
  const maxX = Math.max(...corners.map(([x]) => x)) + margin;
  const minZ = Math.min(...corners.map(([, z]) => z)) - margin;
  const maxZ = Math.max(...corners.map(([, z]) => z)) + margin;
  const columns = Math.ceil((maxX - minX) / GROUND_CELL_M);
  const rows = Math.ceil((maxZ - minZ) / GROUND_CELL_M);
  const occupied = new Float32Array(columns * rows);
  // 床の地図を、真上から見た平行の写し方で塗る。右が +X、下が +Z
  const frame: ProjectionFrame = {
    origin: { x: minX, y: 0, z: minZ },
    right: { x: 1, y: 0, z: 0 },
    up: { x: 0, y: 0, z: -1 },
    forward: { x: 0, y: -1, z: 0 },
    scalePx: 1 / GROUND_CELL_M,
    centerPx: { x: 0, y: 0 },
    perspective: false,
  };
  const mark: FragmentVisitor = (pixel) => {
    occupied[pixel] = 1;
  };
  for (const primitive of model.primitives) {
    if (!castsShadow(model, primitive.material)) continue;
    const flattened = new Float32Array(primitive.positions.length);
    for (let at = 0; at < flattened.length; at += XYZ) {
      const [gx, gz] = ground(primitive.positions[at] ?? 0, primitive.positions[at + 1] ?? 0, primitive.positions[at + 2] ?? 0);
      flattened[at] = gx;
      flattened[at + 2] = gz;
    }
    rasterPrimitive(primitive, projectVertices(flattened, frame), columns, rows, () => mark);
  }
  const tight = boxBlur(occupied, columns, rows, blurRadiusCells(spec.softnessM * TIGHT_SOFTNESS_RATIO));
  const wide = boxBlur(occupied, columns, rows, blurRadiusCells(spec.softnessM));
  const density = new Float32Array(occupied.length);
  for (let cell = 0; cell < density.length; cell += 1) density[cell] = TIGHT_WEIGHT * (tight[cell] ?? 0) + (1 - TIGHT_WEIGHT) * (wide[cell] ?? 0);
  return { minX, minZ, cellM: GROUND_CELL_M, columns, rows, density };
}

const groundShadows = new WeakMap<RenderModel, Map<string, GroundShadow>>();

export function groundShadowFor(model: RenderModel, light: DirectionalLight, spec: ShadowSpec): GroundShadow {
  let byKey = groundShadows.get(model);
  if (byKey === undefined) {
    byKey = new Map();
    groundShadows.set(model, byKey);
  }
  const { x, y, z } = light.directionToLight;
  const key = [x, y, z, spec.softnessM].join(",");
  const found = byKey.get(key);
  if (found !== undefined) return found;
  const made = buildGroundShadow(model, light, spec);
  byKey.set(key, made);
  return made;
}

// 床の影が見える範囲（家具の座標、Y は 0）。影の濃さ × strength が minDarkening 以上のマスを包む箱。見える所が無ければ null。
// 撮る距離を決めるときに、家具と一緒に枠に入れる
export function visibleGroundShadowBounds(shadow: GroundShadow, strength: number, minDarkening: number): Bounds | null {
  let first = { column: shadow.columns, row: shadow.rows };
  let last = { column: -1, row: -1 };
  shadow.density.forEach((value, cell) => {
    if (value * strength < minDarkening) return;
    const column = cell % shadow.columns;
    const row = Math.floor(cell / shadow.columns);
    first = { column: Math.min(first.column, column), row: Math.min(first.row, row) };
    last = { column: Math.max(last.column, column), row: Math.max(last.row, row) };
  });
  if (last.column < 0) return null;
  return {
    min: { x: shadow.minX + first.column * shadow.cellM, y: 0, z: shadow.minZ + first.row * shadow.cellM },
    max: { x: shadow.minX + (last.column + 1) * shadow.cellM, y: 0, z: shadow.minZ + (last.row + 1) * shadow.cellM },
  };
}

// 床の点 (x, z) の影の濃さ（双線形の補間）。地図の外は 0
export function groundDensity(shadow: GroundShadow, x: number, z: number): number {
  const sx = (x - shadow.minX) / shadow.cellM - HALF;
  const sz = (z - shadow.minZ) / shadow.cellM - HALF;
  const x0 = Math.floor(sx);
  const z0 = Math.floor(sz);
  if (x0 < 0 || z0 < 0 || x0 + 1 >= shadow.columns || z0 + 1 >= shadow.rows) return 0;
  const fx = sx - x0;
  const fz = sz - z0;
  const at = z0 * shadow.columns + x0;
  const { density, columns } = shadow;
  return (
    (density[at] ?? 0) * (1 - fx) * (1 - fz) +
    (density[at + 1] ?? 0) * fx * (1 - fz) +
    (density[at + columns] ?? 0) * (1 - fx) * fz +
    (density[at + columns + 1] ?? 0) * fx * fz
  );
}

