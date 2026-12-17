// Issue #59: 作り物の家具を描く式のうち、本物の立体が無くても確かめられる物を、小さな入力で調べる。
// 三角形の塗り（総当たりと継ぎ目）、色の差 ΔE2000（Sharma の表）、模様の補間、照り返しの広さ、部品の寸法の測り方、輪郭の詰め方。
// 立体の置き場（.cache/cc0-furniture）を使わないので、置き場の無い機械でも回る。
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { deltaE2000, srgbToLab, weightedMedian, type Lab } from "../../src/synthetic/furniture-color.ts";
import { measurePart, verticalHits, type PartCut } from "../../src/synthetic/furniture-parts.ts";
import { SUBPIXEL, rasterTriangle } from "../../src/synthetic/furniture-raster.ts";
import { encodeSrgb, maskFromSilhouette, silhouetteFromMask } from "../../src/synthetic/furniture-render.ts";
import { lightVisibility, shadowMapFor } from "../../src/synthetic/furniture-shadow.ts";
import { highlightHalfAngleDeg } from "../../src/synthetic/furniture-surface.ts";
import { sampleTexture, solidTexture, SRGB_TO_LINEAR, textureFromImage } from "../../src/synthetic/furniture-texture.ts";
import type { RenderMaterial, RenderModel, RenderPrimitive, TextureBinding } from "../../src/synthetic/furniture-types.ts";
import { createSeededDraws, type SeededDraws } from "../../src/synthetic/seeded-draws.ts";

const HALF_SUBPIXEL = SUBPIXEL / 2;
const IMAGE_W = 40;
const IMAGE_H = 30;
const RANDOM_TRIANGLES = 400;
const WEIGHT_TOLERANCE = 1e-9;
const REPEAT = 10497;
const CLAMP_TO_EDGE = 33071;

interface Fragment {
  readonly pixel: number;
  readonly l1: number;
  readonly l2: number;
}

const rasterize = (v: readonly number[], widthPx = IMAGE_W, heightPx = IMAGE_H): Fragment[] => {
  const fragments: Fragment[] = [];
  const [ax = 0, ay = 0, bx = 0, by = 0, cx = 0, cy = 0] = v;
  rasterTriangle(ax, ay, bx, by, cx, cy, 1, 1, 1, widthPx, heightPx, (pixel, _key, l1, l2) => {
    fragments.push({ pixel, l1, l2 });
  });
  return fragments;
};

// 総当たりの答え: 画素の中心が、3 本の辺の内（0 のときは下向きの辺か、水平で左向きの辺）にあるか。
// 試験の中で、反時計回り（y が下向きの画面で面積が正）に並べ直してから判定する
const insideByBruteForce = (v: readonly number[], px: number, py: number): boolean => {
  const [ax = 0, ay = 0, bx0 = 0, by0 = 0, cx0 = 0, cy0 = 0] = v;
  const area = (bx0 - ax) * (cy0 - ay) - (by0 - ay) * (cx0 - ax);
  if (area === 0) return false;
  const corners = area > 0 ? [ax, ay, bx0, by0, cx0, cy0] : [ax, ay, cx0, cy0, bx0, by0];
  for (let edge = 0; edge < 3; edge += 1) {
    const x0 = corners[edge * 2] ?? 0;
    const y0 = corners[edge * 2 + 1] ?? 0;
    const x1 = corners[((edge + 1) % 3) * 2] ?? 0;
    const y1 = corners[((edge + 1) % 3) * 2 + 1] ?? 0;
    const dx = x1 - x0;
    const dy = y1 - y0;
    const e = dx * (py - y0) - dy * (px - x0);
    const takesTie = dy > 0 || (dy === 0 && dx < 0);
    if (e < 0 || (e === 0 && !takesTie)) return false;
  }
  return true;
};

const centerOf = (pixel: number, widthPx = IMAGE_W): readonly [number, number] => [
  (pixel % widthPx) * SUBPIXEL + HALF_SUBPIXEL,
  Math.floor(pixel / widthPx) * SUBPIXEL + HALF_SUBPIXEL,
];

