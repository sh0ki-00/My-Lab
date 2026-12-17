// 読んだ立体（Cc0Model）と復号した模様から、描く層の形（RenderModel）を作る（Issue #59）。
// 接線の無い三角形には UV から接線を作り、模様は色と値に分けて線形の値に直す。
// Poly Haven の arm の模様（赤が遮蔽・緑が粗さ・青が金属）は、glTF では粗さと金属にだけ結ばれているので、赤を遮蔽として結び直す。
// 赤が空の立体（目録の shape.armOcclusion が false）では結ばない。結ぶと環境光がほぼ 0 になり、光の当たらない側が真っ黒になる。
import type { DecodedImage } from "./cc0/jpeg.ts";
import type { GltfMaterial, TextureRef } from "./cc0/gltf.ts";
import { computeTangents, type Cc0Model, type WorldPrimitive } from "./cc0/model.ts";
import { textureFromImage, type ColorSpace } from "./furniture-texture.ts";
import type { RenderMaterial, RenderModel, RenderPrimitive, Texture, TextureBinding } from "./furniture-types.ts";

// 模様の uri から復号した絵を返す関数。ファイルを読むのは呼ぶ側（scripts/）の仕事
export type ImageSource = (uri: string) => DecodedImage;

const ARM_MARK = "_arm_";
const XYZ = 3;
const XYZW = 4;

// glTF の決まりの、材質の無い三角形に使う材質（白・金属 1・粗さ 1）
const DEFAULT_MATERIAL: RenderMaterial = {
  name: "default",
  baseColorFactor: [1, 1, 1, 1],
  baseColor: null,
  metallicFactor: 1,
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

// 初めて引かれたときに復号する模様。輪郭や部品の正解だけを作るときは、法線の模様などを復号しない
class LazyTexture implements Texture {
  readonly name: string;
  readonly #make: () => Texture;
  #made: Texture | null = null;
  constructor(name: string, make: () => Texture) {
    this.name = name;
    this.#make = make;
  }

  #ready(): Texture {
    this.#made ??= this.#make();
    return this.#made;
  }

  get channels(): Texture["channels"] {
    return this.#ready().channels;
  }

  get levels(): Texture["levels"] {
    return this.#ready().levels;
  }
}

class TextureCache {
  private readonly made = new Map<string, Texture>();
  private readonly source: ImageSource;
  constructor(source: ImageSource) {
    this.source = source;
  }

  get(uri: string, space: ColorSpace): Texture {
    const key = `${space}:${uri}`;
    const found = this.made.get(key);
    if (found !== undefined) return found;
    const texture = new LazyTexture(uri, () => textureFromImage(uri, this.source(uri), space));
    this.made.set(key, texture);
    return texture;
  }
}

function bind(cache: TextureCache, ref: TextureRef | null, space: ColorSpace): TextureBinding | null {
  if (ref === null || ref.imageUri === null) return null;
  return { texture: cache.get(ref.imageUri, space), texCoord: ref.transform?.texCoord ?? ref.texCoord, sampler: ref.sampler, transform: ref.transform };
}

function renderMaterial(material: GltfMaterial, cache: TextureCache, armOcclusion: boolean): RenderMaterial {
  const metallicRoughness = bind(cache, material.metallicRoughnessTexture, "linear");
  const normal = bind(cache, material.normalTexture, "linear");
  const explicitOcclusion = bind(cache, material.occlusionTexture, "linear");
  const armUri = material.metallicRoughnessTexture?.imageUri ?? "";
  const occlusion =
    explicitOcclusion !== null
      ? { ...explicitOcclusion, strength: material.occlusionTexture?.strength ?? 1 }
      : armOcclusion && metallicRoughness !== null && armUri.includes(ARM_MARK)
        ? { ...metallicRoughness, strength: 1 }
        : null;
  const [er, eg, eb] = material.emissiveFactor;
  const strength = material.emissiveStrength;
  return {
    name: material.name,
    baseColorFactor: material.baseColorFactor,
    baseColor: bind(cache, material.baseColorTexture, "srgb"),
    metallicFactor: material.metallicFactor,
    roughnessFactor: material.roughnessFactor,
    metallicRoughness,
    occlusion,
    normal: normal === null ? null : { ...normal, scale: material.normalTexture?.scale ?? 1 },
    emissive: [er * strength, eg * strength, eb * strength],
    emissiveTexture: bind(cache, material.emissiveTexture, "srgb"),
    alphaMode: material.alphaMode,
    alphaCutoff: material.alphaCutoff,
    doubleSided: material.doubleSided,
    unlit: false,
  };
}

