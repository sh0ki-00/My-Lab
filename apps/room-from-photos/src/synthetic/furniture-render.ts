// 作り物の家具を 1 方向から描く（Issue #59）。GPU も外の部品も使わない、三角形の CPU の描画。
// 1 回目に、不透明な三角形を画素に塗り、画素ごとにいちばん手前の三角形と重み（遠近を補正する前の値）を残す（深度の緩衝）。
// 2 回目に、残った三角形の点を画素ごとに 1 回だけ塗る。3 回目に、半透明（BLEND）の三角形を奥から順に重ねる。
// 色は金属と粗さの式（GGX の照り返し + 拡散）で、主光（影つき）・補助光・環境光（上は空、下は床の照り返し）を足す。
// 最後に Khronos の PBR Neutral（商品の絵のための色の圧縮）で 0〜1 に収め、sRGB に直す。
// 正解の絵（基本色・面の向き・粗さ・材質の番号）は、写真と同じ計算の途中の値をそのまま書くので、写真とずれない。
import { cameraBasis } from "./furniture-camera.ts";
import { projectVertices, rasterPrimitive, type FragmentVisitor, type ProjectedVertices, type ProjectionFrame } from "./furniture-raster.ts";
import { COVERAGE_ALPHA, groundDensity, groundShadowFor, lightVisibility, shadowMapFor, type GroundShadow, type ShadowMap } from "./furniture-shadow.ts";
import { sampleTexture, SRGB_TO_LINEAR } from "./furniture-texture.ts";
import type {
  FurnitureCamera,
  FurnitureLight,
  FurnitureRender,
  FurnitureScene,
  RenderMaterial,
  RenderModel,
  RenderPrimitive,
  SilhouetteTruth,
  TextureBinding,
  TruthMaps,
} from "./furniture-types.ts";
import type { Vec3 } from "./room-types.ts";

const RGB = 3;
const XYZ = 3;
const XYZW = 4;
const UV = 2;
const BLUE = 2;
const ALPHA = 3;
const MAX_CHANNEL = 255;
const NO_MATERIAL = 255;
const NO_PRIMITIVE = -1;
const HALF = 0.5;
const SUBPIXEL_AREA = 256 * 256;
// 粗さの下限。0 に近いと照り返しが 1 点に縮み、画素の間に落ちて消える
const MIN_ROUGHNESS = 0.045;
const DIELECTRIC_F0 = 0.04;
const FRESNEL_POWER = 5;
const MIN_DOT = 1e-4;
// Karis の環境の照り返しの近似（Unreal Engine 4 のモバイルの式）の係数
const ENV_C0 = [-1, -0.0275, -0.572, 0.022] as const;
const ENV_C1 = [1, 0.0425, 1.04, -0.04] as const;
const ENV_EXP = -9.28;
const ENV_SCALE = -1.04;
// 環境の照り返しの、空と床の境の柔らかさ（向きの Y の幅）。粗いほど広くする
const ENV_HORIZON_WIDTH = 0.15;
// 露出。主光の強さとあわせて、白い面が 0.8 前後になるように決めた
const EXPOSURE = 1;
// Khronos PBR Neutral の 2 つの値
const NEUTRAL_START = 0.76;
const NEUTRAL_DESATURATION = 0.15;
const NEUTRAL_TOE = 0.08;
const NEUTRAL_TOE_SLOPE = 6.25;
const NEUTRAL_OFFSET = 0.04;
// 0〜1 の線形の値を sRGB の 0〜255 に直す表の細かさ
const ENCODE_STEPS = 4096;
const SRGB_KNEE = 0.0031308;
const SRGB_LINEAR_SLOPE = 12.92;
const SRGB_SCALE = 1.055;
const SRGB_OFFSET = 0.055;
const SRGB_INVERSE_GAMMA = 1 / 2.4;

const LINEAR_TO_SRGB: Uint8Array = (() => {
  const table = new Uint8Array(ENCODE_STEPS + 1);
  for (let step = 0; step <= ENCODE_STEPS; step += 1) {
    const value = step / ENCODE_STEPS;
    const encoded = value <= SRGB_KNEE ? value * SRGB_LINEAR_SLOPE : SRGB_SCALE * value ** SRGB_INVERSE_GAMMA - SRGB_OFFSET;
    table[step] = Math.round(encoded * MAX_CHANNEL);
  }
  return table;
})();

// 線形の 0〜1 を sRGB の 0〜255 にする（表の間は近い方を使う）
export function encodeSrgb(value: number): number {
  const clamped = value <= 0 ? 0 : value >= 1 ? 1 : value;
  return LINEAR_TO_SRGB[Math.round(clamped * ENCODE_STEPS)] ?? 0;
}

export interface RenderOptions {
  readonly light?: "photo" | "alternate";
  readonly withMaps?: boolean;
}

// 不透明の画素ごとの、いちばん手前の三角形
interface GBuffer {
  readonly keys: Float64Array;
  readonly primitive: Int32Array;
  readonly triangle: Int32Array;
  readonly l1: Float64Array;
  readonly l2: Float64Array;
}

function cameraFrame(camera: FurnitureCamera): ProjectionFrame {
  const { forward, right, up } = cameraBasis(camera);
  return { origin: camera.position, right, up, forward, scalePx: camera.focalPx, centerPx: camera.principalPointPx, perspective: true };
}

