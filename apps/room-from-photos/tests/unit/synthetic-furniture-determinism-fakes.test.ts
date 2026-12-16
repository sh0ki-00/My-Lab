// Issue #59 の条件 4: 同じ種から作ると、同じ絵になる（偽物の全部）。本物の 21 個は synthetic-furniture-determinism.test.ts で見る。
// 偽物は元の家具の種から作るので、元の家具を種から作り直し、偽物を作って 8 方向とも 2 回描き、画素を突き合わせる。
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { photoDigest } from "../../scripts/photo-digest.ts";
import { FURNITURE_CATALOG } from "../../src/synthetic/furniture-catalog.ts";
import { buildFakeFurniture, listFurnitureFakes, renderFakeView } from "../../src/synthetic/furniture-fakes.ts";
import { buildFurnitureTruth } from "../../src/synthetic/furniture-generator.ts";
import type { FakeEntry } from "../../src/synthetic/furniture-types.ts";
import type { Photo } from "../../src/synthetic/room-types.ts";
import { countDifferentPixels, readRecordedDigests } from "./synthetic-furniture-helpers.ts";

const VIEW_COUNT = 8;
const SPEC_TOTAL = 21;

const fakePhotosFromSeed = (fakeEntry: FakeEntry): readonly Photo[] => {
  const sourceEntry = FURNITURE_CATALOG.find((entry) => entry.id === fakeEntry.sourceId);
  assert.ok(sourceEntry !== undefined);
  const fake = buildFakeFurniture(fakeEntry, buildFurnitureTruth(sourceEntry));
  return fake.scene.views.map((view) => renderFakeView(fake, view.index).photo);
};

const fakes = listFurnitureFakes(FURNITURE_CATALOG.map((entry) => buildFurnitureTruth(entry)));
const firstPhotos = new Map<string, readonly Photo[]>();

describe("同じ種から同じ絵・偽物の全部（Issue #59 の条件 4）", () => {
  it("偽物の全部が、8 方向を 2 回作ると、違う画素が 0 個", () => {
    assert.ok(fakes.length > 0);
    const differences = fakes.flatMap((fakeEntry) => {
      const first = fakePhotosFromSeed(fakeEntry);
      const second = fakePhotosFromSeed(fakeEntry);
      firstPhotos.set(fakeEntry.id, first);
      assert.equal(first.length, VIEW_COUNT);
      assert.equal(second.length, VIEW_COUNT);
      return first.map((photo, index) => {
        const again = second[index];
        assert.ok(again !== undefined, `${fakeEntry.id} の 2 回目の ${String(index)} 番が無い`);
        return { id: `${fakeEntry.id}-${String(index)}`, pixels: countDifferentPixels(photo, again) };
      });
    });
    assert.equal(differences.length, fakes.length * VIEW_COUNT);
    assert.deepEqual(
      differences.filter((difference) => difference.pixels > 0),
      [],
    );
  });

  it("偽物の全部の絵の要約値が記録した値と同じで、記録の ID は本物と偽物でちょうど", () => {
    const recorded = readRecordedDigests();
    const ids = [...FURNITURE_CATALOG.map((entry) => entry.id), ...fakes.map((fake) => fake.id)];
    assert.equal(ids.length, SPEC_TOTAL + fakes.length);
    assert.deepEqual(Object.keys(recorded).sort(), [...ids].sort());
    for (const fake of fakes) {
      const photos = firstPhotos.get(fake.id);
      assert.ok(photos !== undefined, `${fake.id} を作っていない`);
      assert.deepEqual(
        photos.map((photo) => photoDigest(photo)),
        recorded[fake.id],
        fake.id,
      );
    }
  });
});
