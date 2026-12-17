// 物差しの確かめに使う偽物（Issue #59）。仕様書 8 章の「単色で塗った偽物」と「画像を箱に貼っただけの偽物」。
// 単色の偽物は、模様のある家具（基本色のばらつきが PATTERN_DELTA_E2000 以上の物）の立体をそのまま使い、
// 全部の材質の基本色を 1 色（表面の面積の重みで平均した色）にし、模様・法線の模様・粗さの模様・光る色を外す。不透明度と両面の設定は元のまま。
// 箱の偽物は、椅子とソファの外接箱 1 つに、元の家具を正面・右・後ろ・左から描いた絵を貼る。上と下は正面の絵の家具の平均の色。
// 貼った絵は光で塗り直さない。偽物は種を持たず、元の家具から作る。元の家具が種から同じに作れるので、偽物も同じに作れる。
import { cameraBasis } from "./furniture-camera.ts";
import { renderFurnitureView, renderMask, silhouetteFromMask, type RenderOptions } from "./furniture-render.ts";
import { SRGB_TO_LINEAR, solidTexture, textureFromImage } from "./furniture-texture.ts";
import type { BuiltFurniture } from "./furniture-generator.ts";
import type { FakeEntry, FurnitureKind, FurnitureRender, FurnitureScene, FurnitureTruth, RenderMaterial, RenderModel, RenderPrimitive, Texture, ViewTruth } from "./furniture-types.ts";
import type { Photo, Vec3 } from "./room-types.ts";

const BOX_SOURCE_KINDS: ReadonlySet<FurnitureKind> = new Set(["chair", "sofa"]);
const RGB = 3;
const XYZ = 3;
const HALF = 0.5;
const CLAMP_TO_EDGE = 33071;
const LINEAR = 9729;
const FRONT_VIEW = 0;
const RIGHT_VIEW = 2;
const BACK_VIEW = 4;
const LEFT_VIEW = 6;
const PASTED_VIEWS = [FRONT_VIEW, RIGHT_VIEW, BACK_VIEW, LEFT_VIEW] as const;