// ---- 1 回目: 不透明な三角形の深度の緩衝 ----

const isFrontFacing = (primitive: RenderPrimitive, triangle: number, eye: Vec3): boolean => {
  const { positions, indices } = primitive;
  const a = (indices[triangle * XYZ] ?? 0) * XYZ;
  const b = (indices[triangle * XYZ + 1] ?? 0) * XYZ;
  const c = (indices[triangle * XYZ + 2] ?? 0) * XYZ;
  const ax = positions[a] ?? 0;
  const ay = positions[a + 1] ?? 0;
  const az = positions[a + 2] ?? 0;
  const e1x = (positions[b] ?? 0) - ax;
  const e1y = (positions[b + 1] ?? 0) - ay;
  const e1z = (positions[b + 2] ?? 0) - az;
  const e2x = (positions[c] ?? 0) - ax;
  const e2y = (positions[c + 1] ?? 0) - ay;
  const e2z = (positions[c + 2] ?? 0) - az;
  const nx = e1y * e2z - e1z * e2y;
  const ny = e1z * e2x - e1x * e2z;
  const nz = e1x * e2y - e1y * e2x;
  return nx * (eye.x - ax) + ny * (eye.y - ay) + nz * (eye.z - az) > 0;
};

// 遠近を補正した 3 頂点の重みを weights に書く
const weights = new Float64Array(XYZ);
function perspectiveWeights(projected: ProjectedVertices, a: number, b: number, c: number, l1: number, l2: number): void {
  const w0 = (1 - l1 - l2) * (projected.key[a] ?? 0);
  const w1 = l1 * (projected.key[b] ?? 0);
  const w2 = l2 * (projected.key[c] ?? 0);
  const sum = w0 + w1 + w2;
  weights[0] = w0 / sum;
  weights[1] = w1 / sum;
  weights[2] = w2 / sum;
}

const interpolate = (values: Float32Array, stride: number, offset: number, a: number, b: number, c: number): number =>
  (weights[0] ?? 0) * (values[a * stride + offset] ?? 0) + (weights[1] ?? 0) * (values[b * stride + offset] ?? 0) + (weights[2] ?? 0) * (values[c * stride + offset] ?? 0);

const sampled = new Float64Array(XYZW);

function uvSet(primitive: RenderPrimitive, texCoord: number): Float32Array | null {
  return texCoord === 1 ? primitive.texcoords1 : primitive.texcoords0;
}

// 基本色の不透明度（係数 × 模様の不透明度）。JPEG の模様は不透明度を持たないので、係数だけになる
function baseAlpha(material: RenderMaterial, primitive: RenderPrimitive, a: number, b: number, c: number, lodBase: number): number {
  const factor = material.baseColorFactor[ALPHA];
  const binding = material.baseColor;
  if (binding?.texture.channels !== XYZW) return factor;
  const uv = uvSet(primitive, binding.texCoord);
  if (uv === null) return factor;
  sampleTexture(binding, interpolate(uv, UV, 0, a, b, c), interpolate(uv, UV, 1, a, b, c), lodBase, sampled);
  return factor * (sampled[ALPHA] ?? 1);
}

// 深度の緩衝は描くたびに作らず使い回す（同じ大きさなら、前の中身を消して使う）。1 枚 750,000 画素で 24MB あるため
let gbufferCache: GBuffer | null = null;
function emptyGBuffer(pixels: number): GBuffer {
  if (gbufferCache?.keys.length !== pixels) {
    gbufferCache = {
      keys: new Float64Array(pixels),
      primitive: new Int32Array(pixels),
      triangle: new Int32Array(pixels),
      l1: new Float64Array(pixels),
      l2: new Float64Array(pixels),
    };
  }
  gbufferCache.keys.fill(0);
  gbufferCache.primitive.fill(NO_PRIMITIVE);
  return gbufferCache;
}

// 模様の縮小の段を決める値（UV の面積 ÷ 画面の面積 の log2 の半分）。描くときに初めて要る三角形だけ計算する。
// 透視では、平らな三角形の UV と画面の面積の比は、画素の深さの鍵 Q（1/z を画面で線で結んだ値）の 3 乗に反比例する。
// 三角形の上で 1/Q³ を平均すると 1/(qa·qb·qc) になるので、画素の比は（三角形の比）×（qa·qb·qc）/ Q³。
// 三角形の値に 0.5·log2(qa·qb·qc) − 1.5·log2(Q) を足して、画素ごとの値にする。大きな三角形（敷物の板の 2 枚）でも、
// 遠い側で細かすぎる段を引かず、模様のちらつき（モアレ）を出さない
const PIXEL_LOD_DEPTH_POWER = 1.5;
class LodTable {
  private readonly values: Float32Array[];
  private readonly keyTerms: Float32Array[];
  private readonly model: RenderModel;
  private readonly projected: readonly ProjectedVertices[];
  constructor(model: RenderModel, projected: readonly ProjectedVertices[]) {
    this.model = model;
    this.projected = projected;
    this.values = model.primitives.map((primitive) => new Float32Array(primitive.indices.length / XYZ).fill(Number.NaN));
    this.keyTerms = model.primitives.map((primitive) => new Float32Array(primitive.indices.length / XYZ));
  }

