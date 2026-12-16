// Issue #59 の条件 2: 1 個ごとに 8 方向の絵と、正解の寸法・輪郭・凹凸（面の向き）・光沢がある。
// 正解を JSON にして読み直し、欠けを数える。8 方向とも描いて、輪郭・面の向き・材料の正解の絵が家具の画素を全部埋めるかも見る。
// 最後に、仕様書 8 章の家具の行（寸法・輪郭・本物らしさ・凹凸と光沢・光の入れ替え）が、この材料で測れる形かを確かめる。
// 輪郭の正解は写真と同じ計算から作るので、それとは別に、箱の角を写した範囲と面積でも突き合わせる。
// 凹凸と光沢も、生成の式どうしを比べるだけでなく、描いた絵の画素を、この試験の中で計算した値と比べる。
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { cameraBasis, projectToPixel } from "../../src/synthetic/furniture-camera.ts";
import { FURNITURE_CATALOG } from "../../src/synthetic/furniture-catalog.ts";
import { buildFurnitureTruth } from "../../src/synthetic/furniture-generator.ts";
import { maskFromSilhouette, renderFurnitureView } from "../../src/synthetic/furniture-render.ts";
import { REQUIRED_PARTS_BY_KIND, listMissingFurnitureFields } from "../../src/synthetic/furniture-truth-check.ts";
import type { FurnitureBox, FurnitureTruth, PartName, PartsTruth, TruthMaps, ViewTruth } from "../../src/synthetic/furniture-types.ts";
import type { Vec3 } from "../../src/synthetic/room-types.ts";
import { isFields } from "../../src/shared/narrow.ts";

const VIEW_COUNT = 8;
const YAW_STEP_DEG = 45;
// 仕様書 8 章: 輪郭は画像の幅 1,000px で測る
const IMAGE_WIDTH_PX = 1000;
const NO_MATERIAL = 255;
const RGB_CHANNELS = 3;
const UNIT_TOLERANCE = 1e-5;
const LENGTH_TOLERANCE_M = 1e-9;
const RAD_PER_DEG = Math.PI / 180;
const HALF = 0.5;
const SPEC_TOTAL = 21;
const BLUE = 2;
const MAX_CHANNEL = 255;
// 画素は、中心（左上の角から 0.5 画素）を通る光線が家具に当たると写る
const PIXEL_CENTER = 0.5;
// 外接の長方形の許す差。写した範囲の端が角の 1 点のとき、そのすぐ内の画素の中心が掛からないことがあるので、1 画素まで許す
const BOUNDS_TOLERANCE_PX = 1;
// 箱の 8 つの角の番号の、x・y・z の高い側を表す位
const CORNER_COUNT = 8;
const X_BIT = 1;
const Y_BIT = 2;
const Z_BIT = 4;
// 凸な多角形の境界は、幅と高さの両方に単調な 4 本に分けられ、1 本が通る画素は Δx + Δy + 3 個以下。
// 4 本の合計は 2 ×（幅 + 高さ）+ 12 個以下で、画素の中心を数えた面積と多角形の面積の差は、境界が通る画素の数を超えない
const MONOTONE_PIECES = 4;
const EXTRA_PIXELS_PER_PIECE = 3;
const DOUBLE = 2;
// 凹凸と光沢は 0 番の向き（正面）の絵で見る。中央値を取る材料は、写る画素が 100 個以上の物
const SURFACE_VIEW = 0;
const MIN_MATERIAL_PIXELS = 100;
// 面の向きを Float32 で持つ誤差は 1e-5 度より小さいので、傾きの上限は 1e-3 度まで許す
const TILT_TOLERANCE_DEG = 1e-3;
// 照り返しの差の許す幅。写真は 1 階調に丸めるので差は 1 未満ずれ、面の向きの Float32 の誤差の分を 0.01 足す
const SPECULAR_TOLERANCE = 1.01;
// 拡散が 0 に近い画素は、描く側の判定（拡散が正のときだけ照り返す）と Float32 の誤差でずれるので外す
const DIFFUSE_FLOOR = 1e-3;
// 丸めより大きい照り返し（2 階調以上）が写った画素を「照り返しのある画素」と数える
const VISIBLE_SPECULAR = 2;
// 写真の光は白（色の倍率が 3 色とも 1）。照り返しの差を 3 色とも同じ式で比べられる
const WHITE_LIGHT = [1, 1, 1] as const;

