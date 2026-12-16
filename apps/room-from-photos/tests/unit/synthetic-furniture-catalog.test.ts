// Issue #59 の条件 1: 21 個が種類ごとの数どおりにあり、全部の許諾が CC0。
// 一覧の札だけでなく、種から作った正解の種類と許諾も数え直す。写真の 3 条件の混ざり方と、入れる寸法の誤差も見る。
// 3 条件は札の数だけでなく、影の正解・レンズの長さ・描いた絵の背景の 3 つで、条件どおりに描き分けたかを確かめる。
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { FURNITURE_CATALOG } from "../../src/synthetic/furniture-catalog.ts";
import { buildFurnitureTruth } from "../../src/synthetic/furniture-generator.ts";
import { renderFurnitureView } from "../../src/synthetic/furniture-render.ts";
import type { FurnitureKind, FurnitureTruth, PhotoCondition, SizeTruth } from "../../src/synthetic/furniture-types.ts";

// 仕様書 8 章の内訳。一覧の側の定数を使わず、ここに書き写して突き合わせる
const SPEC_COUNTS: Readonly<Record<FurnitureKind, number>> = {
  desk: 3,
  chair: 3,
  sofa: 3,
  shelf: 3,
  chest: 3,
  bed: 2,
  lamp: 2,
  rug: 2,
};
const SPEC_TOTAL = 21;
const SPEC_LICENSE = "CC0-1.0";
const CONDITIONS: readonly PhotoCondition[] = ["white-background", "drop-shadow", "telephoto"];
const PER_CONDITION = 7;
// 入れる寸法の誤差は 1cm まで。丸めの誤差だけを足して比べる
const LABEL_ERROR_LIMIT_M = 0.01 + 1e-9;
const CM_PER_M = 100;
// 誤差を実際に足したかを見る下限。63 個の値の最大が 0.5cm 未満なら、足していないのと同じと見る
const LABEL_ERROR_FLOOR_M = 0.005;
// 仕様書 8 章のレンズ（35mm 換算）。標準は 50mm、望遠は 150mm。35mm 判の横幅 36mm を画像の幅に合わせる
const STANDARD_LENS_MM = 50;
const TELEPHOTO_LENS_MM = 150;
const FULL_FRAME_WIDTH_MM = 36;
const FOCAL_TOLERANCE_PX = 1e-9;
const WHITE_RGB = [255, 255, 255] as const;
const RGB_CHANNELS = 3;
const BLUE = 2;

const truths: readonly FurnitureTruth[] = FURNITURE_CATALOG.map((entry) => buildFurnitureTruth(entry));
const SIZE_KEYS: readonly (keyof SizeTruth)[] = ["widthM", "depthM", "heightM"];