// 法線の無い三角形には、面の向きを面積の重みで頂点に足した法線を作る
function vertexNormals(primitive: WorldPrimitive): Float32Array {
  if (primitive.normals !== null) return primitive.normals;
  const { positions, indices } = primitive;
  const sums = new Float64Array(positions.length);
  for (let at = 0; at < indices.length; at += XYZ) {
    const a = (indices[at] ?? 0) * XYZ;
    const b = (indices[at + 1] ?? 0) * XYZ;
    const c = (indices[at + 2] ?? 0) * XYZ;
    const e1 = [0, 1, 2].map((k) => (positions[b + k] ?? 0) - (positions[a + k] ?? 0));
    const e2 = [0, 1, 2].map((k) => (positions[c + k] ?? 0) - (positions[a + k] ?? 0));
    const n = [
      (e1[1] ?? 0) * (e2[2] ?? 0) - (e1[2] ?? 0) * (e2[1] ?? 0),
      (e1[2] ?? 0) * (e2[0] ?? 0) - (e1[0] ?? 0) * (e2[2] ?? 0),
      (e1[0] ?? 0) * (e2[1] ?? 0) - (e1[1] ?? 0) * (e2[0] ?? 0),
    ];
    for (const vertex of [a, b, c]) for (let k = 0; k < XYZ; k += 1) sums[vertex + k] = (sums[vertex + k] ?? 0) + (n[k] ?? 0);
  }
  const out = new Float32Array(positions.length);
  for (let at = 0; at < out.length; at += XYZ) {
    const length = Math.hypot(sums[at] ?? 0, sums[at + 1] ?? 0, sums[at + 2] ?? 0);
    const scale = length > 0 ? 1 / length : 0;
    out[at] = (sums[at] ?? 0) * scale;
    out[at + 1] = (sums[at + 1] ?? 0) * scale;
    out[at + 2] = (sums[at + 2] ?? 0) * scale;
  }
  return out;
}

// UV の無い三角形の接線。法線に直交する向きを 1 つ決める（法線の模様を貼らないので、向きは何でもよい）
function arbitraryTangents(normals: Float32Array): Float32Array {
  const count = normals.length / XYZ;
  const out = new Float32Array(count * XYZW);
  for (let v = 0; v < count; v += 1) {
    const ny = normals[v * XYZ + 1] ?? 0;
    const nz = normals[v * XYZ + 2] ?? 0;
    const nx = normals[v * XYZ] ?? 0;
    // (1, 0, 0) から法線の成分を引いて長さ 1 にする。法線が X に近ければ (0, 0, 1) を使う
    const useZ = Math.abs(nx) > Math.abs(nz);
    const base = useZ ? [0, 0, 1] : [1, 0, 0];
    const along = (base[0] ?? 0) * nx + (base[2] ?? 0) * nz;
    const tx = (base[0] ?? 0) - nx * along;
    const ty = -ny * along;
    const tz = (base[2] ?? 0) - nz * along;
    const length = Math.hypot(tx, ty, tz);
    out[v * XYZW] = tx / length;
    out[v * XYZW + 1] = ty / length;
    out[v * XYZW + 2] = tz / length;
    out[v * XYZW + XYZ] = 1;
  }
  return out;
}

function renderPrimitive(primitive: WorldPrimitive, materialIndex: number): RenderPrimitive {
  const normals = vertexNormals(primitive);
  const withNormals = { ...primitive, normals };
  const tangents = primitive.tangents ?? (primitive.texcoords0 === null ? arbitraryTangents(normals) : computeTangents(withNormals));
  return {
    name: `${primitive.nodeName}/${primitive.meshName}`,
    positions: primitive.positions,
    normals,
    tangents,
    texcoords0: primitive.texcoords0,
    texcoords1: primitive.texcoords1,
    indices: primitive.indices,
    material: materialIndex,
  };
}

export function prepareRenderModel(model: Cc0Model, images: ImageSource): RenderModel {
  const cache = new TextureCache(images);
  const materials = model.materials.map((material) => renderMaterial(material, cache, model.armOcclusion));
  const needsDefault = model.primitives.some((primitive) => primitive.material === null);
  const defaultIndex = materials.length;
  const primitives = model.primitives.map((primitive) => renderPrimitive(primitive, primitive.material ?? defaultIndex));
  return { primitives, materials: needsDefault ? [...materials, DEFAULT_MATERIAL] : materials, bounds: model.bounds };
}

// 描く層の形の、三角形の数と模様の数
export function countTriangles(model: RenderModel): number {
  return model.primitives.reduce((sum, primitive) => sum + primitive.indices.length / XYZ, 0);
}

export function countTextures(model: RenderModel): number {
  const textures = new Set<Texture>();
  for (const material of model.materials) {
    for (const binding of [material.baseColor, material.metallicRoughness, material.occlusion, material.normal, material.emissiveTexture]) {
      if (binding !== null) textures.add(binding.texture);
    }
  }
  return textures.size;
}
