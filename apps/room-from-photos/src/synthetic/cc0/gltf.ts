// glTF 2.0（.gltf と .bin）の読み込みを自作する（Issue #59）。three の読み込みは使わない。
// 読む物: アクセサ（POSITION・NORMAL・TEXCOORD_0・TANGENT・indices、byteStride、componentType、normalized）、
// ノードの木と変換（matrix と TRS）、メッシュのプリミティブ（三角形だけ）、材質、テクスチャから画像ファイルへの対応、KHR_texture_transform。
// 扱わない物（分かる誤りで止める）: skin（骨入り）、morph target、sparse のアクセサ、三角形でないプリミティブ、.glb、data: の URI。
// 座標は glTF のまま（Y が上、単位 m、正面が +Z）。家具の座標への移し方は model.ts にある。
import { isFields, isFiniteNumber, type Fields } from "../../shared/narrow.ts";

// 4×4 の行列。glTF と同じ列優先（m[列 * 4 + 行]）
export type Mat4 = readonly number[];
export type Vec3Tuple = readonly [number, number, number];
export type Vec4Tuple = readonly [number, number, number, number];

export interface TextureTransform {
  readonly offset: readonly [number, number];
  readonly rotation: number;
  readonly scale: readonly [number, number];
  // 拡張が texCoord を上書きしたときだけ数
  readonly texCoord: number | null;
}

// glTF のサンプラーの値（9728 NEAREST、9729 LINEAR、10497 REPEAT、33071 CLAMP_TO_EDGE、33648 MIRRORED_REPEAT）
export interface TextureSampler {
  readonly magFilter: number | null;
  readonly minFilter: number | null;
  readonly wrapS: number;
  readonly wrapT: number;
}

export interface TextureRef {
  readonly texture: number;
  // 画像の番号（images の添え字）と、.gltf からの相対の URI（uri の無い画像は null）
  readonly image: number;
  readonly imageUri: string | null;
  readonly texCoord: number;
  readonly sampler: TextureSampler;
  readonly transform: TextureTransform | null;
}

export type AlphaMode = "OPAQUE" | "MASK" | "BLEND";

export interface GltfMaterial {
  readonly name: string;
  readonly baseColorFactor: Vec4Tuple;
  readonly baseColorTexture: TextureRef | null;
  readonly metallicFactor: number;
  readonly roughnessFactor: number;
  // 緑が粗さ、青が金属らしさ（glTF の決まり）
  readonly metallicRoughnessTexture: TextureRef | null;
  readonly normalTexture: (TextureRef & { readonly scale: number }) | null;
  // 赤が遮蔽
  readonly occlusionTexture: (TextureRef & { readonly strength: number }) | null;
  readonly emissiveFactor: Vec3Tuple;
  readonly emissiveTexture: TextureRef | null;
  // KHR_materials_emissive_strength の倍率。拡張が無ければ 1
  readonly emissiveStrength: number;
  readonly alphaMode: AlphaMode;
  readonly alphaCutoff: number;
  readonly doubleSided: boolean;
}

export interface GltfImage {
  readonly name: string;
  readonly uri: string | null;
  readonly mimeType: string | null;
  // bufferView に埋め込んだ画像の中身。uri の画像は null
  readonly bytes: Uint8Array | null;
}

// プリミティブ 1 つ。頂点の属性は 1 頂点ずつ詰めた Float32Array（POSITION は 3 個、TEXCOORD は 2 個、TANGENT は 4 個）
export interface GltfPrimitive {
  readonly positions: Float32Array;
  readonly normals: Float32Array | null;
  readonly texcoords0: Float32Array | null;
  readonly texcoords1: Float32Array | null;
  readonly tangents: Float32Array | null;
  // 三角形の頂点の番号。3 個で 1 つの三角形
  readonly indices: Uint32Array;
  readonly material: number | null;
}

export interface GltfMesh {
  readonly name: string;
  readonly primitives: readonly GltfPrimitive[];
}

export interface GltfNode {
  readonly name: string;
  readonly mesh: number | null;
  readonly children: readonly number[];
  readonly localMatrix: Mat4;
}

