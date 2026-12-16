// 物差しの確かめに使う偽物（Issue #59）。仕様書 8 章の「単色で塗った偽物」と「画像を箱に貼っただけの偽物」。
// 単色の偽物は、模様のある家具の形をそのまま使い、全部の面を 1 色（元の色の面積の重みつき平均）で塗る。模様と凹凸を消す。
// 箱の偽物は、椅子とソファの外形の箱 1 つに、元の家具を正面・右・後ろ・左から描いた絵を貼る。貼った絵は光で塗り直さない。
// 偽物は種を持たず、元の家具の正解から作る。元の家具が種から同じに作れるので、偽物も同じに作れる。
import { cameraBasis } from "./furniture-camera.ts";
import { glossSpec, NO_BUMP, NO_PATTERN } from "./furniture-materials.ts";
import { renderFurnitureView, renderMask, silhouetteFromMask, type PastedFaces, type PastedTexture, type RenderOptions } from "./furniture-render.ts";
import { box, span } from "./furniture-shape-kit.ts";
import type { FakeEntry, FurnitureBox, FurnitureKind, FurnitureMaterial, FurnitureRender, FurnitureScene, FurnitureTruth } from "./furniture-types.ts";
import type { Rgb } from "./render-photo.ts";

const BOX_SOURCE_KINDS: ReadonlySet<FurnitureKind> = new Set(["chair", "sofa"]);
const RGB_CHANNELS = 3;
// 貼る面と、その面を正面から撮った向きの番号。面の番号は -X, +X, -Y, +Y, -Z, +Z の順に 0〜5
const FACE_MINUS_X = 0;
const FACE_PLUS_X = 1;
const FACE_MINUS_Z = 4;
const FACE_PLUS_Z = 5;
const FRONT_VIEW = 0;
const RIGHT_VIEW = 2;
const BACK_VIEW = 4;
const LEFT_VIEW = 6;
const PASTED_SIDES: readonly (readonly [face: number, viewIndex: number])[] = [
  [FACE_PLUS_Z, FRONT_VIEW],
  [FACE_PLUS_X, RIGHT_VIEW],
  [FACE_MINUS_Z, BACK_VIEW],
  [FACE_MINUS_X, LEFT_VIEW],
];
// 箱の面は、向かい合う 2 枚ずつの 3 組
const FACES_PER_PAIR = 2;

export interface FakeFurniture {
  readonly entry: FakeEntry;
  readonly scene: FurnitureScene;
  readonly pasted: PastedFaces | null;
}

export function listFurnitureFakes(truths: readonly FurnitureTruth[]): FakeEntry[] {
  const solid = truths
    .filter((truth) => truth.hasPattern)
    .map((truth): FakeEntry => ({ id: `${truth.id}-solid`, fakeKind: "solid-color", sourceId: truth.id }));
  const boxes = truths
    .filter((truth) => BOX_SOURCE_KINDS.has(truth.kind))
    .map((truth): FakeEntry => ({ id: `${truth.id}-box`, fakeKind: "image-box", sourceId: truth.id }));
  return [...solid, ...boxes];
}

const surfaceArea = (one: FurnitureBox): number => {
  const width = one.max.x - one.min.x;
  const height = one.max.y - one.min.y;
  const depth = one.max.z - one.min.z;
  return FACES_PER_PAIR * (width * height + width * depth + height * depth);
};

// 元の家具の材料を、箱の表面積の重みで平均した 1 つの材料。模様と凹凸は無い
function averagedMaterial(source: FurnitureTruth): FurnitureMaterial {
  let total = 0;
  const sums = { red: 0, green: 0, blue: 0, specular: 0, shininess: 0 };
  for (const one of source.boxes) {
    const material = source.materials[one.material];
    if (material === undefined) continue;
    const weight = surfaceArea(one);
    total += weight;
    const [red, green, blue] = material.baseRgb;
    sums.red += weight * red;
    sums.green += weight * green;
    sums.blue += weight * blue;
    sums.specular += weight * material.gloss.specular;
    sums.shininess += weight * material.gloss.shininess;
  }
  const rgb: Rgb = [Math.round(sums.red / total), Math.round(sums.green / total), Math.round(sums.blue / total)];
  return { name: "単色", baseRgb: rgb, pattern: NO_PATTERN, bump: NO_BUMP, gloss: glossSpec(sums.specular / total, sums.shininess / total) };
}

