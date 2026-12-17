// 部品の寸法の正解を、立体の断面から測る（Issue #59）。手で数を書かず、目録の切り方の指定（partCuts）から式で出す。
// 切り方の指定は、部品ごとに「高さの範囲」と「平面の範囲（X と Z）」の 3 つ。座標は家具の座標（mm）で、測る式は部品で決まる。
//   天板の厚み（topThicknessM）: 平面の範囲に 5×5 本の縦の光線を通し、高さの範囲の中で当たった面の、いちばん上といちばん下の差。25 本の中央値
//   座面の高さ（seatHeightM）: 同じ 25 本の光線の、高さの範囲の中でいちばん上に当たった面の高さ。25 本の中央値
//   脚の太さ（legThicknessM）: 高さの範囲を 5 等分した中央の高さで横に切り、平面の範囲の中の断面の、X の幅と Z の幅の小さい方。5 つの中央値
// 光線が何にも当たらない所と、断面が範囲に無い高さは数えない。数えた数（samples）と、最小と最大も一緒に返す。
import type { PartKey, PartMeasurement, RenderPrimitive } from "./furniture-types.ts";

export interface PartCut {
  readonly part: PartKey;
  readonly heightMm: readonly [number, number];
  readonly xMm: readonly [number, number];
  readonly zMm: readonly [number, number];
}

const MM_PER_M = 1000;
const GRID = 5;
const HALF = 0.5;
const XYZ = 3;

interface Geometry {
  readonly primitives: readonly Pick<RenderPrimitive, "positions" | "indices">[];
}

const median = (values: readonly number[]): number => {
  const sorted = [...values].sort((a, b) => a - b);
  const middle = Math.floor(sorted.length / 2);
  if (sorted.length % 2 === 1) return sorted[middle] ?? Number.NaN;
  return ((sorted[middle - 1] ?? Number.NaN) + (sorted[middle] ?? Number.NaN)) * HALF;
};

// 点 (x, z) を通る縦の光線が当たる面の高さ（m）を全部返す
export function verticalHits(geometry: Geometry, x: number, z: number): number[] {
  const hits: number[] = [];
  for (const { positions: p, indices } of geometry.primitives) {
    for (let at = 0; at < indices.length; at += XYZ) {
      const a = (indices[at] ?? 0) * XYZ;
      const b = (indices[at + 1] ?? 0) * XYZ;
      const c = (indices[at + 2] ?? 0) * XYZ;
      const ax = p[a] ?? 0;
      const az = p[a + 2] ?? 0;
      const bx = p[b] ?? 0;
      const bz = p[b + 2] ?? 0;
      const cx = p[c] ?? 0;
      const cz = p[c + 2] ?? 0;
      if ((x < ax && x < bx && x < cx) || (x > ax && x > bx && x > cx) || (z < az && z < bz && z < cz) || (z > az && z > bz && z > cz)) continue;
      const denominator = (bz - cz) * (ax - cx) + (cx - bx) * (az - cz);
      if (denominator === 0) continue;
      const l0 = ((bz - cz) * (x - cx) + (cx - bx) * (z - cz)) / denominator;
      const l1 = ((cz - az) * (x - cx) + (ax - cx) * (z - cz)) / denominator;
      const l2 = 1 - l0 - l1;
      if (l0 < 0 || l1 < 0 || l2 < 0) continue;
      hits.push(l0 * (p[a + 1] ?? 0) + l1 * (p[b + 1] ?? 0) + l2 * (p[c + 1] ?? 0));
    }
  }
  return hits;
}

// 軸 axis（0 が X、1 が Y、2 が Z）の値 value（m）の平面で切った断面の線分。残る 2 つの軸の値を、軸の番号の順に
// [u0, v0, u1, v1] と並べる（Y で切れば X と Z、Z で切れば X と Y）
export function planeSection(geometry: Geometry, axis: 0 | 1 | 2, value: number): number[] {
  const first = axis === 0 ? 1 : 0;
  const second = axis === 2 ? 1 : 2;
  const segments: number[] = [];
  for (const { positions: p, indices } of geometry.primitives) {
    for (let at = 0; at < indices.length; at += XYZ) {
      const corners = [indices[at] ?? 0, indices[at + 1] ?? 0, indices[at + 2] ?? 0];
      const crossing: number[] = [];
      for (let edge = 0; edge < XYZ; edge += 1) {
        const from = (corners[edge] ?? 0) * XYZ;
        const to = (corners[(edge + 1) % XYZ] ?? 0) * XYZ;
        const fromValue = p[from + axis] ?? 0;
        const toValue = p[to + axis] ?? 0;
        if ((fromValue - value) * (toValue - value) >= 0) continue;
        const f = (value - fromValue) / (toValue - fromValue);
        crossing.push(
          (p[from + first] ?? 0) + f * ((p[to + first] ?? 0) - (p[from + first] ?? 0)),
          (p[from + second] ?? 0) + f * ((p[to + second] ?? 0) - (p[from + second] ?? 0)),
        );
      }
      if (crossing.length === 4) segments.push(...crossing);
    }
  }
  return segments;
}

