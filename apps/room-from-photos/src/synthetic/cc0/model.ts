// glTF の木を平らにして、家具の座標に移す（Issue #59）。敷物の板もここで作り、立体と同じ形で返す。
// 家具の座標（furniture-types.ts）: 床の中央が原点、X が幅（右が正）、Y が高さ（上が正）、Z が奥行き（正面が正）、単位 m。
// glTF も Y が上・単位 m・正面が +Z なので、向きは変えず、外形の箱の底の中央を原点に動かすだけにする。
import type { Vec3 } from "../room-types.ts";
import type { GltfImage, GltfMaterial, GltfModel, Mat4 } from "./gltf.ts";
import { multiply } from "./gltf.ts";
import type { Cc0Asset, FrontYawDeg } from "./manifest.ts";

// 1 つのプリミティブを、ノードの変換を掛けた後の座標で持つ。属性の並べ方は GltfPrimitive と同じ
export interface WorldPrimitive {
  readonly nodeName: string;
  readonly meshName: string;
  readonly positions: Float32Array;
  readonly normals: Float32Array | null;
  readonly tangents: Float32Array | null;
  readonly texcoords0: Float32Array | null;
  readonly texcoords1: Float32Array | null;
  readonly indices: Uint32Array;
  readonly material: number | null;
}

export interface Bounds {
  readonly min: Vec3;
  readonly max: Vec3;
}

// 描く層が受け取る形。立体も敷物もこの形にそろえる。images[].uri は目録のファイルの相対パス
export interface Cc0Model {
  readonly id: string;
  readonly kind: Cc0Asset["kind"];
  readonly primitives: readonly WorldPrimitive[];
  readonly materials: readonly GltfMaterial[];
  readonly images: readonly GltfImage[];
  readonly bounds: Bounds;
  // arm の模様の赤を遮蔽として結ぶか（目録の shape.armOcclusion）。敷物の板は arm を持たないので false
  readonly armOcclusion: boolean;
}

const transformPoint = (m: Mat4, x: number, y: number, z: number): readonly [number, number, number] => [
  (m[0] ?? 0) * x + (m[4] ?? 0) * y + (m[8] ?? 0) * z + (m[12] ?? 0),
  (m[1] ?? 0) * x + (m[5] ?? 0) * y + (m[9] ?? 0) * z + (m[13] ?? 0),
  (m[2] ?? 0) * x + (m[6] ?? 0) * y + (m[10] ?? 0) * z + (m[14] ?? 0),
];

// 左上 3×3 の行列式。負なら面が裏返るので、三角形の回り順を逆にする
function determinant3(m: Mat4): number {
  const a = (i: number): number => m[i] ?? 0;
  return a(0) * (a(5) * a(10) - a(9) * a(6)) - a(4) * (a(1) * a(10) - a(9) * a(2)) + a(8) * (a(1) * a(6) - a(5) * a(2));
}

// 法線に掛ける行列（左上 3×3 の逆の転置）を、余因子で作る。長さは後で 1 に戻すので、行列式では割らない
function normalMatrix(m: Mat4): readonly number[] {
  // m は列優先なので、M[行 i][列 j] = m[j * 4 + i]。返すのは余因子の行列 C（行優先）で、C = 行列式 × M の逆の転置
  const a = (i: number): number => m[i] ?? 0;
  return [
    a(5) * a(10) - a(9) * a(6),
    a(9) * a(2) - a(1) * a(10),
    a(1) * a(6) - a(5) * a(2),
    a(8) * a(6) - a(4) * a(10),
    a(0) * a(10) - a(8) * a(2),
    a(4) * a(2) - a(0) * a(6),
    a(4) * a(9) - a(8) * a(5),
    a(8) * a(1) - a(0) * a(9),
    a(0) * a(5) - a(4) * a(1),
  ];
}

function normalize(out: Float32Array, at: number, x: number, y: number, z: number): void {
  const length = Math.hypot(x, y, z);
  const scale = length > 0 ? 1 / length : 0;
  out[at] = x * scale;
  out[at + 1] = y * scale;
  out[at + 2] = z * scale;
}

