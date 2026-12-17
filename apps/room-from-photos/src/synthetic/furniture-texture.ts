// 模様の絵を、描くための形に直して引く（Issue #59）。外の部品は使わない。
// 色の模様（基本色・光る色）は sRGB から線形の値に直し、それ以外（法線・粗さ・金属・遮蔽）は 0〜1 にそのまま割る。
// 縮小の段（mip）は 2×2 の平均で作り、引くときは 2 段の双線形の補間を、段の間でさらに線で結ぶ（三線形）。
import type { DecodedImage } from "./cc0/jpeg.ts";
import type { TextureSampler, TextureTransform } from "./cc0/gltf.ts";
import type { MipLevel, Texture, TextureBinding } from "./furniture-types.ts";

const MAX_CHANNEL = 255;
const REPEAT = 10497;
const MIRRORED_REPEAT = 33648;
const HALF = 0.5;
const QUARTER = 0.25;
// sRGB の式（IEC 61966-2-1）の折れ目と係数
const SRGB_KNEE = 0.04045;
const SRGB_LINEAR_SLOPE = 12.92;
const SRGB_OFFSET = 0.055;
const SRGB_SCALE = 1.055;
const SRGB_GAMMA = 2.4;
const BLUE = 2;
const ALPHA = 3;

export type ColorSpace = "srgb" | "linear";

// 模様の 1 辺の画素数の log2 の表（4,096 まで）。画素ごとに Math.log2 を呼ばないため
const LOG2_TABLE_SIZE = 4097;
const LOG2_SIZE: Float64Array = (() => {
  const table = new Float64Array(LOG2_TABLE_SIZE);
  for (let size = 1; size < LOG2_TABLE_SIZE; size += 1) table[size] = Math.log2(size);
  return table;
})();

// 0〜255 の sRGB の値を、線形の 0〜1 に直す表
export const SRGB_TO_LINEAR: Float32Array = (() => {
  const table = new Float32Array(MAX_CHANNEL + 1);
  for (let value = 0; value <= MAX_CHANNEL; value += 1) {
    const unit = value / MAX_CHANNEL;
    table[value] = unit <= SRGB_KNEE ? unit / SRGB_LINEAR_SLOPE : ((unit + SRGB_OFFSET) / SRGB_SCALE) ** SRGB_GAMMA;
  }
  return table;
})();

// 元の段の 2×2 画素（列 x0・x1、行 y0・y1）の平均を、averaged の at 番目の画素に書く
function averageBlock(level: MipLevel, channels: number, x0: number, x1: number, y0: number, y1: number, averaged: Float32Array, at: number): void {
  const { data: source, widthPx: sourceWidth } = level;
  for (let channel = 0; channel < channels; channel += 1) {
    const sum =
      (source[(y0 * sourceWidth + x0) * channels + channel] ?? 0) +
      (source[(y0 * sourceWidth + x1) * channels + channel] ?? 0) +
      (source[(y1 * sourceWidth + x0) * channels + channel] ?? 0) +
      (source[(y1 * sourceWidth + x1) * channels + channel] ?? 0);
    averaged[at * channels + channel] = sum * QUARTER;
  }
}

// 1 段下の縮小。2×2 画素の平均で作る。大きさが 1 画素の向きは、同じ画素を 2 度足す
function downsample(level: MipLevel, channels: number): MipLevel {
  const widthPx = Math.max(1, level.widthPx >> 1);
  const heightPx = Math.max(1, level.heightPx >> 1);
  const averaged = new Float32Array(widthPx * heightPx * channels);
  const { widthPx: sourceWidth, heightPx: sourceHeight } = level;
  for (let y = 0; y < heightPx; y += 1) {
    const y0 = Math.min(sourceHeight - 1, y * 2);
    const y1 = Math.min(sourceHeight - 1, y * 2 + 1);
    for (let x = 0; x < widthPx; x += 1) {
      averageBlock(level, channels, Math.min(sourceWidth - 1, x * 2), Math.min(sourceWidth - 1, x * 2 + 1), y0, y1, averaged, y * widthPx + x);
    }
  }
  return { widthPx, heightPx, data: averaged };
}

// 復号した絵から、縮小の段のそろった模様を作る
export function textureFromImage(name: string, image: DecodedImage, space: ColorSpace): Texture {
  const { channels, widthPx, heightPx } = image;
  const base = new Float32Array(image.data.length);
  for (let index = 0; index < base.length; index += 1) {
    const value = image.data[index] ?? 0;
    base[index] = space === "srgb" ? (SRGB_TO_LINEAR[value] ?? 0) : value / MAX_CHANNEL;
  }
  const levels: MipLevel[] = [{ widthPx, heightPx, data: base }];
  let last = levels[0];
  while (last !== undefined && (last.widthPx > 1 || last.heightPx > 1)) {
    last = downsample(last, channels);
    levels.push(last);
  }
  return { name, channels, levels };
}

// 1 色だけの模様（偽物の単色や、模様の無い材質の代わり）。値は線形
export function solidTexture(name: string, rgb: readonly [number, number, number]): Texture {
  return { name, channels: 3, levels: [{ widthPx: 1, heightPx: 1, data: Float32Array.from(rgb) }] };
}