const truths: readonly FurnitureTruth[] = FURNITURE_CATALOG.map((entry) => buildFurnitureTruth(entry));

const boxesOf = (truth: FurnitureTruth, parts: readonly PartName[]): readonly FurnitureBox[] =>
  truth.boxes.filter((box) => parts.includes(box.part));

// 部品の正解を、生成器の値ではなく箱の形から測り直す
const measuredParts = (truth: FurnitureTruth): PartsTruth => {
  const tops = boxesOf(truth, ["top", "pile"]);
  const legs = boxesOf(truth, ["leg", "pole"]);
  const seats = boxesOf(truth, ["seat", "cushion", "mattress"]);
  const topBox = tops.reduce<FurnitureBox | null>((best, box) => (best === null || box.max.y > best.max.y ? box : best), null);
  return {
    topThicknessM: topBox === null ? null : topBox.max.y - topBox.min.y,
    legThicknessM: legs.length === 0 ? null : Math.min(...legs.map((box) => Math.min(box.max.x - box.min.x, box.max.z - box.min.z))),
    seatHeightM: seats.length === 0 ? null : Math.max(...seats.map((box) => box.max.y)),
  };
};

const withoutPath = (value: unknown, path: readonly (string | number)[]): unknown => {
  const copy: unknown = structuredClone(value);
  let cursor: unknown = copy;
  for (const key of path.slice(0, -1)) {
    assert.ok(isFields(cursor));
    cursor = cursor[String(key)];
  }
  const last = path.at(-1);
  assert.ok(isFields(cursor) && last !== undefined);
  Reflect.deleteProperty(cursor, String(last));
  return copy;
};

describe("8 方向の絵と、正解の欠け（Issue #59 の条件 2）", () => {
  it("21 個とも 8 方向で、向きは 45 度おき、画像の幅は 1,000px", () => {
    assert.equal(truths.length, SPEC_TOTAL);
    for (const truth of truths) {
      assert.equal(truth.views.length, VIEW_COUNT, truth.id);
      truth.views.forEach((view, index) => {
        assert.equal(view.index, index);
        assert.equal(view.camera.yawDeg, index * YAW_STEP_DEG, truth.id);
        assert.equal(view.camera.imageWidthPx, IMAGE_WIDTH_PX, truth.id);
      });
    }
  });

  it("21 個とも、正解を JSON から読み直すと、欠けた項目が 0 件", () => {
    const missing = truths.flatMap((truth) =>
      listMissingFurnitureFields(JSON.parse(JSON.stringify(truth))).map((path) => `${truth.id}: ${path}`),
    );
    assert.deepEqual(missing, []);
  });

  it("正解から項目を消すと、欠けとして見つかる", () => {
    const chair = truths.find((truth) => truth.kind === "chair");
    assert.ok(chair !== undefined);
    const parsed: unknown = JSON.parse(JSON.stringify(chair));
    assert.ok(listMissingFurnitureFields(withoutPath(parsed, ["parts", "seatHeightM"])).includes("parts.seatHeightM"));
    assert.ok(listMissingFurnitureFields(withoutPath(parsed, ["views", 3, "silhouette"])).includes("views[3].silhouette"));
    assert.ok(listMissingFurnitureFields(withoutPath(parsed, ["materials", 0, "gloss"])).includes("materials[0].gloss"));
    assert.ok(listMissingFurnitureFields(withoutPath(parsed, ["license"])).includes("license"));
  });

  it("寸法の正解は箱の外形と同じで、部品の正解は箱から測り直した値と同じ", () => {
    for (const truth of truths) {
      const xs = truth.boxes.flatMap((box) => [box.min.x, box.max.x]);
      const ys = truth.boxes.flatMap((box) => [box.min.y, box.max.y]);
      const zs = truth.boxes.flatMap((box) => [box.min.z, box.max.z]);
      assert.ok(Math.abs(Math.max(...xs) - Math.min(...xs) - truth.size.widthM) < LENGTH_TOLERANCE_M, truth.id);
      assert.ok(Math.abs(Math.max(...zs) - Math.min(...zs) - truth.size.depthM) < LENGTH_TOLERANCE_M, truth.id);
      assert.ok(Math.abs(Math.max(...ys) - truth.size.heightM) < LENGTH_TOLERANCE_M, truth.id);
      assert.ok(Math.abs(Math.min(...ys)) < LENGTH_TOLERANCE_M, `${truth.id} が床から浮いている`);
      const measured = measuredParts(truth);
      for (const key of REQUIRED_PARTS_BY_KIND[truth.kind]) {
        const expected = measured[key];
        const actual = truth.parts[key];
        assert.ok(expected !== null && actual !== null, `${truth.id} の ${key} が無い`);
        assert.ok(Math.abs(expected - actual) < LENGTH_TOLERANCE_M, `${truth.id} の ${key}: 正解 ${String(actual)}、箱 ${String(expected)}`);
      }
    }
  });

  it("光沢の正解: 照り返しの広さ（半分の角）が、光沢の式の値と同じ", () => {
    for (const truth of truths) {
      for (const material of truth.materials) {
        const { specular, shininess, highlightHalfAngleDeg } = material.gloss;
        assert.ok(specular >= 0 && specular <= 1 && shininess > 0, `${truth.id} ${material.name}`);
        assert.ok(Math.abs(Math.cos(highlightHalfAngleDeg * RAD_PER_DEG) ** shininess - HALF) < UNIT_TOLERANCE, truth.id);
      }
    }
  });
});