// 乱数の三角形 1 つ（格子の整数の座標 6 つ）。index が偶数なら頂点を画素の中心に乗せ、辺の上に中心が乗る場合を作る。
// 範囲は画像の外に 4 画素はみ出す
const randomTriangle = (draws: SeededDraws, index: number): number[] => {
  const coordinate = (size: number): number => {
    const cell = Math.floor(draws.uniform(-4, size + 4));
    return index % 2 === 0 ? cell * SUBPIXEL + HALF_SUBPIXEL : Math.floor(draws.uniform(-4 * SUBPIXEL, (size + 4) * SUBPIXEL));
  };
  return [coordinate(IMAGE_W), coordinate(IMAGE_H), coordinate(IMAGE_W), coordinate(IMAGE_H), coordinate(IMAGE_W), coordinate(IMAGE_H)];
};

// 総当たりで、塗るべき画素の番号を小さい順に並べる
const bruteForcePixels = (v: readonly number[]): number[] => {
  const expected: number[] = [];
  for (let pixel = 0; pixel < IMAGE_W * IMAGE_H; pixel += 1) {
    const [px, py] = centerOf(pixel);
    if (insideByBruteForce(v, px, py)) expected.push(pixel);
  }
  return expected;
};

// 塗った画素ごとに、重みから画素の中心が戻るかを確かめる。中心が頂点の座標に乗る画素の数を返す
const checkWeights = (v: readonly number[], fragments: readonly Fragment[]): number => {
  const [ax = 0, ay = 0, bx = 0, by = 0, cx = 0, cy = 0] = v;
  let onCenters = 0;
  for (const { pixel, l1, l2 } of fragments) {
    const [px, py] = centerOf(pixel);
    const l0 = 1 - l1 - l2;
    assert.ok(Math.abs(l0 * ax + l1 * bx + l2 * cx - px) < WEIGHT_TOLERANCE * SUBPIXEL * IMAGE_W, "重みから x が戻らない");
    assert.ok(Math.abs(l0 * ay + l1 * by + l2 * cy - py) < WEIGHT_TOLERANCE * SUBPIXEL * IMAGE_W, "重みから y が戻らない");
    if (v.includes(px) || v.includes(py)) onCenters += 1;
  }
  return onCenters;
};

// 長方形 box（左・上・右・下）を columns × rows に分けた格子の頂点。外枠の頂点は動かさず、
// 内の頂点は、半分を画素の中心に、残りを 1/256 画素の格子の乱数の位置にずらす
const jitteredGrid = (draws: SeededDraws, columns: number, rows: number, box: readonly [number, number, number, number]): number[] => {
  const [left, top, right, bottom] = box;
  const jitter = (value: number, onCenter: boolean): number =>
    onCenter ? Math.round(value / SUBPIXEL) * SUBPIXEL + HALF_SUBPIXEL : Math.round(value + draws.uniform(-SUBPIXEL, SUBPIXEL));
  const points: number[] = [];
  for (let j = 0; j <= rows; j += 1) {
    for (let i = 0; i <= columns; i += 1) {
      const x = left + ((right - left) * i) / columns;
      const y = top + ((bottom - top) * j) / rows;
      const isBorder = i === 0 || j === 0 || i === columns || j === rows;
      const onCenter = (i + j) % 2 === 0;
      points.push(Math.round(isBorder ? x : jitter(x, onCenter)), Math.round(isBorder ? y : jitter(y, onCenter)));
    }
  }
  return points;
};