// 高さ y（m）で横に切った断面の線分。[x0, z0, x1, z1] の並び（m）
function horizontalSection(geometry: Geometry, y: number): number[] {
  return planeSection(geometry, 1, y);
}

const inRange = (value: number, range: readonly [number, number]): boolean => value >= range[0] && value <= range[1];

// 平面の範囲の 5×5 のマスの中心（m）
function rayGrid(cut: PartCut): (readonly [number, number])[] {
  const points: (readonly [number, number])[] = [];
  for (let i = 0; i < GRID; i += 1) {
    for (let j = 0; j < GRID; j += 1) {
      const x = cut.xMm[0] + ((cut.xMm[1] - cut.xMm[0]) * (i + HALF)) / GRID;
      const z = cut.zMm[0] + ((cut.zMm[1] - cut.zMm[0]) * (j + HALF)) / GRID;
      points.push([x / MM_PER_M, z / MM_PER_M]);
    }
  }
  return points;
}

function rayValues(geometry: Geometry, cut: PartCut): number[] {
  const low = cut.heightMm[0] / MM_PER_M;
  const high = cut.heightMm[1] / MM_PER_M;
  const values: number[] = [];
  for (const [x, z] of rayGrid(cut)) {
    const hits = verticalHits(geometry, x, z).filter((y) => y >= low && y <= high);
    if (hits.length === 0) continue;
    const top = Math.max(...hits);
    if (cut.part === "seatHeightM") values.push(top);
    else if (hits.length >= 2) values.push(top - Math.min(...hits));
  }
  return values;
}

// 断面の、平面の範囲に入る点の、X の幅と Z の幅の小さい方（m）。範囲に点が無ければ null
function sectionThickness(segments: readonly number[], cut: Pick<PartCut, "xMm" | "zMm">): number | null {
  const xRange = [cut.xMm[0] / MM_PER_M, cut.xMm[1] / MM_PER_M] as const;
  const zRange = [cut.zMm[0] / MM_PER_M, cut.zMm[1] / MM_PER_M] as const;
  let minX = Number.POSITIVE_INFINITY;
  let maxX = Number.NEGATIVE_INFINITY;
  let minZ = Number.POSITIVE_INFINITY;
  let maxZ = Number.NEGATIVE_INFINITY;
  for (let at = 0; at < segments.length; at += 2) {
    const x = segments[at] ?? 0;
    const z = segments[at + 1] ?? 0;
    if (!inRange(x, xRange) || !inRange(z, zRange)) continue;
    minX = Math.min(minX, x);
    maxX = Math.max(maxX, x);
    minZ = Math.min(minZ, z);
    maxZ = Math.max(maxZ, z);
  }
  if (minX > maxX) return null;
  return Math.min(maxX - minX, maxZ - minZ);
}

// 脚を切る 5 つの高さ（m）
function sectionHeights(cut: PartCut): number[] {
  return Array.from({ length: GRID }, (_, i) => (cut.heightMm[0] + ((cut.heightMm[1] - cut.heightMm[0]) * (i + HALF)) / GRID) / MM_PER_M);
}

function sectionValues(geometry: Geometry, cut: PartCut): number[] {
  return sectionHeights(cut)
    .map((y) => sectionThickness(horizontalSection(geometry, y), cut))
    .filter((value) => value !== null);
}

// 切り方の指定 1 つで部品を測る。数えた値が 1 つも無ければ null
export function measurePart(geometry: Geometry, cut: PartCut): PartMeasurement | null {
  const values = cut.part === "legThicknessM" ? sectionValues(geometry, cut) : rayValues(geometry, cut);
  if (values.length === 0) return null;
  return {
    part: cut.part,
    heightMm: cut.heightMm,
    xMm: cut.xMm,
    zMm: cut.zMm,
    valueM: median(values),
    samples: values.length,
    minM: Math.min(...values),
    maxM: Math.max(...values),
  };
}