// 正解の絵の欠けを数える。家具の画素は長さ 1 の面の向きと材料の番号を持ち、背景の画素は持たない
const countMapGaps = (truth: FurnitureTruth, mask: Uint8Array, maps: TruthMaps): number => {
  let gaps = 0;
  for (let pixel = 0; pixel < mask.length; pixel += 1) {
    const nx = maps.normals[pixel * RGB_CHANNELS] ?? 0;
    const ny = maps.normals[pixel * RGB_CHANNELS + 1] ?? 0;
    const nz = maps.normals[pixel * RGB_CHANNELS + 2] ?? 0;
    const material = maps.materialIndex[pixel] ?? NO_MATERIAL;
    const isFurniture = mask[pixel] === 1;
    const isNormalOk = isFurniture ? Math.abs(Math.hypot(nx, ny, nz) - 1) < UNIT_TOLERANCE : nx === 0 && ny === 0 && nz === 0;
    const isMaterialOk = isFurniture ? material < truth.materials.length : material === NO_MATERIAL;
    if (!isNormalOk || !isMaterialOk) gaps += 1;
  }
  return gaps;
};

// 1 方向の絵を描き、輪郭の正解・枠・正解の絵を確かめる
const checkView = (truth: FurnitureTruth, view: ViewTruth): void => {
  const { photo, mask, maps } = renderFurnitureView(truth, view.index, { withMaps: true });
  assert.ok(maps !== null);
  const { imageWidthPx: width, imageHeightPx: height } = view.camera;
  assert.equal(photo.widthPx, width);
  assert.equal(photo.heightPx, height);
  const label = `${truth.id} の ${String(view.index)} 番`;
  assert.deepEqual(mask, maskFromSilhouette(view.silhouette, width, height), `${label} の輪郭`);
  const { left, top, right, bottom } = view.silhouette.boundsPx;
  assert.ok(left > 0 && top > 0 && right < width - 1 && bottom < height - 1, `${label} が枠に触れる`);
  assert.equal(countMapGaps(truth, mask, maps), 0, `${label} の正解の絵の欠け`);
  assert.equal(view.silhouette.areaPx, mask.reduce((sum, value) => sum + value, 0), label);
};

// 正解の色の絵の、家具の画素の色の種類の数
const countAlbedoColors = (mask: Uint8Array, maps: TruthMaps): number => {
  const colors = new Set<number>();
  for (let pixel = 0; pixel < mask.length; pixel += 1) {
    if (mask[pixel] !== 1) continue;
    const offset = pixel * RGB_CHANNELS;
    colors.add(((maps.albedo[offset] ?? 0) << 16) | ((maps.albedo[offset + 1] ?? 0) << 8) | (maps.albedo[offset + 2] ?? 0));
  }
  return colors.size;
};