function transformPrimitive(model: GltfModel, nodeIndex: number, world: Mat4, meshIndex: number): WorldPrimitive[] {
  const node = model.nodes[nodeIndex];
  const mesh = model.meshes[meshIndex];
  if (node === undefined || mesh === undefined) return [];
  const flip = determinant3(world) < 0;
  const n = normalMatrix(world);
  const sign = flip ? -1 : 1;
  return mesh.primitives.map((primitive) => {
    const count = primitive.positions.length / 3;
    const positions = new Float32Array(count * 3);
    const normals = primitive.normals === null ? null : new Float32Array(count * 3);
    const tangents = primitive.tangents === null ? null : new Float32Array(count * 4);
    for (let v = 0; v < count; v += 1) {
      const [x, y, z] = transformPoint(world, primitive.positions[v * 3] ?? 0, primitive.positions[v * 3 + 1] ?? 0, primitive.positions[v * 3 + 2] ?? 0);
      positions[v * 3] = x;
      positions[v * 3 + 1] = y;
      positions[v * 3 + 2] = z;
      if (normals !== null && primitive.normals !== null) {
        const nx = primitive.normals[v * 3] ?? 0;
        const ny = primitive.normals[v * 3 + 1] ?? 0;
        const nz = primitive.normals[v * 3 + 2] ?? 0;
        // 余因子の行列は (逆の転置 × 行列式)。行列式が負なら向きが逆になるので sign で戻す
        normalize(
          normals,
          v * 3,
          sign * ((n[0] ?? 0) * nx + (n[1] ?? 0) * ny + (n[2] ?? 0) * nz),
          sign * ((n[3] ?? 0) * nx + (n[4] ?? 0) * ny + (n[5] ?? 0) * nz),
          sign * ((n[6] ?? 0) * nx + (n[7] ?? 0) * ny + (n[8] ?? 0) * nz),
        );
      }
      if (tangents !== null && primitive.tangents !== null) {
        const tx = primitive.tangents[v * 4] ?? 0;
        const ty = primitive.tangents[v * 4 + 1] ?? 0;
        const tz = primitive.tangents[v * 4 + 2] ?? 0;
        const [ox, oy, oz] = transformPoint(world, tx, ty, tz);
        const [bx, by, bz] = transformPoint(world, 0, 0, 0);
        normalize(tangents, v * 4, ox - bx, oy - by, oz - bz);
        // 裏返す変換では、接線と法線から作る従法線の向きが逆になるので、w の符号を変える
        tangents[v * 4 + 3] = (primitive.tangents[v * 4 + 3] ?? 1) * sign;
      }
    }
    const indices = Uint32Array.from(primitive.indices);
    if (flip) {
      for (let t = 0; t < indices.length; t += 3) {
        const second = indices[t + 1] ?? 0;
        indices[t + 1] = indices[t + 2] ?? 0;
        indices[t + 2] = second;
      }
    }
    return {
      nodeName: node.name,
      meshName: mesh.name,
      positions,
      normals,
      tangents,
      texcoords0: primitive.texcoords0,
      texcoords1: primitive.texcoords1,
      indices,
      material: primitive.material,
    };
  });
}

// ノードの木を根からたどり、メッシュのあるノードごとにプリミティブを変換して並べる。同じノードを 2 度通る木は誤りにする
export function flattenGltf(model: GltfModel): WorldPrimitive[] {
  const out: WorldPrimitive[] = [];
  const visited = new Set<number>();
  const visit = (nodeIndex: number, parent: Mat4): void => {
    if (visited.has(nodeIndex)) throw new Error(`ノード ${String(nodeIndex)} を 2 度通った（木が輪になっている）`);
    visited.add(nodeIndex);
    const node = model.nodes[nodeIndex];
    if (node === undefined) throw new Error(`ノード ${String(nodeIndex)} が無い`);
    const world = multiply(parent, node.localMatrix);
    if (node.mesh !== null) out.push(...transformPrimitive(model, nodeIndex, world, node.mesh));
    for (const child of node.children) visit(child, world);
  };
  const identity: Mat4 = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1];
  for (const root of model.rootNodes) visit(root, identity);
  return out;
}

