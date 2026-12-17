// Issue #59 の条件 2: 1 個ごとに 8 方向の絵と、正解の寸法・輪郭・凹凸（面の向き）・光沢がある。
// 置き場（.cache/cc0-furniture）の本物の CC0 の立体から 21 個を作り、正解を JSON にして読み直して欠けを数える。
// 寸法は頂点の外接箱を試験の中で測り直し、部品は断面の絵で確かめて記録した値と比べる。輪郭は頂点を写した範囲と突き合わせ、
// 0 番の向き（正面）を 21 個とも描いて、写った画素・正解の絵（基本色・面の向き・粗さ・材質）・背景を見る。
// 置き場が無いときは skip にせず、npm run fetch:furniture を先に回すよう書いた誤りで落ちる。
import assert from "node:assert/strict";
import { before, describe, it } from "node:test";
import { buildAllFurniture, readReadyManifest } from "../../scripts/furniture-sources.ts";
import { cameraBasis, projectToPixel } from "../../src/synthetic/furniture-camera.ts";
import { FURNITURE_CATALOG } from "../../src/synthetic/furniture-catalog.ts";
import { PATTERN_DELTA_E2000, type BuiltFurniture } from "../../src/synthetic/furniture-generator.ts";
import { maskFromSilhouette, renderFurnitureView } from "../../src/synthetic/furniture-render.ts";
import { groundShadowFor, visibleGroundShadowBounds } from "../../src/synthetic/furniture-shadow.ts";
import { highlightHalfAngleDeg } from "../../src/synthetic/furniture-surface.ts";
import { REQUIRED_PARTS_BY_KIND, listMissingFurnitureFields } from "../../src/synthetic/furniture-truth-check.ts";
import type { FurnitureCamera, FurnitureRender, PartKey, SizeTruth } from "../../src/synthetic/furniture-types.ts";
import type { Cc0Asset, Cc0Manifest, Cc0PartCut } from "../../src/synthetic/cc0/manifest.ts";
import { isFields } from "../../src/shared/narrow.ts";
import { countDifferentPixels, countMaskDifferences } from "./synthetic-furniture-helpers.ts";