describe("8 方向の絵と、輪郭・面の向き・材料の正解の絵（Issue #59 の条件 2）", () => {
  it("168 枚とも、家具が枠に収まり、輪郭の正解と写った画素が一致し、正解の絵に欠けが 0 画素", () => {
    const views = truths.flatMap((truth) => truth.views.map((view) => ({ truth, view })));
    assert.equal(views.length, SPEC_TOTAL * VIEW_COUNT);
    for (const { truth, view } of views) checkView(truth, view);
  });
});

describe("仕様書 8 章の家具の行が、この材料で測れる（Issue #59）", () => {
  it("家具の寸法: 種類ごとに要る部品（天板の厚み・脚の太さ・座面の高さ）の正解がそろい、3 つとも 1 個以上で使う", () => {
    const used = new Set(truths.flatMap((truth) => REQUIRED_PARTS_BY_KIND[truth.kind]));
    assert.deepEqual([...used].sort(), ["legThicknessM", "seatHeightM", "topThicknessM"]);
    for (const truth of truths) assert.ok(REQUIRED_PARTS_BY_KIND[truth.kind].length > 0, truth.id);
  });

  it("本物らしさ: 模様のある家具では、正解の色の絵が 1 色でなく、模様の細かさの正解を持つ", () => {
    const patterned = truths.filter((truth) => truth.hasPattern);
    assert.ok(patterned.length > 0);
    for (const truth of patterned) {
      const { maps, mask } = renderFurnitureView(truth, 1, { withMaps: true });
      assert.ok(maps !== null);
      assert.ok(countAlbedoColors(mask, maps) > 1, truth.id);
      assert.ok(truth.materials.some((material) => material.pattern.kind !== "none" && material.pattern.periodM > 0), truth.id);
    }
  });

  it("凹凸の記録: 凹凸のある材料では、傾きの正解（度）が 0 より大きく、正接の値（slope）と対応する", () => {
    for (const truth of truths) {
      for (const material of truth.materials) {
        if (material.bump.kind === "none") continue;
        assert.ok(material.bump.tiltDeg > 0 && Math.abs(Math.tan(material.bump.tiltDeg * RAD_PER_DEG) - material.bump.slope) < UNIT_TOLERANCE);
      }
    }
  });

  it("光の入れ替え: 写真と違う光の正解を持ち、その光で描くと写真と違う絵になる", () => {
    for (const truth of truths) {
      const photoLit = renderFurnitureView(truth, 0).photo;
      const otherLit = renderFurnitureView(truth, 0, { light: "alternate" }).photo;
      assert.notDeepEqual(otherLit.rgb, photoLit.rgb, truth.id);
    }
  });
});

interface PixelPoint {
  readonly x: number;
  readonly y: number;
}

const boxCorners = (box: FurnitureBox): readonly Vec3[] =>
  Array.from({ length: CORNER_COUNT }, (_, corner) => ({
    x: (corner & X_BIT) === 0 ? box.min.x : box.max.x,
    y: (corner & Y_BIT) === 0 ? box.min.y : box.max.y,
    z: (corner & Z_BIT) === 0 ? box.min.z : box.max.z,
  }));

// 箱の角を、カメラの式（projectToPixel）で写真の座標に写す。描画の光線の計算は通らない
const projectCorners = (boxes: readonly FurnitureBox[], view: ViewTruth): readonly PixelPoint[] => {
  const basis = cameraBasis(view.camera);
  return boxes.flatMap((box) =>
    boxCorners(box).map((corner) => {
      const { xPx, yPx, depth } = projectToPixel(view.camera, basis, corner);
      assert.ok(depth > 0, "角がカメラの後ろにある");
      return { x: xPx, y: yPx };
    }),
  );
};

const turn = (origin: PixelPoint, first: PixelPoint, second: PixelPoint): number =>
  (first.x - origin.x) * (second.y - origin.y) - (first.y - origin.y) * (second.x - origin.x);

// 点の集まりを包む凸な多角形（Andrew の方法）。角は反時計回りに並ぶ
const convexHull = (points: readonly PixelPoint[]): readonly PixelPoint[] => {
  const sorted = [...points].sort((a, b) => a.x - b.x || a.y - b.y);
  const half = (ordered: readonly PixelPoint[]): PixelPoint[] => {
    const chain: PixelPoint[] = [];
    for (const point of ordered) {
      while (chain.length >= DOUBLE && turn(chain.at(-DOUBLE) ?? point, chain.at(-1) ?? point, point) <= 0) chain.pop();
      chain.push(point);
    }
    return chain.slice(0, -1);
  };
  return [...half(sorted), ...half([...sorted].reverse())];
};