// 外形の箱の min と max を、positions の at から 3 つの値（x・y・z）で広げる
function widenBounds(min: number[], max: number[], positions: Float32Array, at: number): void {
  for (let axis = 0; axis < 3; axis += 1) {
    const value = positions[at + axis] ?? 0;
    if (value < (min[axis] ?? 0)) min[axis] = value;
    if (value > (max[axis] ?? 0)) max[axis] = value;
  }
}

// 三角形が使う頂点だけで外形の箱を測る
export function boundsOf(primitives: readonly WorldPrimitive[]): Bounds {
  const min = [Infinity, Infinity, Infinity];
  const max = [-Infinity, -Infinity, -Infinity];
  for (const primitive of primitives) {
    for (const index of primitive.indices) widenBounds(min, max, primitive.positions, index * 3);
  }
  if (!Number.isFinite(min[0])) throw new Error("三角形が 1 つも無いので外形を測れない");
  return { min: { x: min[0] ?? 0, y: min[1] ?? 0, z: min[2] ?? 0 }, max: { x: max[0] ?? 0, y: max[1] ?? 0, z: max[2] ?? 0 } };
}

// +Y のまわりに 90 度ずつ回す（上から見て反時計回り）。角度を三角関数で計算せず、成分の入れ替えで行うので丸めの誤差が出ない
function rotateYaw(values: Float32Array, stride: number, quarterTurns: number): Float32Array {
  const out = Float32Array.from(values);
  for (let at = 0; at < out.length; at += stride) {
    const x = values[at] ?? 0;
    const z = values[at + 2] ?? 0;
    const turned = quarterTurns === 1 ? [z, -x] : quarterTurns === 2 ? [-x, -z] : quarterTurns === 3 ? [-z, x] : [x, z];
    out[at] = turned[0] ?? 0;
    out[at + 2] = turned[1] ?? 0;
  }
  return out;
}

const QUARTER_DEG = 90;

// glTF の座標から家具の座標へ。frontYawDeg だけ +Y のまわりに回してから、外形の箱の底の中央を原点にずらす。大きさは変えない
export function toFurnitureFrame(
  primitives: readonly WorldPrimitive[],
  frontYawDeg: FrontYawDeg = 0,
): { readonly primitives: WorldPrimitive[]; readonly offset: Vec3; readonly bounds: Bounds } {
  const turns = frontYawDeg / QUARTER_DEG;
  const turned = primitives.map((primitive) => ({
    ...primitive,
    positions: rotateYaw(primitive.positions, 3, turns),
    normals: primitive.normals === null ? null : rotateYaw(primitive.normals, 3, turns),
    tangents: primitive.tangents === null ? null : rotateYaw(primitive.tangents, 4, turns),
  }));
  const before = boundsOf(turned);
  const offset: Vec3 = { x: -(before.min.x + before.max.x) / 2, y: -before.min.y, z: -(before.min.z + before.max.z) / 2 };
  const moved = turned.map((primitive) => {
    const positions = Float32Array.from(primitive.positions);
    for (let at = 0; at < positions.length; at += 3) {
      positions[at] = (positions[at] ?? 0) + offset.x;
      positions[at + 1] = (positions[at + 1] ?? 0) + offset.y;
      positions[at + 2] = (positions[at + 2] ?? 0) + offset.z;
    }
    return { ...primitive, positions };
  });
  return { primitives: moved, offset, bounds: boundsOf(moved) };
}

// sums の at から、values の値を足す
function addAt(sums: Float64Array, at: number, values: readonly number[]): void {
  values.forEach((value, k) => {
    sums[at + k] = (sums[at + k] ?? 0) + value;
  });
}