export interface GltfModel {
  readonly nodes: readonly GltfNode[];
  readonly meshes: readonly GltfMesh[];
  readonly materials: readonly GltfMaterial[];
  readonly images: readonly GltfImage[];
  // 描く木の根（scene の nodes）
  readonly rootNodes: readonly number[];
  readonly extensionsUsed: readonly string[];
}

// 外から渡す、URI から中身を返す関数。.bin と、埋め込みでない画像の読み込みに使う
export type ResolveUri = (uri: string) => Uint8Array;

export class GltfError extends Error {
  override readonly name = "GltfError";
}

const fail = (message: string): never => {
  throw new GltfError(message);
};

const IDENTITY: Mat4 = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1];
const TRIANGLES = 4;
const ELEMENT_ARRAY_BUFFER = 34963;
const ARRAY_BUFFER = 34962;
const SUPPORTED_EXTENSIONS = ["KHR_texture_transform", "KHR_materials_emissive_strength", "KHR_materials_specular", "KHR_materials_ior"];
const REPEAT = 10497;

const COMPONENT_BYTES: Readonly<Record<number, number>> = { 5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4 };
const TYPE_COUNT: Readonly<Record<string, number>> = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4, MAT2: 4, MAT3: 9, MAT4: 16 };

function fieldsAt(list: readonly unknown[], index: number, what: string): Fields {
  const value = list[index];
  if (!isFields(value)) return fail(`${what}[${String(index)}] が無い`);
  return value;
}

function arrayOf(fields: Fields, key: string): readonly unknown[] {
  const value = fields[key];
  if (value === undefined) return [];
  if (!Array.isArray(value)) return fail(`${key} は配列で書く`);
  return value;
}

function integer(fields: Fields, key: string, what: string): number {
  const value = fields[key];
  if (!isFiniteNumber(value) || !Number.isInteger(value) || value < 0) return fail(`${what}.${key} は 0 以上の整数で書く`);
  return value;
}

function optionalInteger(fields: Fields, key: string, what: string): number | null {
  return fields[key] === undefined ? null : integer(fields, key, what);
}

function numberOr(fields: Fields, key: string, fallback: number): number {
  const value = fields[key];
  if (value === undefined) return fallback;
  if (!isFiniteNumber(value)) return fail(`${key} は数で書く`);
  return value;
}

function numbersOr(fields: Fields, key: string, fallback: readonly number[]): number[] {
  const value = fields[key];
  if (value === undefined) return [...fallback];
  if (!Array.isArray(value) || value.length !== fallback.length || !value.every(isFiniteNumber)) {
    return fail(`${key} は数 ${String(fallback.length)} 個で書く`);
  }
  return value;
}

const vec2Or = (fields: Fields, key: string, fallback: readonly [number, number]): readonly [number, number] => {
  const [a = 0, b = 0] = numbersOr(fields, key, fallback);
  return [a, b];
};
const vec3Or = (fields: Fields, key: string, fallback: Vec3Tuple): Vec3Tuple => {
  const [a = 0, b = 0, c = 0] = numbersOr(fields, key, fallback);
  return [a, b, c];
};
const vec4Or = (fields: Fields, key: string, fallback: Vec4Tuple): Vec4Tuple => {
  const [a = 0, b = 0, c = 0, d = 0] = numbersOr(fields, key, fallback);
  return [a, b, c, d];
};

function textOr(fields: Fields, key: string, fallback: string): string {
  const value = fields[key];
  return typeof value === "string" ? value : fallback;
}

interface Context {
  readonly json: Fields;
  readonly buffers: readonly Uint8Array[];
}

function loadBuffers(json: Fields, resolveUri: ResolveUri): Uint8Array[] {
  return arrayOf(json, "buffers").map((_, index) => {
    const buffer = fieldsAt(arrayOf(json, "buffers"), index, "buffers");
    const uri = buffer.uri;
    if (typeof uri !== "string") return fail(`buffers[${String(index)}] に uri が無い（.glb は扱わない）`);
    if (uri.startsWith("data:")) return fail(`buffers[${String(index)}] の data: の URI は扱わない`);
    const bytes = resolveUri(uri);
    const byteLength = integer(buffer, "byteLength", `buffers[${String(index)}]`);
    if (bytes.length < byteLength) fail(`buffers[${String(index)}] ${uri} が byteLength ${String(byteLength)} より短い`);
    return bytes;
  });
}