  // 深さの鍵 key（1/z）の画素の値
  at(primitiveIndex: number, triangle: number, key: number): number {
    const table = this.values[primitiveIndex];
    let value = table?.[triangle] ?? 0;
    if (Number.isNaN(value)) value = this.fill(primitiveIndex, triangle);
    if (!(key > 0)) return value;
    return value + (this.keyTerms[primitiveIndex]?.[triangle] ?? 0) - PIXEL_LOD_DEPTH_POWER * Math.log2(key);
  }

  private fill(primitiveIndex: number, triangle: number): number {
    const table = this.values[primitiveIndex];
    const keyTerms = this.keyTerms[primitiveIndex];
    const primitive = this.model.primitives[primitiveIndex];
    const projected = this.projected[primitiveIndex];
    if (primitive === undefined || projected === undefined || table === undefined || keyTerms === undefined) return 0;
    // 段は TEXCOORD_0 の面積比だけで決める。TEXCOORD_1 で模様を引く材質も、この段を使う。
    // 目録の 21 個に TEXCOORD_1 を持つ立体は無い。持つ立体を足すときは、使う UV の組ごとに段を出す
    const uv = primitive.texcoords0;
    const a = primitive.indices[triangle * XYZ] ?? 0;
    const b = primitive.indices[triangle * XYZ + 1] ?? 0;
    const c = primitive.indices[triangle * XYZ + 2] ?? 0;
    let value = Number.NEGATIVE_INFINITY;
    if (uv !== null) {
      const uvArea = Math.abs(((uv[b * UV] ?? 0) - (uv[a * UV] ?? 0)) * ((uv[c * UV + 1] ?? 0) - (uv[a * UV + 1] ?? 0)) - ((uv[c * UV] ?? 0) - (uv[a * UV] ?? 0)) * ((uv[b * UV + 1] ?? 0) - (uv[a * UV + 1] ?? 0)));
      const { x, y } = projected;
      const screenArea =
        Math.abs(((x[b] ?? 0) - (x[a] ?? 0)) * ((y[c] ?? 0) - (y[a] ?? 0)) - ((x[c] ?? 0) - (x[a] ?? 0)) * ((y[b] ?? 0) - (y[a] ?? 0))) / SUBPIXEL_AREA;
      if (uvArea > 0 && screenArea > 0) value = HALF * Math.log2(uvArea / screenArea);
    }
    const keyProduct = (projected.key[a] ?? 0) * (projected.key[b] ?? 0) * (projected.key[c] ?? 0);
    keyTerms[triangle] = keyProduct > 0 ? HALF * Math.log2(keyProduct) : 0;
    table[triangle] = value;
    return value;
  }
}

interface ViewSetup {
  readonly camera: FurnitureCamera;
  readonly frame: ProjectionFrame;
  readonly projected: readonly ProjectedVertices[];
  readonly lods: LodTable;
  readonly gbuffer: GBuffer;
}

function rasterizeOpaque(model: RenderModel, camera: FurnitureCamera): ViewSetup {
  const frame = cameraFrame(camera);
  const width = camera.imageWidthPx;
  const height = camera.imageHeightPx;
  const projected = model.primitives.map((primitive) => projectVertices(primitive.positions, frame));
  const lods = new LodTable(model, projected);
  const gbuffer = emptyGBuffer(width * height);
  const { keys } = gbuffer;
  let currentPrimitive = 0;
  let currentTriangle = 0;
  const write: FragmentVisitor = (pixel, key, l1, l2) => {
    if (key <= (keys[pixel] ?? 0)) return;
    keys[pixel] = key;
    gbuffer.primitive[pixel] = currentPrimitive;
    gbuffer.triangle[pixel] = currentTriangle;
    gbuffer.l1[pixel] = l1;
    gbuffer.l2[pixel] = l2;
  };
  model.primitives.forEach((primitive, primitiveIndex) => {
    const material = model.materials[primitive.material];
    const vertices = projected[primitiveIndex];
    if (material === undefined || vertices === undefined || material.alphaMode === "BLEND") return;
    currentPrimitive = primitiveIndex;
    const isMask = material.alphaMode === "MASK";
    const maskedWrite: FragmentVisitor = (pixel, key, l1, l2) => {
      if (key <= (keys[pixel] ?? 0)) return;
      const t = currentTriangle * XYZ;
      const a = primitive.indices[t] ?? 0;
      const b = primitive.indices[t + 1] ?? 0;
      const c = primitive.indices[t + 2] ?? 0;
      perspectiveWeights(vertices, a, b, c, l1, l2);
      if (baseAlpha(material, primitive, a, b, c, lods.at(primitiveIndex, currentTriangle, key)) < material.alphaCutoff) return;
      write(pixel, key, l1, l2);
    };
    rasterPrimitive(primitive, vertices, width, height, (triangle) => {
      if (!material.doubleSided && !isFrontFacing(primitive, triangle, camera.position)) return null;
      currentTriangle = triangle;
      return isMask ? maskedWrite : write;
    });
  });
  return { camera, frame, projected, lods, gbuffer };
}

// ---- 2 回目: 色を塗る ----

// 画素ごとに使い回す、塗る点の値
const surface = {
  x: 0,
  y: 0,
  z: 0,
  nx: 0,
  ny: 0,
  nz: 0,
  baseR: 0,
  baseG: 0,
  baseB: 0,
  alpha: 1,
  roughness: 1,
  metallic: 0,
  occlusion: 1,
  emitR: 0,
  emitG: 0,
  emitB: 0,
};