describe("三角形の塗り（Issue #59 の描く式）", () => {
  it("乱数の三角形 400 個で、塗った画素が総当たりの判定と同じで、重みから画素の中心が戻る", () => {
    const draws = createSeededDraws(5959);
    let painted = 0;
    let onCenters = 0;
    for (let index = 0; index < RANDOM_TRIANGLES; index += 1) {
      const v = randomTriangle(draws, index);
      const fragments = rasterize(v);
      const got = new Set(fragments.map((fragment) => fragment.pixel));
      assert.equal(got.size, fragments.length, "同じ画素を 2 度塗った");
      assert.deepEqual([...got].sort((a, b) => a - b), bruteForcePixels(v), `三角形 ${String(index)}: ${v.join(",")}`);
      onCenters += checkWeights(v, fragments);
      painted += fragments.length;
    }
    assert.ok(painted > 0 && onCenters > 0, "塗った画素と、中心が頂点の座標に乗る画素がどちらも 1 個以上");
  });

  it("ゆがめた格子の三角形の網は、長方形の内の画素を、すき間も二重塗りも無く 1 回ずつ塗る", () => {
    const columns = 9;
    const rows = 7;
    // 外枠は画素の境目（中心から半画素ずれた所）に置き、外の辺の扱いに左右されないようにする
    const left = -3 * SUBPIXEL;
    const top = 2 * SUBPIXEL;
    const right = (IMAGE_W + 2) * SUBPIXEL;
    const bottom = (IMAGE_H - 3) * SUBPIXEL;
    const points = jitteredGrid(createSeededDraws(5960), columns, rows, [left, top, right, bottom]);
    const counts = new Uint8Array(IMAGE_W * IMAGE_H);
    const at = (i: number, j: number): [number, number] => [points[(j * (columns + 1) + i) * 2] ?? 0, points[(j * (columns + 1) + i) * 2 + 1] ?? 0];
    for (let j = 0; j < rows; j += 1) {
      for (let i = 0; i < columns; i += 1) {
        const p00 = at(i, j);
        const p10 = at(i + 1, j);
        const p01 = at(i, j + 1);
        const p11 = at(i + 1, j + 1);
        // 対角線の向きを互い違いにし、時計回りと反時計回りの三角形を混ぜる
        const triangles = (i + j) % 2 === 0 ? [[...p00, ...p10, ...p11], [...p00, ...p01, ...p11]] : [[...p10, ...p00, ...p01], [...p10, ...p11, ...p01]];
        for (const triangle of triangles) for (const { pixel } of rasterize(triangle)) counts[pixel] = (counts[pixel] ?? 0) + 1;
      }
    }
    let inside = 0;
    for (let pixel = 0; pixel < counts.length; pixel += 1) {
      const [px, py] = centerOf(pixel);
      const expected = px > left && px < right && py > top && py < bottom ? 1 : 0;
      inside += expected;
      assert.equal(counts[pixel], expected, `画素 ${String(pixel)} を ${String(counts[pixel])} 回塗った`);
    }
    assert.equal(inside, IMAGE_W * (IMAGE_H - 5));
  });

  it("面積 0 の三角形と、画像の外の三角形は 1 画素も塗らない", () => {
    assert.deepEqual(rasterize([0, 0, 10 * SUBPIXEL, 10 * SUBPIXEL, 20 * SUBPIXEL, 20 * SUBPIXEL]), []);
    assert.deepEqual(rasterize([-30 * SUBPIXEL, 0, -20 * SUBPIXEL, 0, -25 * SUBPIXEL, 5 * SUBPIXEL]), []);
  });
});

// Sharma, Wu, Dalal（2005）の CIEDE2000 の試験の表から 12 行。値は表の小数 4 桁
const SHARMA_ROWS: readonly (readonly [Lab, Lab, number])[] = [
  [[50, 2.6772, -79.7751], [50, 0, -82.7485], 2.0425],
  [[50, 3.1571, -77.2803], [50, 0, -82.7485], 2.8615],
  [[50, -1.3802, -84.2814], [50, 0, -82.7485], 1.0],
  [[50, 0, 0], [50, -1, 2], 2.3669],
  [[50, 2.49, -0.001], [50, -2.49, 0.0011], 7.2195],
  [[50, 2.5, 0], [73, 25, -18], 27.1492],
  [[50, 2.5, 0], [50, 3.1736, 0.5854], 1.0],
  [[60.2574, -34.0099, 36.2677], [60.4626, -34.1751, 39.4387], 1.2644],
  [[22.7233, 20.0904, -46.694], [23.0331, 14.973, -42.5619], 2.0373],
  [[90.9257, -0.5406, -0.9208], [88.6381, -0.8985, -0.7239], 1.5381],
  [[6.7747, -0.2908, -2.4247], [5.8714, -0.0985, -2.2286], 0.6377],
  [[2.0776, 0.0795, -1.135], [0.9033, -0.0636, -0.5514], 0.9082],
];
const SHARMA_DIGITS = 5e-5;