interface ViewSlice {
  readonly bytes: Uint8Array;
  readonly byteStride: number | null;
}

function bufferView(context: Context, index: number): ViewSlice {
  const view = fieldsAt(arrayOf(context.json, "bufferViews"), index, "bufferViews");
  const where = `bufferViews[${String(index)}]`;
  const buffer = context.buffers[integer(view, "buffer", where)] ?? fail(`${where} の buffer が無い`);
  const offset = optionalInteger(view, "byteOffset", where) ?? 0;
  const length = integer(view, "byteLength", where);
  if (offset + length > buffer.length) fail(`${where} が buffer の外に出る`);
  return { bytes: buffer.subarray(offset, offset + length), byteStride: optionalInteger(view, "byteStride", where) };
}

function readComponent(view: DataView, at: number, componentType: number, normalized: boolean): number {
  switch (componentType) {
    case 5126:
      return view.getFloat32(at, true);
    case 5120: {
      const value = view.getInt8(at);
      return normalized ? Math.max(value / 127, -1) : value;
    }
    case 5121: {
      const value = view.getUint8(at);
      return normalized ? value / 255 : value;
    }
    case 5122: {
      const value = view.getInt16(at, true);
      return normalized ? Math.max(value / 32767, -1) : value;
    }
    case 5123: {
      const value = view.getUint16(at, true);
      return normalized ? value / 65535 : value;
    }
    case 5125:
      return view.getUint32(at, true);
    default:
      return fail(`componentType ${String(componentType)} は glTF 2.0 に無い`);
  }
}

// アクセサを読み、要素を詰めた数の並びにする。count 個 × 型の数
function readAccessor(context: Context, index: number): { readonly values: number[]; readonly width: number; readonly count: number } {
  const accessor = fieldsAt(arrayOf(context.json, "accessors"), index, "accessors");
  const where = `accessors[${String(index)}]`;
  if (accessor.sparse !== undefined) fail(`${where} の sparse は扱わない`);
  const componentType = integer(accessor, "componentType", where);
  const componentBytes = COMPONENT_BYTES[componentType] ?? fail(`${where} の componentType ${String(componentType)} は glTF 2.0 に無い`);
  const width = TYPE_COUNT[textOr(accessor, "type", "")] ?? fail(`${where} の type が無いか glTF 2.0 に無い`);
  const count = integer(accessor, "count", where);
  const normalized = accessor.normalized === true;
  const viewIndex = optionalInteger(accessor, "bufferView", where);
  if (viewIndex === null) return { values: new Array<number>(count * width).fill(0), width, count };
  const slice = bufferView(context, viewIndex);
  const elementBytes = componentBytes * width;
  const stride = slice.byteStride ?? elementBytes;
  const offset = optionalInteger(accessor, "byteOffset", where) ?? 0;
  if (count > 0 && offset + stride * (count - 1) + elementBytes > slice.bytes.length) fail(`${where} が bufferView の外に出る`);
  const view = new DataView(slice.bytes.buffer, slice.bytes.byteOffset, slice.bytes.byteLength);
  const values = new Array<number>(count * width);
  for (let element = 0; element < count; element += 1) {
    for (let component = 0; component < width; component += 1) {
      values[element * width + component] = readComponent(view, offset + element * stride + component * componentBytes, componentType, normalized);
    }
  }
  return { values, width, count };
}

function attribute(context: Context, attributes: Fields, name: string, width: number, vertexCount: number | null): Float32Array | null {
  const index = attributes[name];
  if (index === undefined) return null;
  if (!isFiniteNumber(index)) return fail(`属性 ${name} のアクセサの番号が数でない`);
  const read = readAccessor(context, index);
  if (read.width !== width) fail(`属性 ${name} の要素の数 ${String(read.width)} が ${String(width)} でない`);
  if (vertexCount !== null && read.count !== vertexCount) fail(`属性 ${name} の頂点の数 ${String(read.count)} が POSITION の ${String(vertexCount)} と違う`);
  return Float32Array.from(read.values);
}