// 画素ごとに 1 回だけ補間した UV（0 番と 1 番）
const uvs = { u0: 0, v0: 0, u1: 0, v1: 0, has0: false, has1: false };

function sampleBinding(binding: TextureBinding, lodBase: number, trilinear: boolean): boolean {
  if (binding.texCoord === 1) {
    if (!uvs.has1) return false;
    sampleTexture(binding, uvs.u1, uvs.v1, lodBase, sampled, trilinear);
    return true;
  }
  if (!uvs.has0) return false;
  sampleTexture(binding, uvs.u0, uvs.v0, lodBase, sampled, trilinear);
  return true;
}

// 塗る点の位置・面の向き・材質の値を surface に書く。重みは weights に入っている
function computeSurface(primitive: RenderPrimitive, material: RenderMaterial, triangle: number, lodBase: number, eye: Vec3): void {
  const t = triangle * XYZ;
  const a = primitive.indices[t] ?? 0;
  const b = primitive.indices[t + 1] ?? 0;
  const c = primitive.indices[t + 2] ?? 0;
  surface.x = interpolate(primitive.positions, XYZ, 0, a, b, c);
  surface.y = interpolate(primitive.positions, XYZ, 1, a, b, c);
  surface.z = interpolate(primitive.positions, XYZ, 2, a, b, c);
  const uv0 = primitive.texcoords0;
  uvs.has0 = uv0 !== null;
  if (uv0 !== null) {
    uvs.u0 = interpolate(uv0, UV, 0, a, b, c);
    uvs.v0 = interpolate(uv0, UV, 1, a, b, c);
  }
  const uv1 = primitive.texcoords1;
  uvs.has1 = uv1 !== null;
  if (uv1 !== null) {
    uvs.u1 = interpolate(uv1, UV, 0, a, b, c);
    uvs.v1 = interpolate(uv1, UV, 1, a, b, c);
  }
  let nx = interpolate(primitive.normals, XYZ, 0, a, b, c);
  let ny = interpolate(primitive.normals, XYZ, 1, a, b, c);
  let nz = interpolate(primitive.normals, XYZ, 2, a, b, c);
  const length = Math.sqrt(nx * nx + ny * ny + nz * nz) || 1;
  nx /= length;
  ny /= length;
  nz /= length;
  // 裏から見る面（両面の材質）は、面の向きを逆にする
  const facing = isFrontFacing(primitive, triangle, eye) ? 1 : -1;
  // 基本色
  const [fr, fg, fb, fa] = material.baseColorFactor;
  surface.baseR = fr;
  surface.baseG = fg;
  surface.baseB = fb;
  surface.alpha = fa;
  if (material.baseColor !== null && sampleBinding(material.baseColor, lodBase, true)) {
    surface.baseR *= sampled[0] ?? 0;
    surface.baseG *= sampled[1] ?? 0;
    surface.baseB *= sampled[BLUE] ?? 0;
    surface.alpha *= sampled[ALPHA] ?? 1;
  }
  // 粗さ・金属・遮蔽
  surface.roughness = material.roughnessFactor;
  surface.metallic = material.metallicFactor;
  surface.occlusion = 1;
  if (material.metallicRoughness !== null && sampleBinding(material.metallicRoughness, lodBase, false)) {
    surface.roughness *= sampled[1] ?? 1;
    surface.metallic *= sampled[BLUE] ?? 1;
    if (material.occlusion?.texture === material.metallicRoughness.texture) surface.occlusion = 1 + material.occlusion.strength * ((sampled[0] ?? 1) - 1);
  }
  if (material.occlusion !== null && material.occlusion.texture !== material.metallicRoughness?.texture && sampleBinding(material.occlusion, lodBase, false)) {
    surface.occlusion = 1 + material.occlusion.strength * ((sampled[0] ?? 1) - 1);
  }
  // 法線の模様。無ければ、補間した法線を表裏だけ合わせて使う
  surface.nx = nx;
  surface.ny = ny;
  surface.nz = nz;
  if (material.normal === null || !applyNormalMap(primitive, material.normal, a, b, c, lodBase, facing)) {
    surface.nx = nx * facing;
    surface.ny = ny * facing;
    surface.nz = nz * facing;
  }
  // 光る色
  const [er, eg, eb] = material.emissive;
  surface.emitR = er;
  surface.emitG = eg;
  surface.emitB = eb;
  if ((er > 0 || eg > 0 || eb > 0) && material.emissiveTexture !== null && sampleBinding(material.emissiveTexture, lodBase, true)) {
    surface.emitR *= sampled[0] ?? 0;
    surface.emitG *= sampled[1] ?? 0;
    surface.emitB *= sampled[BLUE] ?? 0;
  }
}