const SPEC_TOTAL = 21;
const VIEW_COUNT = 8;
const YAW_STEP_DEG = 45;
// 仕様書 8 章: 輪郭は画像の幅 1,000px で測る
const IMAGE_WIDTH_PX = 1000;
const NO_MATERIAL = 255;
const RGB = 3;
const MM_PER_M = 1000;
// 入れる寸法の誤差は、1mm に丸めた後も 1cm まで（仕様書 8 章）。浮動小数の分だけ足して比べる
const LABEL_ERROR_LIMIT_M = 0.01 + 1e-9;
// 誤差を実際に足したかを見る下限。幅・奥行き・高さのそれぞれで、21 個の誤差の最大が 0.5cm 未満なら、足していないのと同じと見る
const LABEL_ERROR_FLOOR_M = 0.005;
// 仕様書 8 章のレンズ（35mm 換算）。標準は 50mm、望遠は 150mm。35mm 判の横幅 36mm を画像の幅に合わせる
const STANDARD_LENS_MM = 50;
const TELEPHOTO_LENS_MM = 150;
const FULL_FRAME_WIDTH_MM = 36;
// 画素は、中心（左上の角から 0.5 画素）が三角形の内にあるときに塗る。頂点の位置は 1/256 画素に丸める
const PIXEL_CENTER = 0.5;
const SUBPIXEL_PX = 1 / 256;
// 輪郭の外接の長方形と、頂点を写した範囲の差の上限。中心が掛からない端の 1 画素と、細い面の分（測った最大は 1.254px）
const SILHOUETTE_GAP_PX = 1.5;
// 部品の正解の、記録した値（mm）。tmp/flow/room-impl/59/self-check.md の断面の絵（scripts/furniture-part-sections.ts）で、
// 切り方がねらった部品に当たっていることを見て記録した。Float32 の座標の丸めの分だけ許す
const RECORDED_PARTS_MM: Readonly<Record<string, Partial<Record<PartKey, number>>>> = {
  F01: { topThicknessM: 20.144, legThicknessM: 27.642 },
  F02: { topThicknessM: 34.219, legThicknessM: 41.514 },
  F03: { topThicknessM: 44.752, legThicknessM: 166.6 },
  F04: { seatHeightM: 502.917, legThicknessM: 33.774 },
  F05: { seatHeightM: 448.339, legThicknessM: 61.226 },
  F06: { seatHeightM: 463.051, legThicknessM: 31.074 },
  F07: { seatHeightM: 380.617, legThicknessM: 42.379 },
  F08: { seatHeightM: 404.065, legThicknessM: 34.699 },
  F09: { seatHeightM: 564.22, legThicknessM: 110.874 },
  F10: { topThicknessM: 20.866 },
  F11: { topThicknessM: 43.997 },
  F12: { topThicknessM: 34.28 },
  F13: { topThicknessM: 45.259, legThicknessM: 66.782 },
  F14: { topThicknessM: 24.152, legThicknessM: 34.991 },
  F15: { topThicknessM: 90.956, legThicknessM: 84.374 },
  F16: { seatHeightM: 437.939, legThicknessM: 40.571 },
  F17: { seatHeightM: 506.512, legThicknessM: 28.851 },
  F18: { legThicknessM: 5.178 },
  F19: { legThicknessM: 25.999 },
  F20: { topThicknessM: 10 },
  F21: { topThicknessM: 8 },
};
const PART_TOLERANCE_MM = 0.001;
// 光線の数（5×5）と断面の数（5）。F05 の座面だけ、座面の隙間（すのこ状の穴）を光線が抜けて 15 本
const RAY_SAMPLES = 25;
const SECTION_SAMPLES = 5;
const SAMPLE_EXCEPTIONS: Readonly<Record<string, number>> = { "F05:seatHeightM": 15 };
// 模様のある家具の数。基本色の平均の色からの ΔE2000 の中央値が 5 以上の物（測った値は self-check.md）
const PATTERNED_COUNT = 14;
// 面の向きの正解の長さの許す差（Float32）
const UNIT_TOLERANCE = 1e-4;
// 法線の模様を外したときの、面の向きの正解の差の中央値の下限（度）
const MIN_BUMP_MEDIAN_DEG = 0.1;
// 光を入れ替えると変わる画素の下限（家具の画素の 1 割）
const RELIGHT_MIN_RATIO = 0.1;
// 材質ごとの粗さの平均の、記録した値（材質の並びの順）。照り返しの広さ（半分の角）の正解の元になる値で、
// tmp/flow/room-impl/59/self-check.md に半分の角とともに書いた。表面の点の引き方か粗さの模様の読み方が変わると、ここで落ちる
const RECORDED_ROUGHNESS: Readonly<Record<string, readonly number[]>> = {
  F01: [0.3369],
  F02: [0.264],
  F03: [0.2996],
  F04: [0.289],
  F05: [0.5006],
  F06: [0.601],
  F07: [0.7975],
  F08: [0.5566],
  F09: [0.4428, 0.7507],
  F10: [0.5637],
  F11: [0.7301],
  F12: [0.6992],
  F13: [0.3784],
  F14: [0.4512],
  F15: [0.6098],
  F16: [0.5335],
  F17: [0.6816],
  F18: [0.2591, 0.4012, 0.094],
  F19: [0.3768, 0.1192],
  F20: [0.8126],
  F21: [0.7163],
};
// 記録した粗さは小数 4 桁に丸めてあるので、その分だけ許す
const ROUGHNESS_TOLERANCE = 0.00005;
// 0 番でない向きで、描いた画素と輪郭の正解を突き合わせる 3 個。足した影（F04）・白い背景（F18）・望遠（F19）から 1 個ずつで、
// F18 と F19 は半透明（BLEND）のガラスを持つ。F04 は 3 番の向き、ほかは 5 番の向き
const SILHOUETTE_CHECKS = [
  { id: "F04", view: 3 },
  { id: "F18", view: 5 },
  { id: "F19", view: 5 },
] as const;
// 真っ黒に近い画素（RGB の最大が 20 未満）の、家具の画素に対する割合の上限。F18 の吊る照明で、遮蔽の模様を誤って結んだときに
// 光の当たらない側が真っ黒になったこと（5 番の向きで 34%）を捕まえる。直した後の値は 8 方向で 0.2〜0.7%（コードの黒い所）
const NEAR_BLACK_MAX = 20;
const NEAR_BLACK_RATIO_LIMIT = 0.02;
// 枠の 1 画素の周で、白い背景より暗いと見なす値（0〜255 の RGB の最小）
const BORDER_DARK_BELOW = 250;
const BORDER_FILL_LIMIT = 1;
// 描いた絵（写真の光）
const views = new Map<string, FurnitureRender>();
const viewOf = (id: string, index: number): FurnitureRender => {
  const key = `${id}-${String(index)}`;
  const found = views.get(key);
  if (found !== undefined) return found;
  const made = renderFurnitureView(builtOf(id).scene, index);
  views.set(key, made);
  return made;
};