describe("色の差と、模様のある家具の線（Issue #59 の偽物の選び方）", () => {
  it("ΔE2000 が Sharma の表の 12 行と小数 4 桁で合い、入れ替えても同じ", () => {
    for (const [first, second, expected] of SHARMA_ROWS) {
      assert.ok(Math.abs(deltaE2000(first, second) - expected) < SHARMA_DIGITS, `${first.join(",")} と ${second.join(",")}: ${deltaE2000(first, second).toFixed(4)}`);
      assert.ok(Math.abs(deltaE2000(second, first) - expected) < SHARMA_DIGITS);
    }
  });

  it("sRGB の白は L* 100、黒は L* 0 で、灰色の a* と b* は 0 に近い", () => {
    const [whiteL, whiteA, whiteB] = srgbToLab(255, 255, 255);
    assert.ok(Math.abs(whiteL - 100) < 1e-3 && Math.abs(whiteA) < 1e-2 && Math.abs(whiteB) < 1e-2);
    assert.ok(Math.abs(srgbToLab(0, 0, 0)[0]) < 1e-9);
    const [, grayA, grayB] = srgbToLab(128, 128, 128);
    assert.ok(Math.abs(grayA) < 1e-2 && Math.abs(grayB) < 1e-2);
  });

  it("重み付きの中央値は、小さい順に重みを足して、合計の半分に届いた所の値", () => {
    assert.equal(weightedMedian([1, 2, 3], [1, 1, 1]), 2);
    assert.equal(weightedMedian([4, 3, 2, 1], [1, 1, 1, 3]), 1);
    assert.equal(weightedMedian([3, 1, 2], [0.1, 0.1, 5]), 2);
    assert.equal(weightedMedian([10, 1], [3, 1]), 10);
  });
});

describe("模様の補間と、色の符号化（Issue #59 の描く式）", () => {
  const binding = (wrap: number): TextureBinding => ({
    texture: textureFromImage("2x2", { widthPx: 2, heightPx: 2, channels: 3, data: Uint8Array.from([255, 0, 0, 0, 255, 0, 0, 0, 255, 255, 255, 255]) }, "linear"),
    texCoord: 0,
    sampler: { magFilter: null, minFilter: null, wrapS: wrap, wrapT: wrap },
    transform: null,
  });
  const out = new Float64Array(4);

  it("2×2 の模様の真ん中は 4 画素の平均、画素の中心はその画素の色、REPEAT は 1 周で同じ値", () => {
    sampleTexture(binding(REPEAT), 0.5, 0.5, -10, out);
    assert.deepEqual([...out].map((value) => Math.round(value * 1e6) / 1e6), [0.5, 0.5, 0.5, 1]);
    sampleTexture(binding(CLAMP_TO_EDGE), 0.25, 0.75, -10, out);
    assert.deepEqual([...out].slice(0, 3), [0, 0, 1]);
    sampleTexture(binding(REPEAT), 1.25, -0.25, -10, out);
    assert.deepEqual([...out].slice(0, 3), [0, 0, 1]);
  });

  it("縮小の段の最後は全体の平均で、遠い三角形はその段を引く", () => {
    sampleTexture(binding(REPEAT), 0.1, 0.9, 10, out);
    assert.deepEqual([...out].map((value) => Math.round(value * 1e6) / 1e6), [0.5, 0.5, 0.5, 1]);
  });

  it("1 色の模様はどこを引いても同じ色で、sRGB の表は 0 と 255 で端の値", () => {
    const solid: TextureBinding = { texture: solidTexture("one", [0.2, 0.4, 0.6]), texCoord: 0, sampler: { magFilter: null, minFilter: null, wrapS: REPEAT, wrapT: REPEAT }, transform: null };
    sampleTexture(solid, 0.3, 7.1, 0, out);
    assert.deepEqual([...out].map((value) => Math.round(value * 1e6) / 1e6), [0.2, 0.4, 0.6, 1]);
    assert.equal(SRGB_TO_LINEAR[0], 0);
    assert.equal(SRGB_TO_LINEAR[255], 1);
  });

  it("線形の値を sRGB の 0〜255 に直すと、表の値と 1 階調以内で往復し、範囲の外は端に寄る", () => {
    for (let value = 0; value <= 255; value += 1) assert.ok(Math.abs(encodeSrgb(SRGB_TO_LINEAR[value] ?? 0) - value) <= 1, String(value));
    assert.equal(encodeSrgb(-1), 0);
    assert.equal(encodeSrgb(2), 255);
  });
});