// 法線の模様で surface の法線（補間して長さ 1 にした物）を曲げる。模様を引けなければ false。
// 接線を法線に直交させ、従法線は 法線 × 接線 × w（glTF の決まり）。facing は表裏の向き（裏なら -1）
function applyNormalMap(primitive: RenderPrimitive, normal: NonNullable<RenderMaterial["normal"]>, a: number, b: number, c: number, lodBase: number, facing: number): boolean {
  if (!sampleBinding(normal, lodBase, false)) return false;
  let { nx, ny, nz } = surface;
  const scale = normal.scale;
  const mx = ((sampled[0] ?? HALF) * 2 - 1) * scale;
  const my = ((sampled[1] ?? HALF) * 2 - 1) * scale;
  const mz = (sampled[BLUE] ?? 1) * 2 - 1;
  let tx = interpolate(primitive.tangents, XYZW, 0, a, b, c);
  let ty = interpolate(primitive.tangents, XYZW, 1, a, b, c);
  let tz = interpolate(primitive.tangents, XYZW, 2, a, b, c);
  const handedness = (primitive.tangents[a * XYZW + XYZ] ?? 1) < 0 ? -1 : 1;
  const along = tx * nx + ty * ny + tz * nz;
  tx -= nx * along;
  ty -= ny * along;
  tz -= nz * along;
  let length = Math.sqrt(tx * tx + ty * ty + tz * tz) || 1;
  tx /= length;
  ty /= length;
  tz /= length;
  const bx = (ny * tz - nz * ty) * handedness;
  const by = (nz * tx - nx * tz) * handedness;
  const bz = (nx * ty - ny * tx) * handedness;
  nx = (tx * mx + bx * my + nx * mz) * facing;
  ny = (ty * mx + by * my + ny * mz) * facing;
  nz = (tz * mx + bz * my + nz * mz) * facing;
  length = Math.sqrt(nx * nx + ny * ny + nz * nz) || 1;
  surface.nx = nx / length;
  surface.ny = ny / length;
  surface.nz = nz / length;
  return true;
}

// 塗った色（線形、露出の前）
const radiance = { r: 0, g: 0, b: 0 };

// 平行光 1 つの GGX の照り返しと拡散を radiance に足す
function addDirectLight(direction: Vec3, rgb: readonly [number, number, number], intensity: number, visibility: number, vx: number, vy: number, vz: number, nDotV: number): void {
  const { nx, ny, nz } = surface;
  const nDotL = nx * direction.x + ny * direction.y + nz * direction.z;
  if (nDotL <= 0 || visibility <= 0) return;
  let hx = direction.x + vx;
  let hy = direction.y + vy;
  let hz = direction.z + vz;
  const hLength = Math.sqrt(hx * hx + hy * hy + hz * hz) || 1;
  hx /= hLength;
  hy /= hLength;
  hz /= hLength;
  const nDotH = Math.max(0, nx * hx + ny * hy + nz * hz);
  const vDotH = Math.max(0, vx * hx + vy * hy + vz * hz);
  const roughness = Math.max(MIN_ROUGHNESS, surface.roughness);
  const alpha = roughness * roughness;
  const alpha2 = alpha * alpha;
  const denominator = nDotH * nDotH * (alpha2 - 1) + 1;
  const distribution = alpha2 / (Math.PI * denominator * denominator);
  const visibilityTerm = HALF / (nDotL * Math.sqrt(nDotV * nDotV * (1 - alpha2) + alpha2) + nDotV * Math.sqrt(nDotL * nDotL * (1 - alpha2) + alpha2));
  const fresnelWeight = (1 - vDotH) ** FRESNEL_POWER;
  const metallic = surface.metallic;
  const scale = intensity * nDotL * visibility;
  const specular = distribution * visibilityTerm * Math.PI;
  const diffuseWeight = 1 - metallic;
  // 色ごとに F0 = 0.04 と基本色を金属らしさで混ぜ、Schlick の式で角による照り返しの増え方を掛ける
  const f0r = DIELECTRIC_F0 + (surface.baseR - DIELECTRIC_F0) * metallic;
  const f0g = DIELECTRIC_F0 + (surface.baseG - DIELECTRIC_F0) * metallic;
  const f0b = DIELECTRIC_F0 + (surface.baseB - DIELECTRIC_F0) * metallic;
  const fr = f0r + (1 - f0r) * fresnelWeight;
  const fg = f0g + (1 - f0g) * fresnelWeight;
  const fb = f0b + (1 - f0b) * fresnelWeight;
  radiance.r += (surface.baseR * diffuseWeight * (1 - fr) + specular * fr) * rgb[0] * scale;
  radiance.g += (surface.baseG * diffuseWeight * (1 - fg) + specular * fg) * rgb[1] * scale;
  radiance.b += (surface.baseB * diffuseWeight * (1 - fb) + specular * fb) * rgb[BLUE] * scale;
}

