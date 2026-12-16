// Issue #59 の条件 4: 同じ種から作ると、同じ絵になる（本物の 21 個）。偽物は synthetic-furniture-determinism-fakes.test.ts で見る。
// 21 個を 8 方向とも 2 回作って画素を 1 つずつ突き合わせる。日をまたいでも同じかは、記録した要約値（SHA-256）と比べて確かめる。
// 2 つのファイルに分けたのは、node:test がファイルごとに並べて回し、単体の試験の合計時間を縮めるため。
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { photoDigest } from "../../scripts/photo-digest.ts";
import { FURNITURE_CATALOG } from "../../src/synthetic/furniture-catalog.ts";
import { buildFurnitureTruth } from "../../src/synthetic/furniture-generator.ts";
import { renderFurnitureView } from "../../src/synthetic/furniture-render.ts";
import type { FurnitureCatalogEntry } from "../../src/synthetic/furniture-types.ts";
import type { Photo } from "../../src/synthetic/room-types.ts";
import { countDifferentPixels, readRecordedDigests } from "./synthetic-furniture-helpers.ts";

const VIEW_COUNT = 8;
const SPEC_TOTAL = 21;

// 1 回分の作り直し。正解を種から作り直してから 8 方向を描く
const photosFromSeed = (entry: FurnitureCatalogEntry): readonly Photo[] => {
  const truth = buildFurnitureTruth(entry);
  return truth.views.map((view) => renderFurnitureView(truth, view.index).photo);
};

const firstPhotos = new Map<string, readonly Photo[]>();

describe("同じ種から同じ絵・本物の 21 個（Issue #59 の条件 4）", () => {
  it("21 個とも、8 方向を 2 回作ると、違う画素が 0 個", () => {
    assert.equal(FURNITURE_CATALOG.length, SPEC_TOTAL);
    const differences = FURNITURE_CATALOG.flatMap((entry) => {
      const first = photosFromSeed(entry);
      const second = photosFromSeed(entry);
      firstPhotos.set(entry.id, first);
      assert.equal(first.length, VIEW_COUNT);
      assert.equal(second.length, VIEW_COUNT);
      return first.map((photo, index) => {
        const again = second[index];
        assert.ok(again !== undefined, `${entry.id} の 2 回目の ${String(index)} 番が無い`);
        return { id: `${entry.id}-${String(index)}`, pixels: countDifferentPixels(photo, again) };
      });
    });
    assert.equal(differences.length, SPEC_TOTAL * VIEW_COUNT);
    assert.deepEqual(
      differences.filter((difference) => difference.pixels > 0),
      [],
    );
  });

  it("21 個の 168 枚の要約値が、記録した値と同じ", () => {
    const recorded = readRecordedDigests();
    let compared = 0;
    for (const entry of FURNITURE_CATALOG) {
      const photos = firstPhotos.get(entry.id);
      assert.ok(photos !== undefined, `${entry.id} を作っていない`);
      assert.deepEqual(
        photos.map((photo) => photoDigest(photo)),
        recorded[entry.id],
        entry.id,
      );
      compared += photos.length;
    }
    assert.equal(compared, SPEC_TOTAL * VIEW_COUNT);
  });

  it("種を変えると、絵が変わる", () => {
    const [entry] = FURNITURE_CATALOG;
    assert.ok(entry !== undefined);
    const [photo] = photosFromSeed(entry);
    const [other] = photosFromSeed({ ...entry, seed: entry.seed + 1 });
    assert.ok(photo !== undefined && other !== undefined);
    assert.ok(countDifferentPixels(photo, other) > 0);
  });
});