// 多角形の面積（靴ひもの式）
const polygonArea = (polygon: readonly PixelPoint[]): number => {
  let twice = 0;
  polygon.forEach((point, index) => {
    const next = polygon[(index + 1) % polygon.length] ?? point;
    twice += point.x * next.y - next.x * point.y;
  });
  return Math.abs(twice) / DOUBLE;
};

// 1 枚の輪郭の外接の長方形を、箱の角を写した範囲と比べる
const checkBoundsAgainstCorners = (truth: FurnitureTruth, view: ViewTruth): void => {
  const points = projectCorners(truth.boxes, view);
  const xs = points.map((point) => point.x);
  const ys = points.map((point) => point.y);
  // 中心が範囲に入る画素の番号の、いちばん小さい物と大きい物
  const expected = {
    left: Math.ceil(Math.min(...xs) - PIXEL_CENTER),
    right: Math.floor(Math.max(...xs) - PIXEL_CENTER),
    top: Math.ceil(Math.min(...ys) - PIXEL_CENTER),
    bottom: Math.floor(Math.max(...ys) - PIXEL_CENTER),
  };
  const actual = view.silhouette.boundsPx;
  for (const key of ["left", "right", "top", "bottom"] as const) {
    const label = `${truth.id} の ${String(view.index)} 番の ${key}: 輪郭 ${String(actual[key])}、角から ${String(expected[key])}`;
    assert.ok(Math.abs(actual[key] - expected[key]) <= BOUNDS_TOLERANCE_PX, label);
  }
};

// 1 箱の家具の 1 枚の輪郭の面積を、箱の角を写した凸な多角形の面積と比べる
const checkAreaAgainstPolygon = (truth: FurnitureTruth, view: ViewTruth): void => {
  const hull = convexHull(projectCorners(truth.boxes, view));
  const xs = hull.map((point) => point.x);
  const ys = hull.map((point) => point.y);
  const boundaryPixels = DOUBLE * (Math.max(...xs) - Math.min(...xs) + Math.max(...ys) - Math.min(...ys)) + MONOTONE_PIECES * EXTRA_PIXELS_PER_PIECE;
  const area = polygonArea(hull);
  const label = `${truth.id} の ${String(view.index)} 番: 輪郭 ${String(view.silhouette.areaPx)}px、多角形 ${area.toFixed(1)}px、許す差 ${boundaryPixels.toFixed(0)}px`;
  assert.ok(Math.abs(view.silhouette.areaPx - area) <= boundaryPixels, label);
};

describe("輪郭の正解を、箱の角を写した形と突き合わせる（Issue #59 の条件 2）", () => {
  it("168 枚とも、輪郭の外接の長方形が、箱の 8 つの角を写した範囲の内の画素と ±1px で合う", () => {
    const views = truths.flatMap((truth) => truth.views.map((view) => ({ truth, view })));
    assert.equal(views.length, SPEC_TOTAL * VIEW_COUNT);
    for (const { truth, view } of views) checkBoundsAgainstCorners(truth, view);
  });

  it("1 箱だけの敷物は、8 方向とも、輪郭の面積が箱の角を写した多角形の面積と、境界が通る画素の数の内で合う", () => {
    const rugs = truths.filter((truth) => truth.kind === "rug");
    assert.equal(rugs.length, DOUBLE);
    for (const rug of rugs) assert.equal(rug.boxes.length, 1, `${rug.id} は 1 箱`);
    for (const rug of rugs) rug.views.forEach((view) => { checkAreaAgainstPolygon(rug, view); });
  });
});

// 面の向きの正解と、いちばん近い軸（面の法線）とのなす角（度）。凹凸の傾きは 12 度までで 45 度より小さいので、
// いちばん大きい成分の軸が、その画素の面の法線になる
const tiltFromFaceDeg = (normals: Float32Array, pixel: number): number => {
  const components = [0, 1, BLUE].map((axis) => Math.abs(normals[pixel * RGB_CHANNELS + axis] ?? 0)).sort((a, b) => b - a);
  const [largest = 0, second = 0, third = 0] = components;
  return Math.atan2(Math.hypot(second, third), largest) / RAD_PER_DEG;
};