let built: readonly BuiltFurniture[] = [];
let manifest: Cc0Manifest | null = null;
// 0 番の向きの絵（写真の光、正解の絵つき）
const fronts = new Map<string, FurnitureRender>();

const manifestOf = (): Cc0Manifest => {
  assert.ok(manifest !== null, "目録を読んでいない");
  return manifest;
};

const builtOf = (id: string): BuiltFurniture => {
  const found = built.find((item) => item.truth.id === id);
  assert.ok(found !== undefined, `${id} を作っていない`);
  return found;
};

const withoutPath = (value: unknown, path: readonly (string | number)[]): unknown => {
  const copy: unknown = structuredClone(value);
  let cursor: unknown = copy;
  for (const key of path.slice(0, -1)) {
    assert.ok(isFields(cursor) || Array.isArray(cursor));
    // 直前の assert で、オブジェクトか配列だと確かめてある
    cursor = (cursor as Record<string | number, unknown>)[key];
  }
  const last = path.at(-1);
  assert.ok(last !== undefined && (isFields(cursor) || Array.isArray(cursor)));
  if (Array.isArray(cursor) && typeof last === "number") cursor.splice(last, 1);
  else Reflect.deleteProperty(cursor, last);
  return copy;
};

const vertexBounds = (item: BuiltFurniture): SizeTruth => {
  const min = [Infinity, Infinity, Infinity];
  const max = [-Infinity, -Infinity, -Infinity];
  for (const { positions } of item.scene.model.primitives) {
    for (let at = 0; at < positions.length; at += RGB) {
      for (let axis = 0; axis < RGB; axis += 1) {
        const value = positions[at + axis] ?? 0;
        min[axis] = Math.min(min[axis] ?? 0, value);
        max[axis] = Math.max(max[axis] ?? 0, value);
      }
    }
  }
  return { widthM: (max[0] ?? 0) - (min[0] ?? 0), depthM: (max[2] ?? 0) - (min[2] ?? 0), heightM: (max[1] ?? 0) - (min[1] ?? 0) };
};

const triangleArea = (positions: Float32Array, a: number, b: number, c: number): number => {
  const e1 = [0, 1, 2].map((k) => (positions[b * RGB + k] ?? 0) - (positions[a * RGB + k] ?? 0));
  const e2 = [0, 1, 2].map((k) => (positions[c * RGB + k] ?? 0) - (positions[a * RGB + k] ?? 0));
  const [x1 = 0, y1 = 0, z1 = 0] = e1;
  const [x2 = 0, y2 = 0, z2 = 0] = e2;
  return Math.hypot(y1 * z2 - z1 * y2, z1 * x2 - x1 * z2, x1 * y2 - y1 * x2) / 2;
};

// 頂点を全部カメラで写した範囲（画素の座標、左上の角が 0）
const projectedBounds = (item: BuiltFurniture, camera: FurnitureCamera): { minX: number; maxX: number; minY: number; maxY: number } => {
  const basis = cameraBasis(camera);
  const bounds = { minX: Infinity, maxX: -Infinity, minY: Infinity, maxY: -Infinity };
  for (const { positions } of item.scene.model.primitives) {
    for (let at = 0; at < positions.length; at += RGB) {
      const point = projectToPixel(camera, basis, { x: positions[at] ?? 0, y: positions[at + 1] ?? 0, z: positions[at + 2] ?? 0 });
      bounds.minX = Math.min(bounds.minX, point.xPx);
      bounds.maxX = Math.max(bounds.maxX, point.xPx);
      bounds.minY = Math.min(bounds.minY, point.yPx);
      bounds.maxY = Math.max(bounds.maxY, point.yPx);
    }
  }
  return bounds;
};