const wrap = (index: number, size: number, mode: number): number => {
  if (mode === REPEAT) {
    // 2 の累乗の大きさなら、余りの代わりにビットの積で求める（どちらも同じ値）
    if ((size & (size - 1)) === 0) return index & (size - 1);
    return ((index % size) + size) % size;
  }
  if (mode === MIRRORED_REPEAT) {
    const period = size * 2;
    const folded = ((index % period) + period) % period;
    return folded < size ? folded : period - 1 - folded;
  }
  return index < 0 ? 0 : index >= size ? size - 1 : index;
};

// 1 段の双線形の補間。out の 0〜3 に、赤・緑・青・不透明度を足し込む（weight を掛けて）
function bilinearInto(level: MipLevel, channels: number, sampler: TextureSampler, u: number, v: number, weight: number, out: Float64Array): void {
  const { widthPx, heightPx, data } = level;
  const x = u * widthPx - HALF;
  const y = v * heightPx - HALF;
  const xFloor = Math.floor(x);
  const yFloor = Math.floor(y);
  const fx = x - xFloor;
  const fy = y - yFloor;
  const xa = wrap(xFloor, widthPx, sampler.wrapS);
  const xb = wrap(xFloor + 1, widthPx, sampler.wrapS);
  const ya = wrap(yFloor, heightPx, sampler.wrapT);
  const yb = wrap(yFloor + 1, heightPx, sampler.wrapT);
  const w00 = (1 - fx) * (1 - fy) * weight;
  const w10 = fx * (1 - fy) * weight;
  const w01 = (1 - fx) * fy * weight;
  const w11 = fx * fy * weight;
  const i00 = (ya * widthPx + xa) * channels;
  const i10 = (ya * widthPx + xb) * channels;
  const i01 = (yb * widthPx + xa) * channels;
  const i11 = (yb * widthPx + xb) * channels;
  if (channels === 1) {
    const value = (data[i00] ?? 0) * w00 + (data[i10] ?? 0) * w10 + (data[i01] ?? 0) * w01 + (data[i11] ?? 0) * w11;
    out[0] = (out[0] ?? 0) + value;
    out[1] = (out[1] ?? 0) + value;
    out[BLUE] = (out[BLUE] ?? 0) + value;
    out[ALPHA] = (out[ALPHA] ?? 0) + weight;
    return;
  }
  for (let channel = 0; channel < channels; channel += 1) {
    out[channel] =
      (out[channel] ?? 0) +
      (data[i00 + channel] ?? 0) * w00 +
      (data[i10 + channel] ?? 0) * w10 +
      (data[i01 + channel] ?? 0) * w01 +
      (data[i11 + channel] ?? 0) * w11;
  }
  if (channels === 3) out[ALPHA] = (out[ALPHA] ?? 0) + weight;
}

// KHR_texture_transform を当てた UV を out の 0 と 1 に書く
const transformed = { u: 0, v: 0 };
function applyTransform(transform: TextureTransform | null, u: number, v: number): void {
  if (transform === null) {
    transformed.u = u;
    transformed.v = v;
    return;
  }
  const su = u * transform.scale[0];
  const sv = v * transform.scale[1];
  const cos = Math.cos(transform.rotation);
  const sin = Math.sin(transform.rotation);
  transformed.u = cos * su + sin * sv + transform.offset[0];
  transformed.v = -sin * su + cos * sv + transform.offset[1];
}

// 模様を引く。lodBase は、模様の 1 辺を 1 とした UV の 1 画素あたりの長さの log2（三角形ごとの値）。
// out の 0〜3 に、赤・緑・青・不透明度（線形）を書く。1 成分の模様は 3 色に同じ値を入れる。
// trilinear が true なら 2 段を線で結び、false なら近い方の 1 段だけを引く（色でない模様は、継ぎ目が目立たないので 1 段で足りる）
export function sampleTexture(binding: TextureBinding, u: number, v: number, lodBase: number, out: Float64Array, trilinear = true): void {
  out[0] = 0;
  out[1] = 0;
  out[BLUE] = 0;
  out[ALPHA] = 0;
  const { texture, sampler } = binding;
  applyTransform(binding.transform, u, v);
  const levels = texture.levels;
  const top = levels[0];
  if (top === undefined) return;
  const lastLevel = levels.length - 1;
  const lod = lodBase + (LOG2_SIZE[Math.max(top.widthPx, top.heightPx)] ?? Math.log2(Math.max(top.widthPx, top.heightPx)));
  if (!(lod > 0) || lastLevel === 0) {
    bilinearInto(top, texture.channels, sampler, transformed.u, transformed.v, 1, out);
    return;
  }
  if (lod >= lastLevel) {
    const level = levels[lastLevel];
    if (level !== undefined) bilinearInto(level, texture.channels, sampler, transformed.u, transformed.v, 1, out);
    return;
  }
  if (!trilinear) {
    const level = levels[Math.round(lod)];
    if (level !== undefined) bilinearInto(level, texture.channels, sampler, transformed.u, transformed.v, 1, out);
    return;
  }
  const lower = Math.floor(lod);
  const fraction = lod - lower;
  const fine = levels[lower];
  const coarse = levels[lower + 1];
  if (fine !== undefined) bilinearInto(fine, texture.channels, sampler, transformed.u, transformed.v, 1 - fraction, out);
  if (coarse !== undefined) bilinearInto(coarse, texture.channels, sampler, transformed.u, transformed.v, fraction, out);
}