const median = (values: readonly number[]): number => {
  const sorted = [...values].sort((a, b) => a - b);
  return sorted[Math.floor(sorted.length * HALF)] ?? Number.NaN;
};

// 材料の番号ごとの、家具の画素の傾き（度）の並び
const tiltsByMaterial = (mask: Uint8Array, maps: TruthMaps): ReadonlyMap<number, readonly number[]> => {
  const groups = new Map<number, number[]>();
  for (let pixel = 0; pixel < mask.length; pixel += 1) {
    if (mask[pixel] !== 1) continue;
    const material = maps.materialIndex[pixel] ?? NO_MATERIAL;
    const tilts = groups.get(material) ?? [];
    tilts.push(tiltFromFaceDeg(maps.normals, pixel));
    groups.set(material, tilts);
  }
  return groups;
};

// 1 個の家具の 0 番の向きを描き、材料ごとの傾きを確かめる。見た材料の数を、凹凸のある物と無い物に分けて返す
const checkMaterialTilts = (truth: FurnitureTruth): { readonly bumpy: number; readonly flat: number } => {
  const { mask, maps } = renderFurnitureView(truth, SURFACE_VIEW, { withMaps: true });
  assert.ok(maps !== null);
  let bumpy = 0;
  let flat = 0;
  for (const [index, tilts] of tiltsByMaterial(mask, maps)) {
    const material = truth.materials[index];
    assert.ok(material !== undefined, `${truth.id} の材料 ${String(index)}`);
    const label = `${truth.id} の ${material.name}（傾きの正解 ${material.bump.tiltDeg.toFixed(2)} 度、${String(tilts.length)} 画素）`;
    const largest = tilts.reduce((max, tilt) => Math.max(max, tilt), 0);
    if (material.bump.kind === "none") {
      assert.equal(largest, 0, `${label} が傾いている`);
      flat += 1;
      continue;
    }
    assert.ok(tilts.length >= MIN_MATERIAL_PIXELS, `${label} の画素が少ない`);
    const middle = median(tilts);
    assert.ok(middle > 0 && middle <= material.bump.tiltDeg, `${label} の中央値 ${middle.toFixed(3)} 度`);
    assert.ok(largest <= material.bump.tiltDeg + TILT_TOLERANCE_DEG, `${label} の最大 ${largest.toFixed(4)} 度`);
    bumpy += 1;
  }
  return { bumpy, flat };
};

// 画素の中心を通る光線の向きの逆（見る人への向き、長さ 1）。カメラの前・右・上の向きと焦点だけから作る
const towardViewer = (view: ViewTruth, basis: ReturnType<typeof cameraBasis>, pixel: number): Vec3 => {
  const { camera } = view;
  const { forward, right, up } = basis;
  const rightPx = (pixel % camera.imageWidthPx) + PIXEL_CENTER - camera.principalPointPx.x;
  const upPx = camera.principalPointPx.y - (Math.floor(pixel / camera.imageWidthPx) + PIXEL_CENTER);
  const ray = {
    x: forward.x * camera.focalPx + right.x * rightPx + up.x * upPx,
    y: forward.y * camera.focalPx + right.y * rightPx + up.y * upPx,
    z: forward.z * camera.focalPx + right.z * rightPx + up.z * upPx,
  };
  const length = Math.hypot(ray.x, ray.y, ray.z);
  return { x: -ray.x / length, y: -ray.y / length, z: -ray.z / length };
};

const withoutSpecular = (truth: FurnitureTruth): FurnitureTruth => ({
  ...truth,
  materials: truth.materials.map((material) => ({ ...material, gloss: { ...material.gloss, specular: 0 } })),
});