before(() => {
  manifest = readReadyManifest();
  built = buildAllFurniture();
  for (const item of built) fronts.set(item.truth.id, renderFurnitureView(item.scene, 0, { withMaps: true }));
});

describe("一覧と目録から作った正解（Issue #59 の条件 1・2）", () => {
  it("21 個とも、ID・種・種類・立体・写真の条件が一覧と同じ", () => {
    assert.equal(built.length, SPEC_TOTAL);
    FURNITURE_CATALOG.forEach((entry, index) => {
      const { truth } = built[index] ?? assert.fail(entry.id);
      assert.deepEqual([truth.id, truth.seed, truth.kind, truth.assetId, truth.condition], [entry.id, entry.seed, entry.kind, entry.assetId, entry.condition]);
    });
  });

  it("許諾は 21 個とも CC0-1.0 で、出どころと作者が目録と同じ。形が自作の板なのは敷物の 2 個だけ", () => {
    for (const { truth } of built) {
      const asset: Cc0Asset | undefined = manifestOf().assets.find((candidate) => candidate.id === truth.assetId);
      assert.ok(asset !== undefined);
      assert.equal(truth.license.spdx, "CC0-1.0");
      assert.equal(truth.license.source, asset.page);
      assert.deepEqual(truth.license.authors, asset.authors.map((author) => author.name));
      assert.equal(truth.license.origin, truth.kind === "rug" ? "self-made-shape-external-texture" : "external", truth.id);
    }
  });
});

describe("正解の欠け（Issue #59 の条件 2）", () => {
  it("21 個とも 8 方向で、向きは 45 度おき、画像の幅は 1,000px", () => {
    for (const { truth } of built) {
      assert.equal(truth.views.length, VIEW_COUNT, truth.id);
      truth.views.forEach((view, index) => {
        assert.equal(view.index, index);
        assert.equal(view.camera.yawDeg, index * YAW_STEP_DEG);
        assert.equal(view.camera.imageWidthPx, IMAGE_WIDTH_PX);
      });
    }
  });

  it("21 個とも、正解を JSON から読み直すと、欠けた項目が 0 件", () => {
    for (const { truth } of built) assert.deepEqual(listMissingFurnitureFields(JSON.parse(JSON.stringify(truth))), [], truth.id);
  });

  it("正解から項目を消すと、欠けとして見つかる", () => {
    const desk: unknown = JSON.parse(JSON.stringify(builtOf("F01").truth));
    const cases: readonly (readonly (string | number)[])[] = [
      ["size", "widthM"],
      ["labelledSize"],
      ["views", 3, "silhouette"],
      ["views", 0, "camera", "focalPx"],
      ["materials", 0, "highlightHalfAngleDeg"],
      ["materials", 0, "hasNormalMap"],
      ["lights", "alternate"],
      ["baseColorVariation", "medianDeltaE2000"],
      ["partMeasurements", 0, "valueM"],
      ["license", "source"],
    ];
    for (const path of cases) assert.ok(listMissingFurnitureFields(withoutPath(desk, path)).length > 0, path.join("."));
    assert.ok(listMissingFurnitureFields(withoutPath(desk, ["views", 7])).some((line) => line.includes("8 方向でない")));
    // desk は F01 の正解を JSON に戻した物なので、parts を持つ形が決まっている
    const nulled = structuredClone(desk) as { parts: Record<string, unknown> };
    nulled.parts.legThicknessM = null;
    assert.ok(listMissingFurnitureFields(nulled).some((line) => line.includes("parts.legThicknessM")));
    assert.ok(listMissingFurnitureFields(withoutPath(desk, ["partMeasurements", 1])).some((line) => line.includes("partMeasurements の legThicknessM")));
  });
});

