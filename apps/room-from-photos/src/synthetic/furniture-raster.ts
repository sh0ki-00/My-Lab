// 三角形を画素に塗る（Issue #59）。GPU も外の部品も使わない、CPU の走査。
// 頂点の位置は 1/256 画素の格子に丸めた整数で持ち、辺の式（edge function）を整数のまま計算する。
// 辺の上に中心が乗る画素は、向きで決めた片方の三角形だけが取る（上と左の決まりと同じ考え）。
// 隣り合う三角形の継ぎ目に、すき間も二重塗りも出ない。どの機械でも、同じ入力なら同じ画素を塗る。
import type { RenderPrimitive } from "./furniture-types.ts";
import type { Vec3 } from "./room-types.ts";

// 1 画素を 256 に分けた格子
export const SUBPIXEL = 256;
const HALF_SUBPIXEL = SUBPIXEL / 2;
const XYZ = 3;
// カメラのすぐ前（m）より近い頂点を持つ三角形は塗らない
const NEAR_M = 1e-3;

// 画素の番号・深さの鍵（大きいほど手前）・2 番目と 3 番目の頂点の重み（画面の上の値）を受け取る
export type FragmentVisitor = (pixel: number, key: number, l1: number, l2: number) => void;

// 1 行の中で、辺の式 1 本が正（0 は取る側なら 0 も）になる列の範囲を、span に狭めて書く。
// 割り算で見積もり、1 列広げる。丸めの誤差で内の画素を飛ばさず、塗るかどうかは呼ぶ側の整数の式で決める
const span = { first: 0, last: 0 };
function narrowSpan(rowValue: number, bias: number, stepX: number, minX: number): void {
  if (stepX > 0) span.first = Math.max(span.first, minX + Math.floor((-bias - rowValue) / stepX) - 1);
  else if (stepX < 0) span.last = Math.min(span.last, minX + Math.ceil((-bias - rowValue) / stepX) + 1);
  else if (rowValue + bias < 0) span.last = span.first - 1;
}

// 1 つの三角形を塗る。x と y は格子の整数、k は頂点ごとの深さの鍵。重みは渡した頂点の順で返す
export function rasterTriangle(
  ax: number,
  ay: number,
  bx: number,
  by: number,
  cx: number,
  cy: number,
  ka: number,
  kb: number,
  kc: number,
  widthPx: number,
  heightPx: number,
  visit: FragmentVisitor,
): void {
  let x1 = bx;
  let y1 = by;
  let k1 = kb;
  let x2 = cx;
  let y2 = cy;
  let k2 = kc;
  let area = (x1 - ax) * (y2 - ay) - (y1 - ay) * (x2 - ax);
  if (area === 0) return;
  const swapped = area < 0;
  if (swapped) {
    x1 = cx;
    y1 = cy;
    k1 = kc;
    x2 = bx;
    y2 = by;
    k2 = kb;
    area = -area;
  }
  const minX = Math.max(0, Math.ceil((Math.min(ax, x1, x2) - HALF_SUBPIXEL) / SUBPIXEL));
  const maxX = Math.min(widthPx - 1, Math.floor((Math.max(ax, x1, x2) - HALF_SUBPIXEL) / SUBPIXEL));
  const minY = Math.max(0, Math.ceil((Math.min(ay, y1, y2) - HALF_SUBPIXEL) / SUBPIXEL));
  const maxY = Math.min(heightPx - 1, Math.floor((Math.max(ay, y1, y2) - HALF_SUBPIXEL) / SUBPIXEL));
  if (minX > maxX || minY > maxY) return;
  // 辺 a→b の式 E = (bx - ax)(py - ay) - (by - ay)(px - ax)。三角形の内では 3 本とも正
  // 0（中心が辺の上）のときは、下向きの辺と、水平で左向きの辺だけが取る
  const bias = (dx: number, dy: number): number => (dy > 0 || (dy === 0 && dx < 0) ? 0 : -1);
  const d0x = x2 - x1;
  const d0y = y2 - y1;
  const d1x = ax - x2;
  const d1y = ay - y2;
  const d2x = x1 - ax;
  const d2y = y1 - ay;
  const b0 = bias(d0x, d0y);
  const b1 = bias(d1x, d1y);
  const b2 = bias(d2x, d2y);
  const px = minX * SUBPIXEL + HALF_SUBPIXEL;
  const py = minY * SUBPIXEL + HALF_SUBPIXEL;
  let row0 = d0x * (py - y1) - d0y * (px - x1);
  let row1 = d1x * (py - y2) - d1y * (px - x2);
  let row2 = d2x * (py - ay) - d2y * (px - ax);
  const stepX0 = -d0y * SUBPIXEL;
  const stepX1 = -d1y * SUBPIXEL;
  const stepX2 = -d2y * SUBPIXEL;
  const stepY0 = d0x * SUBPIXEL;
  const stepY1 = d1x * SUBPIXEL;
  const stepY2 = d2x * SUBPIXEL;
  const inverseArea = 1 / area;
  for (let row = minY; row <= maxY; row += 1) {
    // 行の中で 3 本の式が正になる列の範囲を見積もってから、1 列ずつ確かめる
    span.first = minX;
    span.last = maxX;
    narrowSpan(row0, b0, stepX0, minX);
    narrowSpan(row1, b1, stepX1, minX);
    narrowSpan(row2, b2, stepX2, minX);
    const { first, last } = span;
    const skipped = first - minX;
    let e0 = row0 + skipped * stepX0;
    let e1 = row1 + skipped * stepX1;
    let e2 = row2 + skipped * stepX2;
    const rowStart = row * widthPx;
    for (let column = first; column <= last; column += 1, e0 += stepX0, e1 += stepX1, e2 += stepX2) {
      if (e0 + b0 < 0 || e1 + b1 < 0 || e2 + b2 < 0) continue;
      const l1 = e1 * inverseArea;
      const l2 = e2 * inverseArea;
      const key = (1 - l1 - l2) * ka + l1 * k1 + l2 * k2;
      // 頂点を入れ替えて塗ったときは、重みを渡された頂点の順に戻す
      visit(rowStart + column, key, swapped ? l2 : l1, swapped ? l1 : l2);
    }
    row0 += stepY0;
    row1 += stepY1;
    row2 += stepY2;
  }
}