describe("照り返しの広さの正解（Issue #59 の材質の正解）", () => {
  // GGX の山の高さ D(θ) ∝ 1 / (cos²θ (α² − 1) + 1)²。正解の角で、真上の値の半分になるかを、試験の中の式で確かめる
  const ggx = (alpha: number, thetaDeg: number): number => {
    const cos2 = Math.cos((thetaDeg * Math.PI) / 180) ** 2;
    return 1 / (cos2 * (alpha * alpha - 1) + 1) ** 2;
  };

  it("粗さ 0.1〜0.8 では、正解の角で山の高さがちょうど半分になり、粗いほど広い", () => {
    let previous = 0;
    for (const roughness of [0.1, 0.2, 0.3, 0.5, 0.65, 0.8]) {
      const angle = highlightHalfAngleDeg(roughness);
      const alpha = roughness * roughness;
      assert.ok(Math.abs(ggx(alpha, angle) / ggx(alpha, 0) - 0.5) < 1e-9, `粗さ ${String(roughness)}: ${String(angle)} 度`);
      assert.ok(angle > previous);
      previous = angle;
    }
  });

  it("α² が 1/√2 以上のとても粗い面は、山が半分まで落ちないので 90 度", () => {
    assert.equal(highlightHalfAngleDeg(0.95), 90);
    assert.equal(highlightHalfAngleDeg(1), 90);
  });
});

// 箱を三角形 12 個にする。家具の座標（m）
const boxTriangles = (min: readonly number[], max: readonly number[]): { positions: Float32Array; indices: Uint32Array } => {
  const [x0 = 0, y0 = 0, z0 = 0] = min;
  const [x1 = 0, y1 = 0, z1 = 0] = max;
  const corners = [
    [x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0],
    [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1],
  ];
  const faces = [[0, 1, 2, 3], [5, 4, 7, 6], [4, 0, 3, 7], [1, 5, 6, 2], [3, 2, 6, 7], [4, 5, 1, 0]];
  const indices = faces.flatMap(([a = 0, b = 0, c = 0, d = 0]) => [a, b, c, a, c, d]);
  return { positions: Float32Array.from(corners.flat()), indices: Uint32Array.from(indices) };
};

describe("部品の寸法の測り方（Issue #59 の部品の正解）", () => {
  // 天板 1.0×0.6m、厚み 30mm（上の面が 730mm）。脚は 40×50mm の角柱を 4 本
  const geometry = {
    primitives: [
      boxTriangles([-0.5, 0.7, -0.3], [0.5, 0.73, 0.3]),
      ...[-1, 1].flatMap((sx) => [-1, 1].map((sz) => boxTriangles([sx * 0.45 - 0.02, 0, sz * 0.25 - 0.025], [sx * 0.45 + 0.02, 0.7, sz * 0.25 + 0.025]))),
    ],
  };
  const cut = (part: PartCut["part"], heightMm: [number, number], xMm: [number, number], zMm: [number, number]): PartCut => ({ part, heightMm, xMm, zMm });
  const FLOAT32_M = 1e-6;

  it("天板の厚み 30mm・脚の太さ 40mm・座面（天板の上の面）の高さ 730mm を、25 本の光線と 5 つの断面の全部で測る", () => {
    const top = measurePart(geometry, cut("topThicknessM", [650, 800], [-200, 200], [-100, 100]));
    const leg = measurePart(geometry, cut("legThicknessM", [100, 600], [-500, -400], [200, 300]));
    const seat = measurePart(geometry, cut("seatHeightM", [600, 800], [-200, 200], [-100, 100]));
    assert.ok(top !== null && leg !== null && seat !== null);
    assert.ok(Math.abs(top.valueM - 0.03) < FLOAT32_M && top.samples === 25 && top.maxM - top.minM < FLOAT32_M);
    assert.ok(Math.abs(leg.valueM - 0.04) < FLOAT32_M && leg.samples === 5);
    assert.ok(Math.abs(seat.valueM - 0.73) < FLOAT32_M && seat.samples === 25);
  });

  it("範囲に面の無い切り方は null で、縦の光線は天板の上と下の 2 面に当たる", () => {
    assert.equal(measurePart(geometry, cut("legThicknessM", [100, 600], [-100, 100], [-100, 100])), null);
    assert.equal(measurePart(geometry, cut("topThicknessM", [800, 900], [-200, 200], [-100, 100])), null);
    assert.deepEqual(verticalHits(geometry, 0.1, 0.05).map((y) => Math.round(y * 1000)).sort((a, b) => a - b), [700, 730]);
  });
});