describe("寸法と部品の正解（Issue #59 の条件 2・仕様書 8 章の家具の寸法）", () => {
  it("寸法の正解は、試験の中で頂点から測り直した外接箱と同じで、床に置いてある（下の端が 0）", () => {
    for (const item of built) {
      assert.deepEqual(item.truth.size, vertexBounds(item), item.truth.id);
      assert.ok(Math.abs(item.truth.model.boundsMin.y) < 1e-6, item.truth.id);
    }
  });

  it("入れる寸法は、1mm に丸めた後も正解から 1cm 以内にずれ、幅・奥行き・高さのどれでも、ずれが 0 ばかりではない", () => {
    const largest = { widthM: 0, depthM: 0, heightM: 0 };
    for (const { truth } of built) {
      for (const key of ["widthM", "depthM", "heightM"] as const) {
        const error = truth.labelledSize[key] - truth.size[key];
        assert.ok(Math.abs(error) <= LABEL_ERROR_LIMIT_M, `${truth.id} の ${key}: ${String(error)}`);
        assert.ok(Math.abs(truth.labelledSize[key] * MM_PER_M - Math.round(truth.labelledSize[key] * MM_PER_M)) < 1e-6);
        assert.ok(truth.labelledSize[key] > 0);
        largest[key] = Math.max(largest[key], Math.abs(error));
      }
    }
    for (const [key, value] of Object.entries(largest)) assert.ok(value >= LABEL_ERROR_FLOOR_M, `${key} の誤差の最大 ${String(value)}`);
  });

  it("部品の正解は、目録の切り方で測った値で、断面で確かめて記録した値と 0.001mm 以内で合い、数えた光線と断面の数がそろう", () => {
    for (const { truth } of built) {
      const asset: Cc0Asset | undefined = manifestOf().assets.find((candidate) => candidate.id === truth.assetId);
      assert.ok(asset !== undefined);
      const recorded = RECORDED_PARTS_MM[truth.id] ?? {};
      assert.deepEqual(Object.keys(recorded).sort(), [...REQUIRED_PARTS_BY_KIND[truth.kind]].sort(), truth.id);
      for (const part of ["topThicknessM", "legThicknessM", "seatHeightM"] as const) {
        const expected = recorded[part];
        const value = truth.parts[part];
        if (expected === undefined) {
          assert.equal(value, null, `${truth.id} の ${part}`);
          continue;
        }
        assert.ok(value !== null && Math.abs(value * MM_PER_M - expected) < PART_TOLERANCE_MM, `${truth.id} の ${part}: ${String(value)}`);
        const measurement = truth.partMeasurements.find((item) => item.part === part);
        const cut: Cc0PartCut | undefined = asset.partCuts.find((item) => item.part === part);
        assert.ok(measurement !== undefined && cut !== undefined);
        assert.deepEqual([measurement.heightMm, measurement.xMm, measurement.zMm], [cut.heightMm, cut.xMm, cut.zMm]);
        assert.equal(measurement.valueM, value);
        const samples = SAMPLE_EXCEPTIONS[`${truth.id}:${part}`] ?? (part === "legThicknessM" ? SECTION_SAMPLES : RAY_SAMPLES);
        assert.equal(measurement.samples, samples, `${truth.id} の ${part}`);
        assert.ok(measurement.minM <= value && value <= measurement.maxM);
      }
    }
  });
});