export interface FakeFurniture {
  readonly entry: FakeEntry;
  readonly scene: FurnitureScene;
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

// 元の家具の材質を、面積の重みで平均した粗さと金属らしさ
function meanSurface(truth: FurnitureTruth): { readonly roughness: number; readonly metallic: number } {
  const area = truth.materials.reduce((sum, material) => sum + material.surfaceAreaM2, 0);
  const mean = (pick: (material: FurnitureTruth["materials"][number]) => number): number =>
    truth.materials.reduce((sum, material) => sum + material.surfaceAreaM2 * pick(material), 0) / area;
  return { roughness: mean((material) => material.meanRoughness), metallic: mean((material) => material.meanMetallic) };
}

function solidFake(entry: FakeEntry, source: BuiltFurniture): FakeFurniture {
  const [red, green, blue] = source.truth.baseColorVariation.meanRgb;
  const color = [SRGB_TO_LINEAR[red] ?? 0, SRGB_TO_LINEAR[green] ?? 0, SRGB_TO_LINEAR[blue] ?? 0] as const;
  const { roughness, metallic } = meanSurface(source.truth);
  const materials = source.scene.model.materials.map(
    (material): RenderMaterial => ({
      ...material,
      name: `${material.name}（単色）`,
      baseColorFactor: [color[0], color[1], color[2], material.baseColorFactor[XYZ]],
      baseColor: null,
      metallicFactor: metallic,
      roughnessFactor: roughness,
      metallicRoughness: null,
      occlusion: null,
      normal: null,
      emissive: [0, 0, 0],
      emissiveTexture: null,
    }),
  );
  return { entry, scene: { ...source.scene, model: { ...source.scene.model, materials } } };
}

// ---- 箱の偽物 ----

interface Face {
  readonly normal: Vec3;
  readonly corners: readonly Vec3[];
  readonly viewIndex: number | null;
}

function boxFaces(model: RenderModel): Face[] {
  const { min, max } = model.bounds;
  const corner = (x: number, y: number, z: number): Vec3 => ({ x, y, z });
  return [
    { normal: { x: 0, y: 0, z: 1 }, viewIndex: FRONT_VIEW, corners: [corner(min.x, min.y, max.z), corner(max.x, min.y, max.z), corner(max.x, max.y, max.z), corner(min.x, max.y, max.z)] },
    { normal: { x: 1, y: 0, z: 0 }, viewIndex: RIGHT_VIEW, corners: [corner(max.x, min.y, max.z), corner(max.x, min.y, min.z), corner(max.x, max.y, min.z), corner(max.x, max.y, max.z)] },
    { normal: { x: 0, y: 0, z: -1 }, viewIndex: BACK_VIEW, corners: [corner(max.x, min.y, min.z), corner(min.x, min.y, min.z), corner(min.x, max.y, min.z), corner(max.x, max.y, min.z)] },
    { normal: { x: -1, y: 0, z: 0 }, viewIndex: LEFT_VIEW, corners: [corner(min.x, min.y, min.z), corner(min.x, min.y, max.z), corner(min.x, max.y, max.z), corner(min.x, max.y, min.z)] },
    { normal: { x: 0, y: 1, z: 0 }, viewIndex: null, corners: [corner(min.x, max.y, max.z), corner(max.x, max.y, max.z), corner(max.x, max.y, min.z), corner(min.x, max.y, min.z)] },
    { normal: { x: 0, y: -1, z: 0 }, viewIndex: null, corners: [corner(min.x, min.y, min.z), corner(max.x, min.y, min.z), corner(max.x, min.y, max.z), corner(min.x, min.y, max.z)] },
  ];
}

// 元の家具の 1 方向の写真から、家具の写る範囲（輪郭の外接の長方形）を切り出して模様にする
function pastedTexture(source: BuiltFurniture, view: ViewTruth, photo: Photo): Texture {
  const { left, top, right, bottom } = view.silhouette.boundsPx;
  const widthPx = right - left + 1;
  const heightPx = bottom - top + 1;
  const cropped = new Uint8Array(widthPx * heightPx * RGB);
  for (let row = 0; row < heightPx; row += 1) {
    const from = ((top + row) * photo.widthPx + left) * RGB;
    cropped.set(photo.rgb.subarray(from, from + widthPx * RGB), row * widthPx * RGB);
  }
  return textureFromImage(`${source.truth.id}-${String(view.index)}`, { widthPx, heightPx, channels: RGB, data: cropped }, "srgb");
}

// 正面の絵の、家具の画素の平均の色（線形）
function capColor(source: BuiltFurniture, photo: Photo): readonly [number, number, number] {
  const view = source.truth.views[FRONT_VIEW];
  if (view === undefined) throw new RangeError(`${source.truth.id} に正面の向きが無い`);
  const sums = [0, 0, 0];
  let count = 0;
  for (const [row, start, end] of view.silhouette.runs) {
    for (let column = start; column < end; column += 1) {
      const offset = (row * photo.widthPx + column) * RGB;
      for (let channel = 0; channel < RGB; channel += 1) sums[channel] = (sums[channel] ?? 0) + (SRGB_TO_LINEAR[photo.rgb[offset + channel] ?? 0] ?? 0);
      count += 1;
    }
  }
  return [(sums[0] ?? 0) / count, (sums[1] ?? 0) / count, (sums[2] ?? 0) / count];
}

const UNLIT_BASE: Omit<RenderMaterial, "name" | "baseColor"> = {
  baseColorFactor: [1, 1, 1, 1],
  metallicFactor: 0,
  roughnessFactor: 1,
  metallicRoughness: null,
  occlusion: null,
  normal: null,
  emissive: [0, 0, 0],
  emissiveTexture: null,
  alphaMode: "OPAQUE",
  alphaCutoff: HALF,
  doubleSided: false,
  unlit: true,
};

const SAMPLER = { magFilter: LINEAR, minFilter: LINEAR, wrapS: CLAMP_TO_EDGE, wrapT: CLAMP_TO_EDGE };

// 面 1 枚の三角形 2 つ。UV は、その面を正面から撮ったカメラの右向きに u、上から下へ v
function facePrimitive(face: Face, material: number, rightAxis: Vec3 | null, bounds: RenderModel["bounds"]): RenderPrimitive {
  const positions = new Float32Array(face.corners.flatMap((corner) => [corner.x, corner.y, corner.z]));
  const normals = new Float32Array(face.corners.flatMap(() => [face.normal.x, face.normal.y, face.normal.z]));
  const tangents = new Float32Array(face.corners.flatMap(() => [rightAxis?.x ?? 1, 0, rightAxis?.z ?? 0, 1]));
  const { min, max } = bounds;
  const center = { x: (min.x + max.x) * HALF, z: (min.z + max.z) * HALF };
  const faceWidth = rightAxis === null ? 1 : Math.abs(rightAxis.x) * (max.x - min.x) + Math.abs(rightAxis.z) * (max.z - min.z);
  const texcoords = new Float32Array(
    face.corners.flatMap((corner) =>
      rightAxis === null
        ? [HALF, HALF]
        : [((corner.x - center.x) * rightAxis.x + (corner.z - center.z) * rightAxis.z) / faceWidth + HALF, (max.y - corner.y) / (max.y - min.y)],
    ),
  );
  // 外から見て反時計回りになるように、三角形の頂点の順を面の向きで決める
  const [a, b, c] = face.corners;
  const cross = a === undefined || b === undefined || c === undefined ? 0 : ((b.y - a.y) * (c.z - a.z) - (b.z - a.z) * (c.y - a.y)) * face.normal.x + ((b.z - a.z) * (c.x - a.x) - (b.x - a.x) * (c.z - a.z)) * face.normal.y + ((b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x)) * face.normal.z;
  const indices = cross > 0 ? Uint32Array.from([0, 1, 2, 0, 2, 3]) : Uint32Array.from([0, 2, 1, 0, 3, 2]);
  return { name: `box-face-${String(material)}`, positions, normals, tangents, texcoords0: texcoords, texcoords1: null, indices, material };
}

function imageBoxFake(entry: FakeEntry, source: BuiltFurniture): FakeFurniture {
  const { model } = source.scene;
  // 貼る 4 方向は 1 回ずつだけ描く。上と下の色も、正面の絵から取る
  const photos = new Map<number, Photo>(PASTED_VIEWS.map((index) => [index, renderFurnitureView(source.scene, index).photo]));
  const front = photos.get(FRONT_VIEW);
  if (front === undefined) throw new RangeError(`${source.truth.id} の正面を描いていない`);
  const cap = solidTexture(`${source.truth.id}-cap`, capColor(source, front));
  const materials: RenderMaterial[] = [];
  const primitives = boxFaces(model).map((face, index) => {
    const view = face.viewIndex === null ? undefined : source.truth.views[face.viewIndex];
    const photo = view === undefined ? undefined : photos.get(view.index);
    const texture = view === undefined || photo === undefined ? cap : pastedTexture(source, view, photo);
    materials.push({ ...UNLIT_BASE, name: `貼った絵 ${String(index)}`, baseColor: { texture, texCoord: 0, sampler: SAMPLER, transform: null } });
    return facePrimitive(face, index, view === undefined ? null : cameraBasis(view.camera).right, model.bounds);
  });
  const boxModel: RenderModel = { primitives, materials, bounds: model.bounds };
  const views = source.scene.views.map((view) => {
    const mask = renderMask({ model: boxModel }, view.camera);
    return { index: view.index, camera: view.camera, silhouette: silhouetteFromMask(mask, view.camera.imageWidthPx, view.camera.imageHeightPx) };
  });
  return { entry, scene: { ...source.scene, model: boxModel, views } };
}

export function buildFakeFurniture(entry: FakeEntry, source: BuiltFurniture): FakeFurniture {
  if (entry.sourceId !== source.truth.id) throw new Error(`偽物 ${entry.id} の元は ${entry.sourceId} で、${source.truth.id} ではない`);
  return entry.fakeKind === "solid-color" ? solidFake(entry, source) : imageBoxFake(entry, source);
}

export function renderFakeView(fake: FakeFurniture, viewIndex: number, options: RenderOptions = {}): FurnitureRender {
  return renderFurnitureView(fake.scene, viewIndex, options);
}
