// Issue #59 の条件 4: 同じ種と同じ立体から作ると、同じ絵になる。
// 単体の試験では、3 条件から 1 個ずつ（F01 白い背景、F02 足した影、F19 望遠と半透明のガラス）と、偽物 2 個を選び、
// 置き場から立体を読み直して 2 回作り、画素を 1 つずつ突き合わせ、記録した要約値（SHA-256）とも比べる。
// 本物 21 個と偽物 20 個の 8 方向の全部は、node scripts/synthetic-furniture.ts --check-determinism で同じことを確かめる
// （この機械で 1 回 120.4〜123.4 秒掛かり、単体の試験の合計 60 秒に収まらないため。結果は tmp/flow/room-impl/59/self-check.md）。
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { buildCatalogFurniture, readReadyManifest } from "../../scripts/furniture-sources.ts";
import { photoDigest } from "../../scripts/photo-digest.ts";
import { FURNITURE_CATALOG } from "../../src/synthetic/furniture-catalog.ts";
import { buildFakeFurniture, listFurnitureFakes, renderFakeView } from "../../src/synthetic/furniture-fakes.ts";
import { renderFurnitureView } from "../../src/synthetic/furniture-render.ts";
import type { FurnitureCatalogEntry } from "../../src/synthetic/furniture-types.ts";
import type { Photo } from "../../src/synthetic/room-types.ts";
import { countDifferentPixels, readRecordedDigests } from "./synthetic-furniture-helpers.ts";

const VIEW_COUNT = 8;
const REAL_COUNT = 21;
const FAKE_COUNT = 20;
const SHA256_HEX = /^[0-9a-f]{64}$/;
// 選んだ家具と向き。0 番（正面）と、後ろ寄りの 5 番
const PICKED = ["F01", "F02", "F19"] as const;
const PICKED_VIEWS = [0, 5] as const;
// 選んだ偽物と向き
const PICKED_FAKES = [
  { id: "F09-solid", view: 1 },
  { id: "F04-box", view: 6 },
] as const;

const entryOf = (id: string): FurnitureCatalogEntry => {
  const entry = FURNITURE_CATALOG.find((candidate) => candidate.id === id);
  assert.ok(entry !== undefined, id);
  return entry;
};

// 1 回分の作り直し。目録と立体を置き場から読み直し、正解を種から作ってから描く
const photosFromSeed = (entry: FurnitureCatalogEntry): Photo[] => {
  const built = buildCatalogFurniture(entry, readReadyManifest());
  return PICKED_VIEWS.map((view) => renderFurnitureView(built.scene, view).photo);
};

const fakePhotoFromSeed = (fakeId: string, view: number): Photo => {
  const built = buildCatalogFurniture(entryOf(fakeId.slice(0, fakeId.indexOf("-"))), readReadyManifest());
  const entry = listFurnitureFakes([built.truth]).find((candidate) => candidate.id === fakeId);
  assert.ok(entry !== undefined, `${fakeId} が偽物の一覧に無い`);
  return renderFakeView(buildFakeFurniture(entry, built), view).photo;
};

describe("同じ種から同じ絵（Issue #59 の条件 4）", () => {
  it("記録した要約値は、本物 21 個と偽物 20 個の 8 方向の分がちょうどあり、どれも SHA-256", () => {
    const recorded = readRecordedDigests();
    assert.equal(Object.keys(recorded).length, REAL_COUNT + FAKE_COUNT);
    for (const entry of FURNITURE_CATALOG) assert.ok(Object.hasOwn(recorded, entry.id), entry.id);
    for (const [id, digests] of Object.entries(recorded)) {
      assert.ok(Array.isArray(digests) && digests.length === VIEW_COUNT, id);
      for (const digest of digests) assert.match(String(digest), SHA256_HEX, id);
    }
  });

  it("3 条件から 1 個ずつ、2 方向を 2 回作ると違う画素が 0 個で、記録した要約値と同じ", () => {
    const recorded = readRecordedDigests();
    for (const id of PICKED) {
      const first = photosFromSeed(entryOf(id));
      const second = photosFromSeed(entryOf(id));
      PICKED_VIEWS.forEach((view, index) => {
        const photo = first[index];
        const again = second[index];
        assert.ok(photo !== undefined && again !== undefined);
        assert.equal(countDifferentPixels(photo, again), 0, `${id} の ${String(view)} 番`);
        const digests = recorded[id];
        assert.ok(Array.isArray(digests));
        assert.equal(photoDigest(photo), digests[view], `${id} の ${String(view)} 番の要約値`);
      });
    }
  });

  it("偽物 2 個（単色と箱）も、元の家具から 2 回作ると違う画素が 0 個で、記録した要約値と同じ", () => {
    const recorded = readRecordedDigests();
    for (const { id, view } of PICKED_FAKES) {
      const photo = fakePhotoFromSeed(id, view);
      assert.equal(countDifferentPixels(photo, fakePhotoFromSeed(id, view)), 0, id);
      const digests = recorded[id];
      assert.ok(Array.isArray(digests));
      assert.equal(photoDigest(photo), digests[view], `${id} の ${String(view)} 番の要約値`);
    }
  });

  it("種を変えると、光と影が変わって絵が変わる", () => {
    const entry = entryOf("F02");
    const [photo] = photosFromSeed(entry);
    const [other] = photosFromSeed({ ...entry, seed: entry.seed + 1 });
    assert.ok(photo !== undefined && other !== undefined);
    assert.ok(countDifferentPixels(photo, other) > 0);
  });
});