describe("輪郭の正解（Issue #59 の条件 2）", () => {
  it("168 枚とも、輪郭が枠に収まり、外接の長方形が頂点を写した範囲の内にあって、差が 1.5px 以内", () => {
    let views = 0;
    for (const item of built) {
      for (const view of item.truth.views) {
        const { left, top, right, bottom } = view.silhouette.boundsPx;
        const where = `${item.truth.id} の ${String(view.index)} 番`;
        assert.ok(view.silhouette.areaPx > 0 && left > 0 && top > 0 && right < view.camera.imageWidthPx - 1 && bottom < view.camera.imageHeightPx - 1, where);
        const { minX, maxX, minY, maxY } = projectedBounds(item, view.camera);
        const edges = [left + PIXEL_CENTER - minX, maxX - (right + PIXEL_CENTER), top + PIXEL_CENTER - minY, maxY - (bottom + PIXEL_CENTER)];
        for (const gap of edges) assert.ok(gap >= -SUBPIXEL_PX && gap <= SILHOUETTE_GAP_PX, `${where}: ${edges.map((value) => value.toFixed(3)).join(", ")}`);
        views += 1;
      }
    }
    assert.equal(views, SPEC_TOTAL * VIEW_COUNT);
  });

  it("0 番でない向き（3 条件から 1 個ずつ）を描いても、写った画素が輪郭の正解と 1 画素も違わない", () => {
    for (const { id, view: index } of SILHOUETTE_CHECKS) {
      const view = builtOf(id).truth.views[index];
      assert.ok(view !== undefined);
      const expected = maskFromSilhouette(view.silhouette, view.camera.imageWidthPx, view.camera.imageHeightPx);
      assert.equal(countMaskDifferences(viewOf(id, index).mask, expected), 0, `${id} の ${String(index)} 番`);
    }
  });

  it("0 番の向きを描くと、写った画素が輪郭の正解と 1 画素も違わず、正解の絵（基本色・面の向き・粗さ・材質）に欠けが 0 画素", () => {
    for (const item of built) {
      const render = fronts.get(item.truth.id);
      const view = item.truth.views[0];
      assert.ok(render !== undefined && render.maps !== null && view !== undefined);
      assert.equal(countMaskDifferences(render.mask, maskFromSilhouette(view.silhouette, view.camera.imageWidthPx, view.camera.imageHeightPx)), 0, item.truth.id);
      const { materialIndex, normals, roughness } = render.maps;
      for (let pixel = 0; pixel < render.mask.length; pixel += 1) {
        const isInside: boolean = render.mask[pixel] === 1;
        assert.equal(materialIndex[pixel] !== NO_MATERIAL, isInside, `${item.truth.id} の画素 ${String(pixel)}`);
        if (!isInside) continue;
        const length = Math.hypot(normals[pixel * RGB] ?? 0, normals[pixel * RGB + 1] ?? 0, normals[pixel * RGB + 2] ?? 0);
        assert.ok(Math.abs(length - 1) < UNIT_TOLERANCE, `${item.truth.id} の画素 ${String(pixel)} の面の向きの長さ ${String(length)}`);
        const value = roughness[pixel] ?? -1;
        assert.ok(value >= 0 && value <= 1);
      }
    }
  });
});

describe("写真の 3 条件の描き分け（Issue #59 の条件 1）", () => {
  it("背景は 21 個とも白で、影の正解（backdrop.shadow）を持つのは足した影の 7 個だけ", () => {
    for (const { truth } of built) {
      assert.deepEqual(truth.backdrop.rgb, [255, 255, 255]);
      assert.equal(truth.backdrop.shadow !== null, truth.condition === "drop-shadow", truth.id);
    }
  });

  it("レンズは、望遠の 7 個だけが 8 方向とも 150mm で、ほかの 14 個は 50mm。焦点の画素数もレンズと合う", () => {
    for (const { truth } of built) {
      const lens = truth.condition === "telephoto" ? TELEPHOTO_LENS_MM : STANDARD_LENS_MM;
      for (const view of truth.views) {
        assert.equal(view.camera.lensMm, lens, truth.id);
        assert.ok(Math.abs(view.camera.focalPx - (lens / FULL_FRAME_WIDTH_MM) * IMAGE_WIDTH_PX) < 1e-9);
      }
    }
  });

  it("0 番の向きで、家具の外の白でない画素が、足した影の 7 個では 1 個以上あり、ほかの 14 個では 0 個", () => {
    for (const { truth } of built) {
      const render = fronts.get(truth.id);
      assert.ok(render !== undefined);
      let shaded = 0;
      for (let pixel = 0; pixel < render.mask.length; pixel += 1) {
        if (render.mask[pixel] === 1) continue;
        const offset = pixel * RGB;
        if (render.photo.rgb[offset] !== 255 || render.photo.rgb[offset + 1] !== 255 || render.photo.rgb[offset + 2] !== 255) shaded += 1;
      }
      assert.equal(shaded > 0, truth.condition === "drop-shadow", `${truth.id}: ${String(shaded)} 画素`);
    }
  });
});

