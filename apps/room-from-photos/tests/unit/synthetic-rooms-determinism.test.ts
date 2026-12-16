// Issue #58 の条件 3: 同じ種から作ると、同じ写真になる。
// 2 回作って画素を 1 つずつ突き合わせる。日をまたいでも同じかは、記録した要約値（SHA-256）と比べて確かめる。
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";
import { photoDigest } from "../../scripts/photo-digest.ts";
import { renderRoomPhoto } from "../../src/synthetic/render-photo.ts";
import { ROOM_CATALOG } from "../../src/synthetic/room-catalog.ts";
import { buildRoomTruth } from "../../src/synthetic/room-generator.ts";
import type { CatalogEntry, Photo } from "../../src/synthetic/room-types.ts";
import { isFields } from "../../src/shared/narrow.ts";

const DIGESTS_PATH = new URL("../fixtures/synthetic-photo-digests.json", import.meta.url);
const RGB_CHANNELS = 3;

const countDifferentPixels = (first: Photo, second: Photo): number => {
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
};

const photoFromSeed = (entry: CatalogEntry): Photo => renderRoomPhoto(buildRoomTruth(entry));

const readRecordedDigests = (): Readonly<Record<string, unknown>> => {
  const parsed: unknown = JSON.parse(readFileSync(DIGESTS_PATH, "utf8"));
  assert.ok(isFields(parsed), "要約値のファイルがオブジェクトでない");
  return parsed;
};

describe("同じ種から同じ写真（Issue #58 の条件 3）", () => {
  it("34 個とも、正解と写真を 2 回作ると、違う画素が 0 個", () => {
    const differences = ROOM_CATALOG.map((entry) => ({
      id: entry.id,
      differentPixels: countDifferentPixels(photoFromSeed(entry), photoFromSeed(entry)),
    }));
    assert.equal(differences.length, 34);
    assert.deepEqual(
      differences.filter((difference) => difference.differentPixels > 0),
      [],
    );
  });

  it("34 個とも、写真の要約値が記録した値と同じ", () => {
    const recorded = readRecordedDigests();
    assert.equal(ROOM_CATALOG.length, 34);
    assert.deepEqual(Object.keys(recorded).sort(), ROOM_CATALOG.map((entry) => entry.id).sort());
    for (const entry of ROOM_CATALOG) {
      assert.equal(photoDigest(photoFromSeed(entry)), recorded[entry.id], entry.id);
    }
  });

  it("種を変えると、写真が変わる", () => {
    const [entry] = ROOM_CATALOG;
    assert.ok(entry !== undefined);
    const other = { ...entry, seed: entry.seed + 1 };
    assert.ok(countDifferentPixels(photoFromSeed(entry), photoFromSeed(other)) > 0);
  });
});