describe("作り物の家具 21 個の内訳（Issue #59 の条件 1）", () => {
  it("全部で 21 個あり、ID と種が重ならない", () => {
    assert.equal(FURNITURE_CATALOG.length, SPEC_TOTAL);
    assert.equal(new Set(FURNITURE_CATALOG.map((entry) => entry.id)).size, SPEC_TOTAL);
    assert.equal(new Set(FURNITURE_CATALOG.map((entry) => entry.seed)).size, SPEC_TOTAL);
  });

  it("種類ごとの数が、机 3・椅子 3・ソファ 3・棚 3・たんす 3・ベッド 2・照明 2・敷物 2", () => {
    for (const [kind, count] of Object.entries(SPEC_COUNTS)) {
      assert.equal(FURNITURE_CATALOG.filter((entry) => entry.kind === kind).length, count, `一覧の ${kind}`);
      assert.equal(truths.filter((truth) => truth.kind === kind).length, count, `正解の ${kind}`);
    }
  });

  it("同じ種類の中で、形の型が重ならない", () => {
    for (const kind of Object.keys(SPEC_COUNTS)) {
      const variants = FURNITURE_CATALOG.filter((entry) => entry.kind === kind).map((entry) => entry.variant);
      assert.equal(new Set(variants).size, variants.length, kind);
    }
  });

  it("一覧と正解の許諾の欄が、21 個とも CC0 で、出どころが書いてある", () => {
    const licenses = [...FURNITURE_CATALOG.map((entry) => entry.license), ...truths.map((truth) => truth.license)];
    assert.equal(licenses.length, SPEC_TOTAL * 2);
    for (const license of licenses) {
      assert.equal(license.spdx, SPEC_LICENSE);
      assert.ok(license.source.length > 0, "出どころが空");
      const isExternal = license.origin === "external";
      if (isExternal) assert.match(license.source, /^https:\/\//, "外から取った物は、出どころの URL を持つ");
    }
  });
});

describe("写真の 3 条件と、入れる寸法の誤差（Issue #59 の条件 1）", () => {
  it("白い背景・足した影・望遠が 7 個ずつで、3 個ある種類には 3 つとも入り、2 個の種類は 2 つが違う", () => {
    for (const condition of CONDITIONS) {
      assert.equal(truths.filter((truth) => truth.condition === condition).length, PER_CONDITION, condition);
    }
    for (const [kind, count] of Object.entries(SPEC_COUNTS)) {
      const conditions = new Set(truths.filter((truth) => truth.kind === kind).map((truth) => truth.condition));
      assert.equal(conditions.size, count, kind);
    }
  });

  it("入れる寸法は、正解から 1cm 以内にずれていて、ずれが 0 ばかりではない", () => {
    const errors = truths.flatMap((truth) => SIZE_KEYS.map((key) => Math.abs(truth.labelledSize[key] - truth.size[key])));
    assert.equal(errors.length, SPEC_TOTAL * SIZE_KEYS.length);
    const tooLarge = errors.filter((error) => error > LABEL_ERROR_LIMIT_M);
    assert.deepEqual(tooLarge, [], `1cm を超えた誤差 ${tooLarge.map((error) => (error * CM_PER_M).toFixed(2)).join("、")}cm`);
    assert.ok(Math.max(...errors) >= LABEL_ERROR_FLOOR_M, "誤差がほとんど足されていない");
  });
});

// 家具の外（mask が 0）で、白でない画素の数
const countNonWhiteBackground = (rgb: Uint8Array, mask: Uint8Array): number => {
  let count = 0;
  for (let pixel = 0; pixel < mask.length; pixel += 1) {
    if (mask[pixel] === 1) continue;
    const offset = pixel * RGB_CHANNELS;
    const isWhite = rgb[offset] === WHITE_RGB[0] && rgb[offset + 1] === WHITE_RGB[1] && rgb[offset + BLUE] === WHITE_RGB[BLUE];
    if (!isWhite) count += 1;
  }
  return count;
};

describe("写真の 3 条件の描き分け（Issue #59 の条件 1）", () => {
  it("背景は 21 個とも白で、影の正解（backdrop.shadow）を持つのは足した影の 7 個だけ", () => {
    for (const truth of truths) {
      assert.deepEqual(truth.backdrop.rgb, WHITE_RGB, truth.id);
      assert.equal(truth.backdrop.shadow !== null, truth.condition === "drop-shadow", `${truth.id}（${truth.condition}）の影`);
    }
    assert.equal(truths.filter((truth) => truth.backdrop.shadow !== null).length, PER_CONDITION);
  });

  it("レンズは、望遠の 7 個だけが 8 方向とも 150mm で、ほかの 14 個は 50mm。焦点の画素数もレンズと合う", () => {
    for (const truth of truths) {
      const expectedMm = truth.condition === "telephoto" ? TELEPHOTO_LENS_MM : STANDARD_LENS_MM;
      for (const view of truth.views) {
        const { lensMm, focalPx, imageWidthPx } = view.camera;
        assert.equal(lensMm, expectedMm, `${truth.id}（${truth.condition}）の ${String(view.index)} 番`);
        assert.ok(Math.abs(focalPx - (lensMm * imageWidthPx) / FULL_FRAME_WIDTH_MM) < FOCAL_TOLERANCE_PX, `${truth.id} の焦点`);
      }
    }
  });

  it("0 番の向きを描くと、家具の外の白でない画素が、足した影の 7 個では 1 個以上あり、ほかの 14 個では 0 個", () => {
    for (const truth of truths) {
      const { photo, mask } = renderFurnitureView(truth, 0);
      const nonWhite = countNonWhiteBackground(photo.rgb, mask);
      const label = `${truth.id}（${truth.condition}）の背景の白でない画素 ${String(nonWhite)} 個`;
      if (truth.condition === "drop-shadow") assert.ok(nonWhite > 0, label);
      else assert.equal(nonWhite, 0, label);
    }
  });
});
