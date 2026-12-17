// 作り物の家具の試験（Issue #59）で使う道具。違う画素を数えることと、記録した要約値を読むこと。
// ファイル名が .test.ts で終わらないので、これ自体は試験として回らない。
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import type { Photo } from "../../src/synthetic/room-types.ts";
import { isFields } from "../../src/shared/narrow.ts";

const DIGESTS_PATH = new URL("../fixtures/synthetic-furniture-digests.json", import.meta.url);
const RGB_CHANNELS = 3;

export function countDifferentPixels(first: Photo, second: Photo): number {
  assert.equal(second.widthPx, first.widthPx);
  assert.equal(second.heightPx, first.heightPx);
  let different = 0;
  for (let offset = 0; offset < first.rgb.length; offset += RGB_CHANNELS) {
    const isSame =
      first.rgb[offset] === second.rgb[offset] &&
      first.rgb[offset + 1] === second.rgb[offset + 1] &&
      first.rgb[offset + 2] === second.rgb[offset + 2];
    if (!isSame) different += 1;
  }
  return different;
}

// 2 枚の写った画素の並び（1 が家具）の、違う画素の数。75 万画素の配列を deepEqual で比べると、
// 落ちたときに差分の文が大きくなるので、数だけを返す
export function countMaskDifferences(first: Uint8Array, second: Uint8Array): number {
  assert.equal(second.length, first.length);
  let different = 0;
  for (let pixel = 0; pixel < first.length; pixel += 1) if (first[pixel] !== second[pixel]) different += 1;
  return different;
}

// 記録した要約値。キーは家具か偽物の ID で、値は 8 方向の絵の SHA-256 の並び。
// node scripts/synthetic-furniture.ts --write-digests が書き、--check-determinism が全部を突き合わせる
export function readRecordedDigests(): Readonly<Record<string, unknown>> {
  const parsed: unknown = JSON.parse(readFileSync(DIGESTS_PATH, "utf8"));
  assert.ok(isFields(parsed), "要約値のファイルがオブジェクトでない");
  return parsed;
}