// 環境光: 拡散は面の向きの Y で空と床の色を混ぜ、照り返しは反射の向きの Y で混ぜて Karis の近似の重みを掛ける
function addAmbient(light: FurnitureLight, vx: number, vy: number, vz: number, nDotV: number): void {
  const { nx, ny, nz } = surface;
  const { skyRgb, groundRgb, intensity } = light.ambient;
  const up = HALF + HALF * ny;
  const dot = nx * vx + ny * vy + nz * vz;
  const ry = 2 * dot * ny - vy;
  const roughness = Math.max(MIN_ROUGHNESS, surface.roughness);
  const width = ENV_HORIZON_WIDTH + roughness;
  const reflectedUp = Math.min(1, Math.max(0, HALF + ry / (2 * width)));
  const r0 = roughness * ENV_C0[0] + ENV_C1[0];
  const r1 = roughness * ENV_C0[1] + ENV_C1[1];
  const r2 = roughness * ENV_C0[2] + ENV_C1[2];
  const r3 = roughness * ENV_C0[XYZ] + ENV_C1[XYZ];
  const a004 = Math.min(r0 * r0, 2 ** (ENV_EXP * nDotV)) * r0 + r1;
  const envA = ENV_SCALE * a004 + r2;
  const envB = -ENV_SCALE * a004 + r3;
  const metallic = surface.metallic;
  const scale = intensity * surface.occlusion;
  const diffuseWeight = 1 - metallic;
  const f0r = DIELECTRIC_F0 + (surface.baseR - DIELECTRIC_F0) * metallic;
  const f0g = DIELECTRIC_F0 + (surface.baseG - DIELECTRIC_F0) * metallic;
  const f0b = DIELECTRIC_F0 + (surface.baseB - DIELECTRIC_F0) * metallic;
  radiance.r += (surface.baseR * diffuseWeight * (groundRgb[0] + (skyRgb[0] - groundRgb[0]) * up) + (f0r * envA + envB) * (groundRgb[0] + (skyRgb[0] - groundRgb[0]) * reflectedUp)) * scale;
  radiance.g += (surface.baseG * diffuseWeight * (groundRgb[1] + (skyRgb[1] - groundRgb[1]) * up) + (f0g * envA + envB) * (groundRgb[1] + (skyRgb[1] - groundRgb[1]) * reflectedUp)) * scale;
  radiance.b += (surface.baseB * diffuseWeight * (groundRgb[BLUE] + (skyRgb[BLUE] - groundRgb[BLUE]) * up) + (f0b * envA + envB) * (groundRgb[BLUE] + (skyRgb[BLUE] - groundRgb[BLUE]) * reflectedUp)) * scale;
}

// Khronos PBR Neutral。3 色を受け、0〜1 の 3 色を tone に書く
const tone = { r: 0, g: 0, b: 0 };
function neutralToneMap(red: number, green: number, blue: number): void {
  let r = red * EXPOSURE;
  let g = green * EXPOSURE;
  let b = blue * EXPOSURE;
  const smallest = Math.min(r, g, b);
  const offset = smallest < NEUTRAL_TOE ? smallest - NEUTRAL_TOE_SLOPE * smallest * smallest : NEUTRAL_OFFSET;
  r -= offset;
  g -= offset;
  b -= offset;
  const peak = Math.max(r, g, b);
  if (peak >= NEUTRAL_START) {
    const d = 1 - NEUTRAL_START;
    const newPeak = 1 - (d * d) / (peak + d - NEUTRAL_START);
    const ratio = newPeak / peak;
    r *= ratio;
    g *= ratio;
    b *= ratio;
    const mix = 1 - 1 / (NEUTRAL_DESATURATION * (peak - newPeak) + 1);
    r += (newPeak - r) * mix;
    g += (newPeak - g) * mix;
    b += (newPeak - b) * mix;
  }
  tone.r = r;
  tone.g = g;
  tone.b = b;
}

interface ShadeContext {
  readonly model: RenderModel;
  readonly setup: ViewSetup;
  readonly light: FurnitureLight;
  readonly shadowMap: ShadowMap;
}

// 1 つの点を塗り、表示の色（0〜1）を tone に書く。surface は computeSurface で書いた後
function shadeSurface(context: ShadeContext, material: RenderMaterial): void {
  if (material.unlit) {
    // 貼った絵は光で塗り直さない。線形の値を sRGB に戻すだけにする
    tone.r = surface.baseR;
    tone.g = surface.baseG;
    tone.b = surface.baseB;
    return;
  }
  const eye = context.setup.camera.position;
  let vx = eye.x - surface.x;
  let vy = eye.y - surface.y;
  let vz = eye.z - surface.z;
  const vLength = Math.sqrt(vx * vx + vy * vy + vz * vz) || 1;
  vx /= vLength;
  vy /= vLength;
  vz /= vLength;
  const nDotV = Math.max(MIN_DOT, surface.nx * vx + surface.ny * vy + surface.nz * vz);
  radiance.r = surface.emitR;
  radiance.g = surface.emitG;
  radiance.b = surface.emitB;
  const { key, fill } = context.light;
  const visibility = lightVisibility(context.shadowMap, surface.x, surface.y, surface.z, surface.nx, surface.ny, surface.nz);
  addDirectLight(key.directionToLight, key.rgb, key.intensity, visibility, vx, vy, vz, nDotV);
  addDirectLight(fill.directionToLight, fill.rgb, fill.intensity, 1, vx, vy, vz, nDotV);
  addAmbient(context.light, vx, vy, vz, nDotV);
  neutralToneMap(radiance.r, radiance.g, radiance.b);
}

function emptyMaps(pixels: number): TruthMaps {
  return {
    albedo: new Uint8Array(pixels * RGB),
    normals: new Float32Array(pixels * RGB),
    roughness: new Float32Array(pixels),
    materialIndex: new Uint8Array(pixels).fill(NO_MATERIAL),
  };
}