// 接線の無いプリミティブ（Poly Haven の 19 個は全部そう）に、UV から接線を作る。法線の模様を貼るのに使う。
// 三角形ごとの接線を面積の重みで頂点に足し、法線に直交させて長さ 1 にする（Lengyel の方法）。
// w は glTF の決まりに合わせる。法線の模様の緑は画像の上向きで、glTF の UV では v の減る向きなので、
// cross(法線, 接線) × w が v の減る向きになるよう符号を決める（three.js が glTF で w を反転するのと同じ）
export function computeTangents(primitive: WorldPrimitive): Float32Array {
  const { positions, normals, texcoords0: uv, indices } = primitive;
  if (normals === null || uv === null) throw new Error(`${primitive.meshName} に法線か UV が無いので接線を作れない`);
  const count = positions.length / 3;
  const tan = new Float64Array(count * 3);
  const bit = new Float64Array(count * 3);
  const p = (i: number, k: number): number => positions[i * 3 + k] ?? 0;
  const t = (i: number, k: number): number => uv[i * 2 + k] ?? 0;
  for (let f = 0; f < indices.length; f += 3) {
    const a = indices[f] ?? 0;
    const b = indices[f + 1] ?? 0;
    const c = indices[f + 2] ?? 0;
    const e1 = [p(b, 0) - p(a, 0), p(b, 1) - p(a, 1), p(b, 2) - p(a, 2)];
    const e2 = [p(c, 0) - p(a, 0), p(c, 1) - p(a, 1), p(c, 2) - p(a, 2)];
    const du1 = t(b, 0) - t(a, 0);
    const dv1 = t(b, 1) - t(a, 1);
    const du2 = t(c, 0) - t(a, 0);
    const dv2 = t(c, 1) - t(a, 1);
    const det = du1 * dv2 - du2 * dv1;
    if (det === 0) continue;
    const r = 1 / det;
    const faceTangent = [0, 1, 2].map((k) => ((e1[k] ?? 0) * dv2 - (e2[k] ?? 0) * dv1) * r);
    const faceBitangent = [0, 1, 2].map((k) => ((e2[k] ?? 0) * du1 - (e1[k] ?? 0) * du2) * r);
    for (const vertex of [a, b, c]) {
      addAt(tan, vertex * 3, faceTangent);
      addAt(bit, vertex * 3, faceBitangent);
    }
  }
  const out = new Float32Array(count * 4);
  for (let v = 0; v < count; v += 1) {
    const n = [normals[v * 3] ?? 0, normals[v * 3 + 1] ?? 0, normals[v * 3 + 2] ?? 0];
    const raw = [tan[v * 3] ?? 0, tan[v * 3 + 1] ?? 0, tan[v * 3 + 2] ?? 0];
    const along = (n[0] ?? 0) * (raw[0] ?? 0) + (n[1] ?? 0) * (raw[1] ?? 0) + (n[2] ?? 0) * (raw[2] ?? 0);
    normalize(out, v * 4, (raw[0] ?? 0) - (n[0] ?? 0) * along, (raw[1] ?? 0) - (n[1] ?? 0) * along, (raw[2] ?? 0) - (n[2] ?? 0) * along);
    const cross = [
      (n[1] ?? 0) * (out[v * 4 + 2] ?? 0) - (n[2] ?? 0) * (out[v * 4 + 1] ?? 0),
      (n[2] ?? 0) * (out[v * 4] ?? 0) - (n[0] ?? 0) * (out[v * 4 + 2] ?? 0),
      (n[0] ?? 0) * (out[v * 4 + 1] ?? 0) - (n[1] ?? 0) * (out[v * 4] ?? 0),
    ];
    const handed = (cross[0] ?? 0) * (bit[v * 3] ?? 0) + (cross[1] ?? 0) * (bit[v * 3 + 1] ?? 0) + (cross[2] ?? 0) * (bit[v * 3 + 2] ?? 0);
    out[v * 4 + 3] = handed < 0 ? 1 : -1;
  }
  return out;
}

export function triangleCount(primitives: readonly WorldPrimitive[]): number {
  return primitives.reduce((sum, primitive) => sum + primitive.indices.length / 3, 0);
}

// 立体の目録の 1 行と読んだ glTF から、描く層の形を作る
export function modelFromGltf(asset: Cc0Asset, gltf: GltfModel): Cc0Model {
  if (asset.shape.kind !== "polyhaven-gltf") throw new Error(`${asset.id} は glTF の立体でない（形 ${asset.shape.kind}）`);
  const { primitives, bounds } = toFurnitureFrame(flattenGltf(gltf), asset.shape.frontYawDeg);
  return { id: asset.id, kind: asset.kind, primitives, materials: gltf.materials, images: gltf.images, bounds, armOcclusion: asset.shape.armOcclusion };
}