// 水平な正方形 1 枚（三角形 2 つ）。中心 (cx, cz)、半分の幅 half、高さ y（m）
const quad = (cx: number, cz: number, half: number, y: number): RenderPrimitive => ({
  name: "quad",
  positions: Float32Array.from([cx - half, y, cz + half, cx + half, y, cz + half, cx + half, y, cz - half, cx - half, y, cz - half]),
  normals: Float32Array.from([0, 1, 0, 0, 1, 0, 0, 1, 0, 0, 1, 0]),
  tangents: Float32Array.from([1, 0, 0, 1, 1, 0, 0, 1, 1, 0, 0, 1, 1, 0, 0, 1]),
  texcoords0: null,
  texcoords1: null,
  indices: Uint32Array.from([0, 1, 2, 0, 2, 3]),
  material: 0,
});
const OPAQUE: RenderMaterial = {
  name: "opaque",
  baseColorFactor: [0.5, 0.5, 0.5, 1],
  baseColor: null,
  metallicFactor: 0,
  roughnessFactor: 1,
  metallicRoughness: null,
  occlusion: null,
  normal: null,
  emissive: [0, 0, 0],
  emissiveTexture: null,
  alphaMode: "OPAQUE",
  alphaCutoff: 0.5,
  doubleSided: false,
  unlit: false,
};

describe("家具が自分に落とす影（Issue #59 の描く式）", () => {
  // 2m 四方の板（高さ 10mm）と、その上 0.5m に浮かせた 0.4m 四方の板。光は真上から 45 度ずつ傾けた 3 つ
  const model: RenderModel = {
    primitives: [quad(0, 0, 1, 0.01), quad(0, 0, 0.2, 0.5)],
    materials: [OPAQUE],
    bounds: { min: { x: -1, y: 0, z: -1 }, max: { x: 1, y: 0.5, z: 1 } },
  };
  const lights = [
    { x: 0, y: 1, z: 0 },
    { x: -Math.SQRT1_2, y: Math.SQRT1_2, z: 0 },
    { x: 0.5, y: Math.SQRT1_2, z: 0.5 },
  ];

  it("遮る物の無い所は、平らな面のどこでも、主光が全部当たる（見える割合が 1）", () => {
    for (const direction of lights) {
      const map = shadowMapFor(model, { directionToLight: direction, rgb: [1, 1, 1], intensity: 1 });
      for (let i = 0; i <= 40; i += 1) {
        // 浮かせた板の影が落ちる帯（光の向きに 0.5m ずれた所）を避け、板の手前の端の側だけを見る
        const x = -0.95 + i * 0.01;
        const z = -0.95 + i * 0.005;
        const visibility = lightVisibility(map, x, 0.01, z, 0, 1, 0);
        assert.ok(Math.abs(visibility - 1) < 1e-9, `光 ${JSON.stringify(direction)}、点 (${x.toFixed(3)}, ${z.toFixed(3)}): ${String(visibility)}`);
      }
    }
  });

  it("浮かせた板の真下（光の向きに写した所）は、主光が当たらない（見える割合が 0）", () => {
    for (const direction of lights) {
      const map = shadowMapFor(model, { directionToLight: direction, rgb: [1, 1, 1], intensity: 1 });
      // 浮かせた板の中心から、光と逆の向きに 0.49m 下ろした所（下の板の上の面）
      const t = (0.5 - 0.01) / direction.y;
      assert.equal(lightVisibility(map, -direction.x * t, 0.01, -direction.z * t, 0, 1, 0), 0, JSON.stringify(direction));
    }
  });
});

describe("輪郭の正解の詰め方（Issue #59 の輪郭の正解）", () => {
  it("写った画素の並びを行ごとの区間にして戻すと、元と同じで、面積と外接の長方形が合う", () => {
    const draws = createSeededDraws(5961);
    const mask = new Uint8Array(IMAGE_W * IMAGE_H);
    for (let pixel = 0; pixel < mask.length; pixel += 1) mask[pixel] = draws.uniform(0, 1) < 0.3 ? 1 : 0;
    mask[IMAGE_W - 1] = 1;
    const silhouette = silhouetteFromMask(mask, IMAGE_W, IMAGE_H);
    assert.deepEqual(maskFromSilhouette(silhouette, IMAGE_W, IMAGE_H), mask);
    assert.equal(silhouette.areaPx, mask.reduce((sum, value) => sum + value, 0));
    assert.equal(silhouette.boundsPx.right, IMAGE_W - 1);
    assert.equal(silhouette.boundsPx.top, 0);
  });
});