function writeMaps(maps: TruthMaps, pixel: number, materialIndex: number): void {
  const offset = pixel * RGB;
  maps.albedo[offset] = encodeSrgb(surface.baseR);
  maps.albedo[offset + 1] = encodeSrgb(surface.baseG);
  maps.albedo[offset + BLUE] = encodeSrgb(surface.baseB);
  maps.normals[offset] = surface.nx;
  maps.normals[offset + 1] = surface.ny;
  maps.normals[offset + BLUE] = surface.nz;
  maps.roughness[pixel] = surface.roughness;
  maps.materialIndex[pixel] = materialIndex;
}

// 背景。白い背景の色で塗り、足した影の条件では、床（Y = 0）に当たる光線の点の影の濃さで暗くする
function paintBackground(scene: FurnitureScene, setup: ViewSetup, ground: GroundShadow | null, display: Float32Array): void {
  const { camera, frame } = setup;
  const [red, green, blue] = scene.backdrop.rgb;
  const base = [(SRGB_TO_LINEAR[red] ?? 1), (SRGB_TO_LINEAR[green] ?? 1), (SRGB_TO_LINEAR[blue] ?? 1)];
  const strength = scene.backdrop.shadow?.strength ?? 0;
  const width = camera.imageWidthPx;
  const { right, up, forward, origin } = frame;
  // 画素の光線が床（Y = 0）に当たる点の、影の濃さで暗くした割合。床に当たらない光線は 1
  const shadeAt = (rightPx: number, upPx: number): number => {
    if (ground === null) return 1;
    const dx = forward.x * camera.focalPx + right.x * rightPx + up.x * upPx;
    const dy = forward.y * camera.focalPx + right.y * rightPx + up.y * upPx;
    const dz = forward.z * camera.focalPx + right.z * rightPx + up.z * upPx;
    if (dy >= 0) return 1;
    const distance = -origin.y / dy;
    return 1 - strength * groundDensity(ground, origin.x + distance * dx, origin.z + distance * dz);
  };
  for (let row = 0; row < camera.imageHeightPx; row += 1) {
    const upPx = camera.principalPointPx.y - (row + HALF);
    for (let column = 0; column < width; column += 1) {
      const offset = (row * width + column) * RGB;
      const shade = shadeAt(column + HALF - camera.principalPointPx.x, upPx);
      display[offset] = (base[0] ?? 1) * shade;
      display[offset + 1] = (base[1] ?? 1) * shade;
      display[offset + BLUE] = (base[BLUE] ?? 1) * shade;
    }
  }
}

// ---- 3 回目: 半透明の三角形を奥から重ねる ----

interface BlendTriangle {
  readonly primitive: number;
  readonly triangle: number;
  readonly depth: number;
}

function blendTriangles(model: RenderModel, setup: ViewSetup): BlendTriangle[] {
  const list: BlendTriangle[] = [];
  model.primitives.forEach((primitive, primitiveIndex) => {
    const material = model.materials[primitive.material];
    const projected = setup.projected[primitiveIndex];
    if (material?.alphaMode !== "BLEND" || projected === undefined) return;
    for (let triangle = 0; triangle < primitive.indices.length / XYZ; triangle += 1) {
      const a = primitive.indices[triangle * XYZ] ?? 0;
      const b = primitive.indices[triangle * XYZ + 1] ?? 0;
      const c = primitive.indices[triangle * XYZ + 2] ?? 0;
      list.push({ primitive: primitiveIndex, triangle, depth: ((projected.depth[a] ?? 0) + (projected.depth[b] ?? 0) + (projected.depth[c] ?? 0)) / XYZ });
    }
  });
  // 奥から手前へ。同じ深さは番号の順にして、並びを毎回同じにする
  return list.sort((first, second) => second.depth - first.depth || first.primitive - second.primitive || first.triangle - second.triangle);
}

function drawBlended(context: ShadeContext, display: Float32Array, mask: Uint8Array, maps: TruthMaps | null): void {
  const { model, setup } = context;
  const { camera } = setup;
  const width = camera.imageWidthPx;
  const height = camera.imageHeightPx;
  const keys = setup.gbuffer.keys;
  const coveredKeys = new Float64Array(keys.length);
  for (const item of blendTriangles(model, setup)) {
    const primitive = model.primitives[item.primitive];
    const projected = setup.projected[item.primitive];
    const material = primitive === undefined ? undefined : model.materials[primitive.material];
    if (primitive === undefined || projected === undefined || material === undefined) continue;
    if (!material.doubleSided && !isFrontFacing(primitive, item.triangle, camera.position)) continue;
    const t = item.triangle * XYZ;
    const a = primitive.indices[t] ?? 0;
    const b = primitive.indices[t + 1] ?? 0;
    const c = primitive.indices[t + 2] ?? 0;
    const visit: FragmentVisitor = (pixel, key, l1, l2) => {
      if (key <= (keys[pixel] ?? 0)) return;
      perspectiveWeights(projected, a, b, c, l1, l2);
      computeSurface(primitive, material, item.triangle, setup.lods.at(item.primitive, item.triangle, key), camera.position);
      shadeSurface(context, material);
      const alpha = Math.min(1, Math.max(0, surface.alpha));
      const offset = pixel * RGB;
      display[offset] = (tone.r * alpha) + (display[offset] ?? 0) * (1 - alpha);
      display[offset + 1] = (tone.g * alpha) + (display[offset + 1] ?? 0) * (1 - alpha);
      display[offset + BLUE] = (tone.b * alpha) + (display[offset + BLUE] ?? 0) * (1 - alpha);
      if (alpha < COVERAGE_ALPHA || key <= (coveredKeys[pixel] ?? 0)) return;
      coveredKeys[pixel] = key;
      mask[pixel] = 1;
      if (maps !== null) writeMaps(maps, pixel, primitive.material);
    };
    const triangleOnly = { ...primitive, indices: primitive.indices.subarray(t, t + XYZ) };
    rasterPrimitive(triangleOnly, projected, width, height, () => visit);
  }
}