function readPrimitive(context: Context, value: unknown, where: string): GltfPrimitive {
  if (!isFields(value)) return fail(`${where} がオブジェクトでない`);
  const mode = optionalInteger(value, "mode", where) ?? TRIANGLES;
  if (mode !== TRIANGLES) fail(`${where} の mode ${String(mode)} は扱わない（三角形 4 だけ）`);
  if (value.targets !== undefined) fail(`${where} の morph target は扱わない`);
  const attributes = value.attributes;
  if (!isFields(attributes)) return fail(`${where} に attributes が無い`);
  if (attributes.JOINTS_0 !== undefined || attributes.WEIGHTS_0 !== undefined) fail(`${where} に骨の重み（JOINTS_0・WEIGHTS_0）がある。skin は扱わない`);
  const positions = attribute(context, attributes, "POSITION", 3, null) ?? fail(`${where} に POSITION が無い`);
  const vertexCount = positions.length / 3;
  const indexAccessor = optionalInteger(value, "indices", where);
  const indices =
    indexAccessor === null ? Uint32Array.from({ length: vertexCount }, (_, i) => i) : Uint32Array.from(readAccessor(context, indexAccessor).values);
  if (indices.length % 3 !== 0) fail(`${where} の indices の数 ${String(indices.length)} が 3 の倍数でない`);
  if (indices.some((index) => index >= vertexCount)) fail(`${where} の indices が頂点の数 ${String(vertexCount)} を超える`);
  return {
    positions,
    normals: attribute(context, attributes, "NORMAL", 3, vertexCount),
    texcoords0: attribute(context, attributes, "TEXCOORD_0", 2, vertexCount),
    texcoords1: attribute(context, attributes, "TEXCOORD_1", 2, vertexCount),
    tangents: attribute(context, attributes, "TANGENT", 4, vertexCount),
    indices,
    material: optionalInteger(value, "material", where),
  };
}

function readSampler(json: Fields, index: number | null): TextureSampler {
  if (index === null) return { magFilter: null, minFilter: null, wrapS: REPEAT, wrapT: REPEAT };
  const sampler = fieldsAt(arrayOf(json, "samplers"), index, "samplers");
  const where = `samplers[${String(index)}]`;
  return {
    magFilter: optionalInteger(sampler, "magFilter", where),
    minFilter: optionalInteger(sampler, "minFilter", where),
    wrapS: optionalInteger(sampler, "wrapS", where) ?? REPEAT,
    wrapT: optionalInteger(sampler, "wrapT", where) ?? REPEAT,
  };
}

function readTransform(textureInfo: Fields): TextureTransform | null {
  const extensions = textureInfo.extensions;
  if (!isFields(extensions)) return null;
  const transform = extensions.KHR_texture_transform;
  if (!isFields(transform)) return null;
  return {
    offset: vec2Or(transform, "offset", [0, 0]),
    rotation: numberOr(transform, "rotation", 0),
    scale: vec2Or(transform, "scale", [1, 1]),
    texCoord: optionalInteger(transform, "texCoord", "KHR_texture_transform"),
  };
}

function readTextureRef(json: Fields, value: unknown, where: string): TextureRef | null {
  if (value === undefined) return null;
  if (!isFields(value)) return fail(`${where} がオブジェクトでない`);
  const textureIndex = integer(value, "index", where);
  const texture = fieldsAt(arrayOf(json, "textures"), textureIndex, "textures");
  const image = integer(texture, "source", `textures[${String(textureIndex)}]`);
  const imageFields = fieldsAt(arrayOf(json, "images"), image, "images");
  return {
    texture: textureIndex,
    image,
    imageUri: typeof imageFields.uri === "string" ? imageFields.uri : null,
    texCoord: optionalInteger(value, "texCoord", where) ?? 0,
    sampler: readSampler(json, optionalInteger(texture, "sampler", `textures[${String(textureIndex)}]`)),
    transform: readTransform(value),
  };
}

function emissiveStrengthOf(material: Fields): number {
  const extensions = material.extensions;
  if (!isFields(extensions) || !isFields(extensions.KHR_materials_emissive_strength)) return 1;
  return numberOr(extensions.KHR_materials_emissive_strength, "emissiveStrength", 1);
}