// 写す枠。遠近の投影（カメラ）と、平行の投影（主光から見た影の地図）の両方に使う
export interface ProjectionFrame {
  readonly origin: Vec3;
  readonly right: Vec3;
  readonly up: Vec3;
  readonly forward: Vec3;
  // 遠近なら焦点の画素数。平行なら 1m あたりの画素数
  readonly scalePx: number;
  readonly centerPx: { readonly x: number; readonly y: number };
  readonly perspective: boolean;
}

// 頂点を写した結果。x と y は格子の整数、key は深さの鍵（遠近なら 1/奥行き、平行なら -奥行き）。
// depth は前向きの奥行き（m）。写せない頂点（カメラの後ろ）は valid が 0
export interface ProjectedVertices {
  readonly x: Float64Array;
  readonly y: Float64Array;
  readonly key: Float64Array;
  readonly depth: Float64Array;
  readonly valid: Uint8Array;
}

export function projectVertices(positions: Float32Array, frame: ProjectionFrame): ProjectedVertices {
  const count = positions.length / XYZ;
  const x = new Float64Array(count);
  const y = new Float64Array(count);
  const key = new Float64Array(count);
  const depth = new Float64Array(count);
  const valid = new Uint8Array(count);
  const { origin, right, up, forward, scalePx, centerPx, perspective } = frame;
  for (let v = 0; v < count; v += 1) {
    const dx = (positions[v * XYZ] ?? 0) - origin.x;
    const dy = (positions[v * XYZ + 1] ?? 0) - origin.y;
    const dz = (positions[v * XYZ + 2] ?? 0) - origin.z;
    const cx = dx * right.x + dy * right.y + dz * right.z;
    const cy = dx * up.x + dy * up.y + dz * up.z;
    const cz = dx * forward.x + dy * forward.y + dz * forward.z;
    depth[v] = cz;
    if (perspective && cz <= NEAR_M) continue;
    const scale = perspective ? scalePx / cz : scalePx;
    x[v] = Math.round((centerPx.x + cx * scale) * SUBPIXEL);
    y[v] = Math.round((centerPx.y - cy * scale) * SUBPIXEL);
    key[v] = perspective ? 1 / cz : -cz;
    valid[v] = 1;
  }
  return { x, y, key, depth, valid };
}

// 三角形を 1 つずつ塗る。select が false を返す三角形は飛ばす
export function rasterPrimitive(
  primitive: RenderPrimitive,
  projected: ProjectedVertices,
  widthPx: number,
  heightPx: number,
  onTriangle: (triangle: number) => FragmentVisitor | null,
): void {
  const { indices } = primitive;
  const { x, y, key, valid } = projected;
  for (let at = 0, triangle = 0; at < indices.length; at += XYZ, triangle += 1) {
    const a = indices[at] ?? 0;
    const b = indices[at + 1] ?? 0;
    const c = indices[at + 2] ?? 0;
    if (valid[a] !== 1 || valid[b] !== 1 || valid[c] !== 1) continue;
    const visit = onTriangle(triangle);
    if (visit === null) continue;
    rasterTriangle(x[a] ?? 0, y[a] ?? 0, x[b] ?? 0, y[b] ?? 0, x[c] ?? 0, y[c] ?? 0, key[a] ?? 0, key[b] ?? 0, key[c] ?? 0, widthPx, heightPx, visit);
  }
}