// 表示の色（0〜1、sRGB に直す前の線形の値）を、写真の 0〜255 に直す
function quantize(display: Float32Array): Uint8Array {
  const rgb = new Uint8Array(display.length);
  for (let index = 0; index < display.length; index += 1) rgb[index] = encodeSrgb(display[index] ?? 0);
  return rgb;
}

export function renderFurnitureView(scene: FurnitureScene, viewIndex: number, options: RenderOptions = {}): FurnitureRender {
  const view = scene.views[viewIndex];
  if (view === undefined) throw new RangeError(`向きの番号は 0 から ${String(scene.views.length - 1)}（受け取った値: ${String(viewIndex)}）`);
  const { camera } = view;
  const { model } = scene;
  const light = options.light === "alternate" ? scene.lights.alternate : scene.lights.photo;
  const setup = rasterizeOpaque(model, camera);
  const pixels = camera.imageWidthPx * camera.imageHeightPx;
  const display = new Float32Array(pixels * RGB);
  const ground = scene.backdrop.shadow === null ? null : groundShadowFor(model, light.key, scene.backdrop.shadow);
  paintBackground(scene, setup, ground, display);
  const mask = new Uint8Array(pixels);
  const maps = options.withMaps === true ? emptyMaps(pixels) : null;
  const context: ShadeContext = { model, setup, light, shadowMap: shadowMapFor(model, light.key) };
  const { gbuffer } = setup;
  for (let pixel = 0; pixel < pixels; pixel += 1) {
    const primitiveIndex = gbuffer.primitive[pixel] ?? NO_PRIMITIVE;
    if (primitiveIndex === NO_PRIMITIVE) continue;
    const primitive = model.primitives[primitiveIndex];
    const projected = setup.projected[primitiveIndex];
    const material = primitive === undefined ? undefined : model.materials[primitive.material];
    if (primitive === undefined || projected === undefined || material === undefined) continue;
    const triangle = gbuffer.triangle[pixel] ?? 0;
    const t = triangle * XYZ;
    perspectiveWeights(projected, primitive.indices[t] ?? 0, primitive.indices[t + 1] ?? 0, primitive.indices[t + 2] ?? 0, gbuffer.l1[pixel] ?? 0, gbuffer.l2[pixel] ?? 0);
    computeSurface(primitive, material, triangle, setup.lods.at(primitiveIndex, triangle, gbuffer.keys[pixel] ?? 0), camera.position);
    shadeSurface(context, material);
    const offset = pixel * RGB;
    display[offset] = tone.r;
    display[offset + 1] = tone.g;
    display[offset + BLUE] = tone.b;
    mask[pixel] = 1;
    if (maps !== null) writeMaps(maps, pixel, primitive.material);
  }
  drawBlended(context, display, mask, maps);
  return { photo: { widthPx: camera.imageWidthPx, heightPx: camera.imageHeightPx, rgb: quantize(display) }, mask, maps };
}

// 家具の不透明な画素だけを求める（色は塗らない）。輪郭の正解を作るときに使う。
// 不透明な三角形の画素に、不透明度が COVERAGE_ALPHA 以上の半透明の三角形の画素を足す
export function renderMask(scene: Pick<FurnitureScene, "model">, camera: FurnitureCamera): Uint8Array {
  const { model } = scene;
  const setup = rasterizeOpaque(model, camera);
  const pixels = camera.imageWidthPx * camera.imageHeightPx;
  const mask = new Uint8Array(pixels);
  const { keys } = setup.gbuffer;
  for (let pixel = 0; pixel < pixels; pixel += 1) if ((setup.gbuffer.primitive[pixel] ?? NO_PRIMITIVE) !== NO_PRIMITIVE) mask[pixel] = 1;
  model.primitives.forEach((primitive, primitiveIndex) => {
    const material = model.materials[primitive.material];
    const projected = setup.projected[primitiveIndex];
    if (material?.alphaMode !== "BLEND" || projected === undefined) return;
    let currentTriangle = 0;
    const visit: FragmentVisitor = (pixel, key, l1, l2) => {
      if (key <= (keys[pixel] ?? 0)) return;
      const t = currentTriangle * XYZ;
      const a = primitive.indices[t] ?? 0;
      const b = primitive.indices[t + 1] ?? 0;
      const c = primitive.indices[t + 2] ?? 0;
      perspectiveWeights(projected, a, b, c, l1, l2);
      if (baseAlpha(material, primitive, a, b, c, setup.lods.at(primitiveIndex, currentTriangle, key)) >= COVERAGE_ALPHA) mask[pixel] = 1;
    };
    rasterPrimitive(primitive, projected, camera.imageWidthPx, camera.imageHeightPx, (triangle) => {
      if (!material.doubleSided && !isFrontFacing(primitive, triangle, camera.position)) return null;
      currentTriangle = triangle;
      return visit;
    });
  });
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
