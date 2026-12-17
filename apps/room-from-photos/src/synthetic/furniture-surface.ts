// 立体の表面から、面積の重みを付けて点を引き、材質の正解と基本色のばらつきを測る（Issue #59）。
// 点は三角形ごとに、面積に比べた数だけ、決まった並び（R2 の低食い違いの数列）で置く。乱数は使わないので、毎回同じ点になる。
// 基本色・粗さ・金属らしさは、模様のいちばん細かい段から引く。
import { deltaE2000, linearRgbToLab, weightedMedian, type Lab } from "./furniture-color.ts";
import { encodeSrgb } from "./furniture-render.ts";
import { sampleTexture } from "./furniture-texture.ts";
import type { BaseColorVariation, MaterialTruth, RenderMaterial, RenderModel, TextureBinding } from "./furniture-types.ts";

// 1 個の家具から引く点の数の目安
const TARGET_SAMPLES = 20000;
// R2 の数列の 2 つの係数（1/φ₂ と 1/φ₂²。φ₂ は x³ = x + 1 の実根）
const R2_U = 0.7548776662466927;
const R2_V = 0.5698402909980532;
const HALF = 0.5;
const XYZ = 3;
const UV = 2;
const BLUE = 2;
const SQRT2 = Math.SQRT2;
const RIGHT_ANGLE_DEG = 90;
const DEG_PER_RAD = 180 / Math.PI;
// 描く側と同じ粗さの下限
const MIN_ROUGHNESS = 0.045;
// いちばん細かい段を引くための値（どの三角形でも段 0 になる）
const FINEST_LOD = Number.NEGATIVE_INFINITY;

export interface SurfaceSample {
  readonly material: number;
  readonly weight: number;
  readonly linearRgb: readonly [number, number, number];
  readonly roughness: number;
  readonly metallic: number;
}

const sampled = new Float64Array(4);

function lookup(binding: TextureBinding | null, uv: Float32Array | null, uv1: Float32Array | null, weights: readonly number[], vertices: readonly number[]): boolean {
  if (binding === null) return false;
  const set = binding.texCoord === 1 ? uv1 : uv;
  if (set === null) return false;
  let u = 0;
  let v = 0;
  vertices.forEach((vertex, k) => {
    u += (weights[k] ?? 0) * (set[vertex * UV] ?? 0);
    v += (weights[k] ?? 0) * (set[vertex * UV + 1] ?? 0);
  });
  sampleTexture(binding, u, v, FINEST_LOD, sampled, false);
  return true;
}

function sampleMaterial(material: RenderMaterial, uv: Float32Array | null, uv1: Float32Array | null, weights: readonly number[], vertices: readonly number[]): Omit<SurfaceSample, "material" | "weight"> {
  const [fr, fg, fb] = material.baseColorFactor;
  let red = fr;
  let green = fg;
  let blue = fb;
  if (lookup(material.baseColor, uv, uv1, weights, vertices)) {
    red *= sampled[0] ?? 0;
    green *= sampled[1] ?? 0;
    blue *= sampled[BLUE] ?? 0;
  }
  let roughness = material.roughnessFactor;
  let metallic = material.metallicFactor;
  if (lookup(material.metallicRoughness, uv, uv1, weights, vertices)) {
    roughness *= sampled[1] ?? 1;
    metallic *= sampled[BLUE] ?? 1;
  }
  return { linearRgb: [red, green, blue], roughness, metallic };
}