function readMaterial(json: Fields, value: unknown, index: number): GltfMaterial {
  const where = `materials[${String(index)}]`;
  if (!isFields(value)) return fail(`${where} がオブジェクトでない`);
  const pbr = isFields(value.pbrMetallicRoughness) ? value.pbrMetallicRoughness : {};
  const normal = isFields(value.normalTexture) ? value.normalTexture : undefined;
  const occlusion = isFields(value.occlusionTexture) ? value.occlusionTexture : undefined;
  const normalRef = readTextureRef(json, normal, `${where}.normalTexture`);
  const occlusionRef = readTextureRef(json, occlusion, `${where}.occlusionTexture`);
  const alphaMode = textOr(value, "alphaMode", "OPAQUE");
  if (alphaMode !== "OPAQUE" && alphaMode !== "MASK" && alphaMode !== "BLEND") return fail(`${where}.alphaMode ${alphaMode} は glTF 2.0 に無い`);
  return {
    name: textOr(value, "name", `material-${String(index)}`),
    baseColorFactor: vec4Or(pbr, "baseColorFactor", [1, 1, 1, 1]),
    baseColorTexture: readTextureRef(json, pbr.baseColorTexture, `${where}.baseColorTexture`),
    metallicFactor: numberOr(pbr, "metallicFactor", 1),
    roughnessFactor: numberOr(pbr, "roughnessFactor", 1),
    metallicRoughnessTexture: readTextureRef(json, pbr.metallicRoughnessTexture, `${where}.metallicRoughnessTexture`),
    normalTexture: normalRef === null || normal === undefined ? null : { ...normalRef, scale: numberOr(normal, "scale", 1) },
    occlusionTexture: occlusionRef === null || occlusion === undefined ? null : { ...occlusionRef, strength: numberOr(occlusion, "strength", 1) },
    emissiveFactor: vec3Or(value, "emissiveFactor", [0, 0, 0]),
    emissiveTexture: readTextureRef(json, value.emissiveTexture, `${where}.emissiveTexture`),
    emissiveStrength: emissiveStrengthOf(value),
    alphaMode,
    alphaCutoff: numberOr(value, "alphaCutoff", 0.5),
    doubleSided: value.doubleSided === true,
  };
}

function readImage(context: Context, value: unknown, index: number): GltfImage {
  const where = `images[${String(index)}]`;
  if (!isFields(value)) return fail(`${where} がオブジェクトでない`);
  const uri = typeof value.uri === "string" ? value.uri : null;
  if (uri?.startsWith("data:") === true) fail(`${where} の data: の URI は扱わない`);
  const viewIndex = optionalInteger(value, "bufferView", where);
  if (uri === null && viewIndex === null) fail(`${where} に uri も bufferView も無い`);
  return {
    name: textOr(value, "name", uri ?? `image-${String(index)}`),
    uri,
    mimeType: typeof value.mimeType === "string" ? value.mimeType : null,
    bytes: viewIndex === null ? null : bufferView(context, viewIndex).bytes,
  };
}

// 4×4 の積 a × b（列優先）
export function multiply(a: Mat4, b: Mat4): Mat4 {
  const out = new Array<number>(16).fill(0);
  for (let column = 0; column < 4; column += 1) {
    for (let row = 0; row < 4; row += 1) {
      let sum = 0;
      for (let k = 0; k < 4; k += 1) sum += (a[k * 4 + row] ?? 0) * (b[column * 4 + k] ?? 0);
      out[column * 4 + row] = sum;
    }
  }
  return out;
}

// 移動・回転（四元数 x, y, z, w）・拡大から、T × R × S の行列を作る
function composeTrs(translation: Vec3Tuple, rotation: Vec4Tuple, scale: Vec3Tuple): Mat4 {
  const [x, y, z, w] = rotation;
  const [sx, sy, sz] = scale;
  return [
    (1 - 2 * (y * y + z * z)) * sx,
    2 * (x * y + z * w) * sx,
    2 * (x * z - y * w) * sx,
    0,
    2 * (x * y - z * w) * sy,
    (1 - 2 * (x * x + z * z)) * sy,
    2 * (y * z + x * w) * sy,
    0,
    2 * (x * z + y * w) * sz,
    2 * (y * z - x * w) * sz,
    (1 - 2 * (x * x + y * y)) * sz,
    0,
    translation[0],
    translation[1],
    translation[2],
    1,
  ];
}

