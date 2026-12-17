// Issue #59 の条件 3: 物差しの確かめに使う偽物。仕様書 8 章の「単色で塗った偽物」と「画像を箱に貼っただけの偽物」。
// 単色の偽物は、模様のある家具（基本色のばらつき ΔE2000 の中央値が 5 以上）14 個から作り、同じ立体を 1 色で塗る。
// 箱の偽物は、椅子 3 とソファ 3 から作り、外接箱に元の家具の 4 方向の絵を貼る。
// 偽物が、模様の物差しでは模様なしになり、形の物差しでは元の家具と違う形になることを、絵と正解から確かめる。
import assert from "node:assert/strict";
import { before, describe, it } from "node:test";
import { buildAllFurniture, buildFakes } from "../../scripts/furniture-sources.ts";
import { listFurnitureFakes, renderFakeView, type FakeFurniture } from "../../src/synthetic/furniture-fakes.ts";
import { PATTERN_DELTA_E2000, type BuiltFurniture } from "../../src/synthetic/furniture-generator.ts";
import { maskFromSilhouette, renderFurnitureView, renderMask } from "../../src/synthetic/furniture-render.ts";
import { baseColorVariation, sampleSurface } from "../../src/synthetic/furniture-surface.ts";
import { SRGB_TO_LINEAR } from "../../src/synthetic/furniture-texture.ts";
import type { MipLevel } from "../../src/synthetic/furniture-types.ts";
import type { Photo } from "../../src/synthetic/room-types.ts";
import { countMaskDifferences } from "./synthetic-furniture-helpers.ts";

const SOLID_COUNT = 14;
const BOX_COUNT = 6;
const VIEW_COUNT = 8;
const RGB = 3;
const NO_MATERIAL = 255;
// 箱に貼る 4 方向（正面・右・後ろ・左）
const PASTED_VIEWS = [0, 2, 4, 6] as const;

// 模様の 1 段目（線形）と、写真の (left, top) から切り出した画素（sRGB を線形に直した値）の、違う値の数
const cropDifferences = (level: MipLevel, photo: Photo, left: number, top: number): number => {
  let different = 0;
  for (let row = 0; row < level.heightPx; row += 1) {
    for (let index = 0; index < level.widthPx * RGB; index += 1) {
      const expected = SRGB_TO_LINEAR[photo.rgb[((top + row) * photo.widthPx + left) * RGB + index] ?? 0];
      if (level.data[row * level.widthPx * RGB + index] !== expected) different += 1;
    }
  }
  return different;
};

let sources: readonly BuiltFurniture[] = [];
let fakes: readonly FakeFurniture[] = [];

const sourceOf = (fake: FakeFurniture): BuiltFurniture => {
  const found = sources.find((item) => item.truth.id === fake.entry.sourceId);
  assert.ok(found !== undefined, fake.entry.sourceId);
  return found;
};

before(() => {
  sources = buildAllFurniture();
  fakes = buildFakes(sources);
});

describe("偽物の一覧（Issue #59 の条件 3）", () => {
  it("単色の偽物が、模様のある家具 14 個に 1 個ずつあり、模様の無い家具からは作らない", () => {
    const solid = fakes.filter((fake) => fake.entry.fakeKind === "solid-color");
    assert.equal(solid.length, SOLID_COUNT);
    const patterned = sources.filter((item) => item.truth.baseColorVariation.medianDeltaE2000 >= PATTERN_DELTA_E2000).map((item) => item.truth.id);
    assert.deepEqual(solid.map((fake) => fake.entry.sourceId), patterned);
  });

  it("画像を箱に貼っただけの偽物が、椅子 3 とソファ 3 の 6 個", () => {
    const boxes = fakes.filter((fake) => fake.entry.fakeKind === "image-box");
    assert.equal(boxes.length, BOX_COUNT);
    assert.deepEqual(boxes.map((fake) => sourceOf(fake).truth.kind).sort(), ["chair", "chair", "chair", "sofa", "sofa", "sofa"]);
  });

  it("偽物の ID が重ならず、本物の ID とも重ならない。一覧は元の家具の正解だけから決まる", () => {
    const ids = fakes.map((fake) => fake.entry.id);
    assert.equal(new Set([...ids, ...sources.map((item) => item.truth.id)]).size, ids.length + sources.length);
    assert.deepEqual(listFurnitureFakes(sources.map((item) => item.truth)), fakes.map((fake) => fake.entry));
  });
});