function solidFake(entry: FakeEntry, source: FurnitureTruth): FakeFurniture {
  const boxes = source.boxes.map((one) => ({ ...one, material: 0 }));
  return { entry, scene: { ...sceneOf(source), boxes, materials: [averagedMaterial(source)] }, pasted: null };
}

const sceneOf = (source: FurnitureTruth): FurnitureScene => ({
  boxes: source.boxes,
  materials: source.materials,
  lights: source.lights,
  backdrop: source.backdrop,
  views: source.views,
});

// 元の家具の 1 方向の写真から、家具の写る範囲を切り出して貼る絵にする
function pastedTexture(source: FurnitureTruth, viewIndex: number): PastedTexture {
  const view = source.views[viewIndex];
  if (view === undefined) throw new RangeError(`${source.id} に ${String(viewIndex)} 番の向きが無い`);
  const { photo } = renderFurnitureView(source, viewIndex);
  return { photo, cropPx: view.silhouette.boundsPx, rightAxis: cameraBasis(view.camera).right };
}

// 上と下の面は、正面の絵の家具の画素の平均の色で塗る
function capColor(texture: PastedTexture, source: FurnitureTruth): Rgb {
  const view = source.views[0];
  if (view === undefined) throw new RangeError(`${source.id} に向きが無い`);
  const sums = [0, 0, 0];
  let count = 0;
  for (const [row, start, end] of view.silhouette.runs) {
    for (let column = start; column < end; column += 1) {
      const offset = (row * texture.photo.widthPx + column) * RGB_CHANNELS;
      sums.forEach((_, channel) => {
        sums[channel] = (sums[channel] ?? 0) + (texture.photo.rgb[offset + channel] ?? 0);
      });
      count += 1;
    }
  }
  const [red = 0, green = 0, blue = 0] = sums.map((sum) => Math.round(sum / count));
  return [red, green, blue];
}

function imageBoxFake(entry: FakeEntry, source: FurnitureTruth): FakeFurniture {
  const xs = source.boxes.flatMap((one) => [one.min.x, one.max.x]);
  const ys = source.boxes.flatMap((one) => [one.min.y, one.max.y]);
  const zs = source.boxes.flatMap((one) => [one.min.z, one.max.z]);
  const outer = box("base", 0, span(Math.min(...xs), Math.max(...xs)), span(Math.min(...ys), Math.max(...ys)), span(Math.min(...zs), Math.max(...zs)));
  const sides = new Map(PASTED_SIDES.map(([face, viewIndex]) => [face, pastedTexture(source, viewIndex)]));
  const front = sides.get(PASTED_SIDES[0]?.[0] ?? 0);
  if (front === undefined) throw new Error("正面の絵が無い");
  const pasted: PastedFaces = { sides, capRgb: capColor(front, source) };
  const base = { ...sceneOf(source), boxes: [outer], materials: [averagedMaterial(source)] };
  const views = source.views.map((view) => {
    const mask = renderMask({ ...base, views: [] }, view.camera);
    return { index: view.index, camera: view.camera, silhouette: silhouetteFromMask(mask, view.camera.imageWidthPx, view.camera.imageHeightPx) };
  });
  return { entry, scene: { ...base, views }, pasted };
}

export function buildFakeFurniture(entry: FakeEntry, source: FurnitureTruth): FakeFurniture {
  if (entry.sourceId !== source.id) throw new Error(`偽物 ${entry.id} の元は ${entry.sourceId} で、${source.id} ではない`);
  return entry.fakeKind === "solid-color" ? solidFake(entry, source) : imageBoxFake(entry, source);
}

export function renderFakeView(fake: FakeFurniture, viewIndex: number, options: Omit<RenderOptions, "pasted"> = {}): FurnitureRender {
  return renderFurnitureView(fake.scene, viewIndex, fake.pasted === null ? options : { ...options, pasted: fake.pasted });
}