describe("足した影と枠（Issue #59 の写真の 3 条件）", () => {
  it("足した影の 7 個は、8 方向とも、写真の光の影が見える範囲の 4 隅が画像の内に写る", () => {
    let checked = 0;
    for (const { truth, scene } of built) {
      const { shadow } = truth.backdrop;
      if (shadow === null) continue;
      const visible = visibleGroundShadowBounds(groundShadowFor(scene.model, truth.lights.photo.key, shadow), shadow.strength, 1 / 255);
      assert.ok(visible !== null, truth.id);
      const corners = [visible.min.x, visible.max.x].flatMap((x) => [visible.min.z, visible.max.z].map((z) => ({ x, y: 0, z })));
      for (const view of truth.views) {
        const basis = cameraBasis(view.camera);
        for (const corner of corners) {
          const { xPx, yPx } = projectToPixel(view.camera, basis, corner);
          assert.ok(xPx > 0 && xPx < view.camera.imageWidthPx && yPx > 0 && yPx < view.camera.imageHeightPx, `${truth.id} の ${String(view.index)} 番: (${xPx.toFixed(1)}, ${yPx.toFixed(1)})`);
        }
        checked += 1;
      }
    }
    assert.equal(checked, 7 * VIEW_COUNT);
  });

  it("前に影が枠で切れていた F04 と F13 の 3 番の向きを描くと、枠の 1 画素の周に暗い画素が無い", () => {
    for (const id of ["F04", "F13"]) {
      const { photo } = viewOf(id, 3);
      const { widthPx: width, heightPx: height, rgb } = photo;
      let dark = 0;
      for (let pixel = 0; pixel < width * height; pixel += 1) {
        const column = pixel % width;
        const row = Math.floor(pixel / width);
        const onBorder = column === 0 || row === 0 || column === width - 1 || row === height - 1;
        if (onBorder && Math.min(rgb[pixel * RGB] ?? 0, rgb[pixel * RGB + 1] ?? 0, rgb[pixel * RGB + 2] ?? 0) < BORDER_DARK_BELOW) dark += 1;
      }
      assert.ok(dark < BORDER_FILL_LIMIT, `${id} の 3 番: 枠の暗い画素 ${String(dark)}`);
    }
  });
});

describe("光沢の正解と、光の当たらない側（Issue #59 の条件 2）", () => {
  it("光沢: 材質ごとの粗さの平均が記録した値と合い、照り返しの広さ（半分の角）はその粗さから式で求めた値と同じ", () => {
    for (const { truth } of built) {
      const recorded = RECORDED_ROUGHNESS[truth.id] ?? [];
      assert.equal(recorded.length, truth.materials.length, `${truth.id} の材質の数`);
      truth.materials.forEach((material, index) => {
        const where = `${truth.id} の ${material.name}`;
        assert.ok(Math.abs(material.meanRoughness - (recorded[index] ?? -1)) <= ROUGHNESS_TOLERANCE, `${where}: ${material.meanRoughness.toFixed(4)}`);
        assert.equal(material.highlightHalfAngleDeg, highlightHalfAngleDeg(material.meanRoughness), where);
      });
    }
  });

  it("吊る照明（F18）は、光の当たらない側も真っ黒にならない（RGB の最大が 20 未満の画素が、家具の画素の 2% 未満）", () => {
    const { photo, mask } = viewOf("F18", 5);
    let inside = 0;
    let nearBlack = 0;
    for (let pixel = 0; pixel < mask.length; pixel += 1) {
      if (mask[pixel] !== 1) continue;
      inside += 1;
      if (Math.max(photo.rgb[pixel * RGB] ?? 0, photo.rgb[pixel * RGB + 1] ?? 0, photo.rgb[pixel * RGB + 2] ?? 0) < NEAR_BLACK_MAX) nearBlack += 1;
    }
    assert.ok(nearBlack < inside * NEAR_BLACK_RATIO_LIMIT, `F18 の 5 番: ${String(nearBlack)} / ${String(inside)} 画素`);
  });
});