// 1 画素の照り返しの式の値（階調）。面の向きの正解・光・見る人への向きの、半分の向き（Blinn-Phong）から求める
const expectedSpecular = (truth: FurnitureTruth, normal: Vec3, viewer: Vec3, materialIndex: number): number => {
  const light = truth.lights.photo;
  const toLight = light.directionToLight;
  const halfway = { x: toLight.x + viewer.x, y: toLight.y + viewer.y, z: toLight.z + viewer.z };
  const facing = Math.max(0, (normal.x * halfway.x + normal.y * halfway.y + normal.z * halfway.z) / Math.hypot(halfway.x, halfway.y, halfway.z));
  const material = truth.materials[materialIndex];
  assert.ok(material !== undefined, `${truth.id} の材料 ${String(materialIndex)}`);
  return material.gloss.specular * light.intensity * MAX_CHANNEL * facing ** material.gloss.shininess;
};

// 1 個の家具の 0 番の向きを、照り返しありと無しで描き、差を式の値と比べる。比べた画素と、照り返しのある画素の数を返す
const checkSpecular = (truth: FurnitureTruth): { readonly compared: number; readonly highlighted: number } => {
  const { directionToLight: toLight, rgb } = truth.lights.photo;
  assert.deepEqual(rgb, WHITE_LIGHT, `${truth.id} の写真の光が白でない`);
  const view = truth.views[SURFACE_VIEW];
  assert.ok(view !== undefined);
  const glossy = renderFurnitureView(truth, SURFACE_VIEW, { withMaps: true });
  const matte = renderFurnitureView(withoutSpecular(truth), SURFACE_VIEW).photo;
  assert.ok(glossy.maps !== null);
  const { normals, materialIndex } = glossy.maps;
  const basis = cameraBasis(view.camera);
  let compared = 0;
  let highlighted = 0;
  for (let pixel = 0; pixel < glossy.mask.length; pixel += 1) {
    const offset = pixel * RGB_CHANNELS;
    const normal = { x: normals[offset] ?? 0, y: normals[offset + 1] ?? 0, z: normals[offset + BLUE] ?? 0 };
    const glossyRgb = glossy.photo.rgb.subarray(offset, offset + RGB_CHANNELS);
    // 家具の外と、拡散が 0 に近い画素と、255 に張り付いて照り返しの大きさが読めない画素は外す
    const isDiffuseLit = normal.x * toLight.x + normal.y * toLight.y + normal.z * toLight.z > DIFFUSE_FLOOR;
    if (glossy.mask[pixel] !== 1 || !isDiffuseLit || glossyRgb.some((value) => value >= MAX_CHANNEL)) continue;
    const expected = expectedSpecular(truth, normal, towardViewer(view, basis, pixel), materialIndex[pixel] ?? NO_MATERIAL);
    glossyRgb.forEach((value, channel) => {
      const measured = value - (matte.rgb[offset + channel] ?? 0);
      if (Math.abs(measured - expected) > SPECULAR_TOLERANCE) assert.fail(`${truth.id} の画素 ${String(pixel)}: 照り返し ${String(measured)}、式 ${expected.toFixed(2)}`);
    });
    compared += 1;
    if (expected >= VISIBLE_SPECULAR) highlighted += 1;
  }
  return { compared, highlighted };
};

describe("凹凸と光沢を、描いた絵の画素で確かめる（Issue #59）", () => {
  it("凹凸: 凹凸のある材料の画素では、面の向きの正解と面の法線のなす角の中央値が 0 度より大きく傾きの正解以下で、凹凸の無い材料では 0 度", () => {
    const checked = truths.map((truth) => checkMaterialTilts(truth));
    const bumpyMaterials = truths.flatMap((truth) => truth.materials.filter((material) => material.bump.kind !== "none"));
    const sum = (key: "bumpy" | "flat"): number => checked.reduce((total, counts) => total + counts[key], 0);
    assert.equal(sum("bumpy"), bumpyMaterials.length, "凹凸のある材料のうち、0 番の向きに写らない物がある");
    assert.ok(sum("flat") > 0, "凹凸の無い材料を 1 つも見ていない");
  });

  it("光沢: 写真の照り返しは、強さと鋭さの正解に、面の向きの正解・光・カメラから試験の中で求めた角を入れた値と、±1 階調で合う", () => {
    const checked = truths.map((truth) => checkSpecular(truth));
    assert.ok(checked.reduce((total, counts) => total + counts.compared, 0) > 0);
    assert.ok(checked.some((counts) => counts.highlighted > 0), "照り返しの写った画素が 1 つも無く、比べた意味が無い");
  });
});