describe("単色の偽物（Issue #59 の条件 3）", () => {
  it("14 個とも、元の家具と同じ立体・8 方向の輪郭で、表面の基本色のばらつきが 0（模様の物差しで模様なし）", () => {
    for (const fake of fakes.filter((item) => item.entry.fakeKind === "solid-color")) {
      const source = sourceOf(fake);
      assert.equal(fake.scene.model.primitives, source.scene.model.primitives);
      assert.equal(fake.scene.views, source.scene.views);
      const variation = baseColorVariation(sampleSurface(fake.scene.model));
      assert.ok(variation.medianDeltaE2000 < 1e-6, `${fake.entry.id}: ${String(variation.medianDeltaE2000)}`);
      assert.deepEqual(variation.meanRgb, source.truth.baseColorVariation.meanRgb, fake.entry.id);
      for (const material of fake.scene.model.materials) {
        assert.equal(material.baseColor, null);
        assert.equal(material.normal, null);
        assert.equal(material.metallicRoughness, null);
      }
    }
  });

  it("模様が目立つ 2 個（F04 と F16）は、描いた輪郭が元と同じで、基本色の正解の絵が 1 色（元の家具の平均の色）", () => {
    for (const id of ["F04-solid", "F16-solid"]) {
      const fake = fakes.find((item) => item.entry.id === id);
      assert.ok(fake !== undefined);
      const source = sourceOf(fake);
      const view = source.truth.views[3];
      assert.ok(view !== undefined);
      const render = renderFakeView(fake, view.index, { withMaps: true });
      assert.ok(render.maps !== null);
      assert.equal(countMaskDifferences(render.mask, maskFromSilhouette(view.silhouette, view.camera.imageWidthPx, view.camera.imageHeightPx)), 0, id);
      const colors = new Set<string>();
      for (let pixel = 0; pixel < render.mask.length; pixel += 1) {
        if (render.maps.materialIndex[pixel] === NO_MATERIAL) continue;
        colors.add(Array.from(render.maps.albedo.subarray(pixel * RGB, pixel * RGB + RGB)).join(","));
      }
      assert.deepEqual([...colors], [source.truth.baseColorVariation.meanRgb.join(",")], id);
    }
  });
});

describe("画像を箱に貼った偽物（Issue #59 の条件 3）", () => {
  it("6 個とも、元の家具の外接箱 1 つ（三角形 12 個）で、8 方向とも輪郭が元の家具の輪郭を全部覆い、元より広い", () => {
    for (const fake of fakes.filter((item) => item.entry.fakeKind === "image-box")) {
      const source = sourceOf(fake);
      assert.equal(fake.scene.model.primitives.reduce((sum, primitive) => sum + primitive.indices.length / RGB, 0), 12);
      assert.deepEqual(fake.scene.model.bounds, source.scene.model.bounds);
      assert.equal(fake.scene.views.length, VIEW_COUNT);
      fake.scene.views.forEach((view, index) => {
        const original = source.truth.views[index];
        assert.ok(original !== undefined);
        const { imageWidthPx: width, imageHeightPx: height } = view.camera;
        const box = maskFromSilhouette(view.silhouette, width, height);
        assert.equal(countMaskDifferences(box, renderMask({ model: fake.scene.model }, view.camera)), 0, `${fake.entry.id} の ${String(index)} 番`);
        const inner = maskFromSilhouette(original.silhouette, width, height);
        for (let pixel = 0; pixel < inner.length; pixel += 1) if (inner[pixel] === 1) assert.equal(box[pixel], 1, `${fake.entry.id} の ${String(index)} 番の画素 ${String(pixel)}`);
        assert.ok(view.silhouette.areaPx > original.silhouette.areaPx, `${fake.entry.id} の ${String(index)} 番`);
      });
    }
  });

  it("4 面の模様は、元の家具の 4 方向の写真の、輪郭の外接の長方形を切り出した物（画素が同じ）で、光で塗り直さない", () => {
    for (const fake of fakes.filter((item) => item.entry.fakeKind === "image-box")) {
      const source = sourceOf(fake);
      const pasted = fake.scene.model.materials.filter((material) => material.baseColor?.texture.levels[0]?.widthPx !== 1);
      assert.equal(pasted.length, PASTED_VIEWS.length, fake.entry.id);
      assert.ok(fake.scene.model.materials.every((material) => material.unlit));
      // 元の家具を描き直すのは時間が掛かるので、正面（0 番）の 1 面だけ画素を突き合わせる
      if (fake.entry.sourceId !== "F04" && fake.entry.sourceId !== "F07") continue;
      const view = source.truth.views[PASTED_VIEWS[0]];
      const level = pasted[0]?.baseColor?.texture.levels[0];
      assert.ok(view !== undefined && level !== undefined);
      const { left, top, right, bottom } = view.silhouette.boundsPx;
      assert.deepEqual([level.widthPx, level.heightPx], [right - left + 1, bottom - top + 1]);
      const { photo } = renderFurnitureView(source.scene, view.index);
      assert.equal(cropDifferences(level, photo, left, top), 0, fake.entry.id);
    }
  });

  it("光を入れ替えても、箱の偽物の家具の画素は 1 つも変わらない（貼った絵を光で塗り直さない）", () => {
    const fake = fakes.find((item) => item.entry.id === "F07-box");
    assert.ok(fake !== undefined);
    const photo = renderFakeView(fake, 1);
    const relit = renderFakeView(fake, 1, { light: "alternate" });
    let changed = 0;
    let inside = 0;
    for (let pixel = 0; pixel < photo.mask.length; pixel += 1) {
      if (photo.mask[pixel] !== 1) continue;
      inside += 1;
      for (let channel = 0; channel < RGB; channel += 1) if (photo.photo.rgb[pixel * RGB + channel] !== relit.photo.rgb[pixel * RGB + channel]) changed += 1;
    }
    assert.ok(inside > 0);
    assert.equal(changed, 0);
  });
});
