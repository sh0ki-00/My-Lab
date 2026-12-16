// Issue #59 の条件 3: 物差しの確かめに使う偽物が、その分だけある。
// 単色の偽物は、作り物の家具のうち模様のある物の数だけ。画像を箱に貼っただけの偽物は、椅子 3 とソファ 3 の 6 個。
// 一覧を数え、偽物の 8 方向の絵が、偽物の作り方どおりに描けるかも見る。
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { FURNITURE_CATALOG } from "../../src/synthetic/furniture-catalog.ts";
import { buildFakeFurniture, listFurnitureFakes, renderFakeView } from "../../src/synthetic/furniture-fakes.ts";
import { buildFurnitureTruth } from "../../src/synthetic/furniture-generator.ts";
import { maskFromSilhouette } from "../../src/synthetic/furniture-render.ts";
import type { FurnitureTruth } from "../../src/synthetic/furniture-types.ts";

const RGB_CHANNELS = 3;
const VIEW_COUNT = 8;
// 椅子 3 とソファ 3（仕様書 8 章の物差しの確かめの行）
const BOX_SOURCE_KINDS = new Set(["chair", "sofa"]);
const BOX_FAKE_COUNT = 6;
// 模様のある家具の数。生成器の決め（照明 2 と、塗りの椅子 1 には模様が無い）
const PATTERNED_COUNT = 18;

const truths: readonly FurnitureTruth[] = FURNITURE_CATALOG.map((entry) => buildFurnitureTruth(entry));
const truthById = new Map(truths.map((truth) => [truth.id, truth]));
const fakes = listFurnitureFakes(truths);
// 家具の画素の色の種類の数
const countColors = (mask: Uint8Array, rgb: Uint8Array): number => {
  const colors = new Set<string>();
  for (let pixel = 0; pixel < mask.length; pixel += 1) {
    if (mask[pixel] === 1) colors.add(rgb.subarray(pixel * RGB_CHANNELS, (pixel + 1) * RGB_CHANNELS).join(","));
  }
  return colors.size;
};

const sourceOf = (sourceId: string): FurnitureTruth => {
  const truth = truthById.get(sourceId);
  assert.ok(truth !== undefined, `一覧に無い元の家具 ${sourceId}`);
  return truth;
};

describe("偽物の一覧（Issue #59 の条件 3）", () => {
  it("模様の有無の札は、箱が使う材料に模様があるかと同じ", () => {
    for (const truth of truths) {
      const usedMaterials = new Set(truth.boxes.map((box) => box.material));
      const isPatterned = [...usedMaterials].some((index) => truth.materials[index]?.pattern.kind !== "none");
      assert.equal(truth.hasPattern, isPatterned, truth.id);
    }
    assert.equal(truths.filter((truth) => truth.hasPattern).length, PATTERNED_COUNT);
  });

  it("単色の偽物が、模様のある家具 18 個に 1 個ずつあり、模様の無い家具からは作らない", () => {
    const solid = fakes.filter((fake) => fake.fakeKind === "solid-color");
    const patternedIds = truths.filter((truth) => truth.hasPattern).map((truth) => truth.id);
    assert.equal(solid.length, PATTERNED_COUNT);
    assert.deepEqual(solid.map((fake) => fake.sourceId).sort(), [...patternedIds].sort());
  });

  it("画像を箱に貼っただけの偽物が、椅子 3 とソファ 3 の 6 個", () => {
    const boxes = fakes.filter((fake) => fake.fakeKind === "image-box");
    const expectedIds = truths.filter((truth) => BOX_SOURCE_KINDS.has(truth.kind)).map((truth) => truth.id);
    assert.equal(boxes.length, BOX_FAKE_COUNT);
    assert.deepEqual(boxes.map((fake) => fake.sourceId).sort(), [...expectedIds].sort());
  });

  it("偽物の ID が重ならず、本物の ID とも重ならない", () => {
    const ids = [...fakes.map((fake) => fake.id), ...truths.map((truth) => truth.id)];
    assert.equal(new Set(ids).size, ids.length);
  });
});

describe("偽物の 8 方向の絵（Issue #59 の条件 3）", () => {
  it("単色の偽物は、元の家具と同じ輪郭で、正解の色の絵が 1 色", () => {
    for (const entry of fakes.filter((fake) => fake.fakeKind === "solid-color")) {
      const source = sourceOf(entry.sourceId);
      const fake = buildFakeFurniture(entry, source);
      for (const view of source.views) {
        const { mask, maps } = renderFakeView(fake, view.index, { withMaps: true });
        assert.ok(maps !== null);
        assert.deepEqual(mask, maskFromSilhouette(view.silhouette, view.camera.imageWidthPx, view.camera.imageHeightPx), entry.id);
        assert.equal(countColors(mask, maps.albedo), 1, `${entry.id} の ${String(view.index)} 番`);
      }
    }
  });

  it("箱の偽物は、元の家具の外形の箱 1 つで、元の家具の輪郭を全部覆い、元の家具の絵を貼っている", () => {
    for (const entry of fakes.filter((fake) => fake.fakeKind === "image-box")) {
      const source = sourceOf(entry.sourceId);
      const fake = buildFakeFurniture(entry, source);
      assert.equal(fake.scene.boxes.length, 1, entry.id);
      assert.equal(fake.scene.views.length, VIEW_COUNT);
      for (const view of source.views) {
        const { mask, photo } = renderFakeView(fake, view.index);
        const sourceMask = maskFromSilhouette(view.silhouette, view.camera.imageWidthPx, view.camera.imageHeightPx);
        const uncovered = sourceMask.reduce((count, value, pixel) => count + (value === 1 && mask[pixel] !== 1 ? 1 : 0), 0);
        assert.equal(uncovered, 0, `${entry.id} の ${String(view.index)} 番`);
        // 貼った絵は元の家具の写真なので、1 色にはならない
        assert.ok(countColors(mask, photo.rgb) > 1, `${entry.id} の ${String(view.index)} 番`);
      }
    }
  });
});