// 表面の点を引く。三角形の面積の合計を TARGET_SAMPLES で割った面積ごとに 1 点（小さな三角形にも 1 点）。
// 大きな三角形にも上限を付けない。敷物の板は三角形 12 個なので、上限を付けると上の面の点が 128 個に減る
export function sampleSurface(model: RenderModel): SurfaceSample[] {
  let totalArea = 0;
  const areas = model.primitives.map((primitive) => {
    const list = new Float64Array(primitive.indices.length / XYZ);
    for (let triangle = 0; triangle < list.length; triangle += 1) {
      const p = primitive.positions;
      const a = (primitive.indices[triangle * XYZ] ?? 0) * XYZ;
      const b = (primitive.indices[triangle * XYZ + 1] ?? 0) * XYZ;
      const c = (primitive.indices[triangle * XYZ + 2] ?? 0) * XYZ;
      const e1 = [0, 1, 2].map((k) => (p[b + k] ?? 0) - (p[a + k] ?? 0));
      const e2 = [0, 1, 2].map((k) => (p[c + k] ?? 0) - (p[a + k] ?? 0));
      const cross = Math.hypot((e1[1] ?? 0) * (e2[2] ?? 0) - (e1[2] ?? 0) * (e2[1] ?? 0), (e1[2] ?? 0) * (e2[0] ?? 0) - (e1[0] ?? 0) * (e2[2] ?? 0), (e1[0] ?? 0) * (e2[1] ?? 0) - (e1[1] ?? 0) * (e2[0] ?? 0));
      list[triangle] = cross * HALF;
      totalArea += cross * HALF;
    }
    return list;
  });
  const areaPerSample = totalArea / TARGET_SAMPLES;
  const samples: SurfaceSample[] = [];
  model.primitives.forEach((primitive, primitiveIndex) => {
    const material = model.materials[primitive.material];
    const list = areas[primitiveIndex];
    if (material === undefined || list === undefined) return;
    list.forEach((area, triangle) => {
      if (area <= 0) return;
      const count = Math.max(1, Math.round(area / areaPerSample));
      const vertices = [primitive.indices[triangle * XYZ] ?? 0, primitive.indices[triangle * XYZ + 1] ?? 0, primitive.indices[triangle * XYZ + 2] ?? 0];
      for (let k = 0; k < count; k += 1) {
        let u = (HALF + R2_U * k) % 1;
        let v = (HALF + R2_V * k) % 1;
        if (u + v > 1) {
          u = 1 - u;
          v = 1 - v;
        }
        const weights = [1 - u - v, u, v];
        samples.push({ material: primitive.material, weight: area / count, ...sampleMaterial(material, primitive.texcoords0, primitive.texcoords1, weights, vertices) });
      }
    });
  });
  return samples;
}

// GGX の山の高さが半分になる角（度）。粗さ r の α = r²、cos²θ = (√2 α² − 1) / (α² − 1)。
// α² が 1/√2 より大きい（とても粗い）と、山は 90 度まで半分に落ちないので 90 度とする
export function highlightHalfAngleDeg(roughness: number): number {
  const alpha = Math.max(MIN_ROUGHNESS, roughness) ** 2;
  const alpha2 = alpha * alpha;
  // α² = 1 では式の分母が 0 になるので、式に入る前に分ける
  if (alpha2 * SQRT2 >= 1) return RIGHT_ANGLE_DEG;
  const cos2 = (SQRT2 * alpha2 - 1) / (alpha2 - 1);
  return Math.acos(Math.min(1, Math.sqrt(cos2))) * DEG_PER_RAD;
}

const toSrgb = (rgb: readonly [number, number, number]): readonly [number, number, number] => [encodeSrgb(rgb[0]), encodeSrgb(rgb[1]), encodeSrgb(rgb[2])];

function weightedMeanRgb(samples: readonly SurfaceSample[]): readonly [number, number, number] {
  let total = 0;
  const sums = [0, 0, 0];
  for (const sample of samples) {
    total += sample.weight;
    for (let channel = 0; channel < XYZ; channel += 1) sums[channel] = (sums[channel] ?? 0) + sample.weight * (sample.linearRgb[channel] ?? 0);
  }
  return [(sums[0] ?? 0) / total, (sums[1] ?? 0) / total, (sums[BLUE] ?? 0) / total];
}

export function materialTruths(model: RenderModel, samples: readonly SurfaceSample[]): MaterialTruth[] {
  return model.materials.map((material, index) => {
    const own = samples.filter((sample) => sample.material === index);
    const area = own.reduce((sum, sample) => sum + sample.weight, 0);
    const mean = (pick: (sample: SurfaceSample) => number): number => (area > 0 ? own.reduce((sum, sample) => sum + sample.weight * pick(sample), 0) / area : 0);
    const roughness = area > 0 ? mean((sample) => sample.roughness) : material.roughnessFactor;
    return {
      name: material.name,
      alphaMode: material.alphaMode,
      hasNormalMap: material.normal !== null,
      normalScale: material.normal?.scale ?? 0,
      meanRoughness: roughness,
      meanMetallic: area > 0 ? mean((sample) => sample.metallic) : material.metallicFactor,
      highlightHalfAngleDeg: highlightHalfAngleDeg(roughness),
      meanBaseRgb: area > 0 ? toSrgb(weightedMeanRgb(own)) : toSrgb([material.baseColorFactor[0], material.baseColorFactor[1], material.baseColorFactor[2]]),
      surfaceAreaM2: area,
    };
  });
}

// 基本色のばらつき。平均の色（線形で平均して sRGB に直した色）と各点の色の ΔE2000 の、面積の重みつきの中央値
export function baseColorVariation(samples: readonly SurfaceSample[]): BaseColorVariation {
  const mean = weightedMeanRgb(samples);
  const meanLab: Lab = linearRgbToLab(...mean);
  const differences = samples.map((sample) => deltaE2000(meanLab, linearRgbToLab(...sample.linearRgb)));
  return { meanRgb: toSrgb(mean), medianDeltaE2000: weightedMedian(differences, samples.map((sample) => sample.weight)), samples: samples.length };
}