describe("凹凸・光沢・模様の正解（Issue #59 の条件 2・仕様書 8 章の本物らしさ）", () => {
  it("材質の正解は立体の材質と 1 対 1 で、法線の模様と半透明の札が立体と同じ。表面の面積の合計が三角形の面積の合計と合う", () => {
    for (const item of built) {
      const { materials } = item.scene.model;
      assert.equal(item.truth.materials.length, materials.length, item.truth.id);
      item.truth.materials.forEach((truth, index) => {
        const material = materials[index];
        assert.ok(material !== undefined);
        assert.equal(truth.hasNormalMap, material.normal !== null);
        assert.equal(truth.alphaMode, material.alphaMode);
        assert.ok(truth.highlightHalfAngleDeg > 0 && truth.highlightHalfAngleDeg <= 90);
      });
      let area = 0;
      for (const { positions, indices } of item.scene.model.primitives) {
        for (let at = 0; at < indices.length; at += RGB) area += triangleArea(positions, indices[at] ?? 0, indices[at + 1] ?? 0, indices[at + 2] ?? 0);
      }
      const truthArea = item.truth.materials.reduce((sum, material) => sum + material.surfaceAreaM2, 0);
      assert.ok(Math.abs(truthArea - area) < area * 1e-6, `${item.truth.id}: ${String(truthArea)} と ${String(area)}`);
    }
  });

  it("模様の札は ΔE2000 の中央値が 5 以上の物で、14 個。表面の点は 1 個あたり 2 万個ほど", () => {
    let patterned = 0;
    for (const { truth } of built) {
      assert.equal(truth.hasPattern, truth.baseColorVariation.medianDeltaE2000 >= PATTERN_DELTA_E2000, truth.id);
      assert.ok(truth.baseColorVariation.samples >= 20000, `${truth.id}: ${String(truth.baseColorVariation.samples)}`);
      if (truth.hasPattern) patterned += 1;
    }
    assert.equal(patterned, PATTERNED_COUNT);
  });

  it("凹凸: 21 個とも法線の模様を持ち、椅子・照明・敷物の 3 個では、模様を外して描くと、面の向きの正解の差の中央値が 0.1 度以上", () => {
    for (const item of built) assert.ok(item.truth.materials.some((material) => material.hasNormalMap), item.truth.id);
    // 21 個とも描くと 1 枚 0.3 秒ほど掛かるので、凹凸の強い椅子（F04）と、弱い照明（F18）・敷物（F21）の 3 個だけを描く。
    // 測った中央値は F04 が 2.871 度、F18 が 0.318 度、F21 が 0.215 度
    for (const id of ["F04", "F18", "F21"]) {
      const item = builtOf(id);
      const render = fronts.get(id);
      assert.ok(render !== undefined && render.maps !== null);
      const flat = { ...item.scene, model: { ...item.scene.model, materials: item.scene.model.materials.map((material) => ({ ...material, normal: null })) } };
      const flatMaps = renderFurnitureView(flat, 0, { withMaps: true }).maps;
      assert.ok(flatMaps !== null);
      const angles: number[] = [];
      for (let pixel = 0; pixel < render.mask.length; pixel += 1) {
        if (render.mask[pixel] !== 1) continue;
        let cos = 0;
        for (let axis = 0; axis < RGB; axis += 1) cos += (render.maps.normals[pixel * RGB + axis] ?? 0) * (flatMaps.normals[pixel * RGB + axis] ?? 0);
        angles.push((Math.acos(Math.min(1, cos)) * 180) / Math.PI);
      }
      angles.sort((a, b) => a - b);
      const median = angles[Math.floor(angles.length / 2)] ?? 0;
      assert.ok(median >= MIN_BUMP_MEDIAN_DEG, `${id}: ${median.toFixed(3)} 度`);
    }
  });

  it("光の入れ替え: 写真と違う光の正解を持ち、その光で描くと輪郭は同じで、家具の画素の 1 割以上の色が変わる", () => {
    for (const id of ["F01", "F09", "F19"]) {
      const item = builtOf(id);
      assert.notDeepEqual(item.truth.lights.alternate.key.directionToLight, item.truth.lights.photo.key.directionToLight);
      const photo = fronts.get(id);
      const relit = renderFurnitureView(item.scene, 0, { light: "alternate" });
      assert.ok(photo !== undefined);
      assert.equal(countMaskDifferences(relit.mask, photo.mask), 0, id);
      const inside = photo.mask.reduce((sum, value) => sum + value, 0);
      assert.ok(countDifferentPixels(photo.photo, relit.photo) >= inside * RELIGHT_MIN_RATIO, id);
    }
  });
});