function readNode(value: unknown, index: number): GltfNode {
  const where = `nodes[${String(index)}]`;
  if (!isFields(value)) return fail(`${where} がオブジェクトでない`);
  if (value.skin !== undefined) fail(`${where} に skin がある。骨入りの立体は扱わない`);
  if (value.weights !== undefined) fail(`${where} に morph の weights がある。扱わない`);
  const hasTrs = value.translation !== undefined || value.rotation !== undefined || value.scale !== undefined;
  if (value.matrix !== undefined && hasTrs) fail(`${where} に matrix と TRS が両方ある`);
  const localMatrix =
    value.matrix === undefined
      ? composeTrs(vec3Or(value, "translation", [0, 0, 0]), vec4Or(value, "rotation", [0, 0, 0, 1]), vec3Or(value, "scale", [1, 1, 1]))
      : numbersOr(value, "matrix", IDENTITY);
  const children = arrayOf(value, "children").map((child) => (isFiniteNumber(child) && Number.isInteger(child) && child >= 0 ? child : fail(`${where}.children に番号でない値`)));
  return { name: textOr(value, "name", `node-${String(index)}`), mesh: optionalInteger(value, "mesh", where), children, localMatrix };
}

function rootNodes(json: Fields, nodes: readonly GltfNode[]): number[] {
  const scenes = arrayOf(json, "scenes");
  if (scenes.length > 0) {
    const sceneIndex = optionalInteger(json, "scene", "glTF") ?? 0;
    const scene = fieldsAt(scenes, sceneIndex, "scenes");
    return arrayOf(scene, "nodes").map((node) => (isFiniteNumber(node) ? node : fail("scenes の nodes に番号でない値")));
  }
  // scene の無い glTF は、どのノードの子でもないノードを根にする
  const children = new Set(nodes.flatMap((node) => node.children));
  return nodes.map((_, index) => index).filter((index) => !children.has(index));
}

export function parseGltf(value: unknown, resolveUri: ResolveUri): GltfModel {
  if (!isFields(value)) return fail("glTF は JSON のオブジェクトで書く");
  const asset = value.asset;
  if (!isFields(asset) || typeof asset.version !== "string" || !asset.version.startsWith("2.")) fail("glTF の版が 2.x でない");
  if (arrayOf(value, "skins").length > 0) fail("skins がある。骨入りの立体は扱わない");
  const required = arrayOf(value, "extensionsRequired").map(String);
  const unknown = required.filter((name) => !SUPPORTED_EXTENSIONS.includes(name));
  if (unknown.length > 0) fail(`扱えない必須の拡張がある: ${unknown.join("、")}`);
  const context: Context = { json: value, buffers: loadBuffers(value, resolveUri) };
  // indices の bufferView に target が書いてあれば、それは ELEMENT_ARRAY_BUFFER であるべき（検めるだけ）
  for (const [index, view] of arrayOf(value, "bufferViews").entries()) {
    if (isFields(view) && view.target !== undefined && view.target !== ELEMENT_ARRAY_BUFFER && view.target !== ARRAY_BUFFER) {
      fail(`bufferViews[${String(index)}].target ${JSON.stringify(view.target)} は glTF 2.0 に無い`);
    }
  }
  const nodes = arrayOf(value, "nodes").map(readNode);
  const meshes = arrayOf(value, "meshes").map((mesh, index): GltfMesh => {
    const where = `meshes[${String(index)}]`;
    if (!isFields(mesh)) return fail(`${where} がオブジェクトでない`);
    return {
      name: textOr(mesh, "name", `mesh-${String(index)}`),
      primitives: arrayOf(mesh, "primitives").map((primitive, at) => readPrimitive(context, primitive, `${where}.primitives[${String(at)}]`)),
    };
  });
  return {
    nodes,
    meshes,
    materials: arrayOf(value, "materials").map((material, index) => readMaterial(value, material, index)),
    images: arrayOf(value, "images").map((image, index) => readImage(context, image, index)),
    rootNodes: rootNodes(value, nodes),
    extensionsUsed: arrayOf(value, "extensionsUsed").map(String),
  };
}
