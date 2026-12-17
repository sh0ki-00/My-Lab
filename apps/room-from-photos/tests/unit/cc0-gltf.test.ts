// Issue #59: 自作の glTF の読み込みと、家具の座標への移し方を、試験の中で組んだ小さな glTF で確かめる。置き場が無くても回る。
// 見る物: byteStride で混ぜた頂点、unsigned short の indices、正規化した UV、ノードの木の TRS と matrix、裏返す変換の回り順、
// 材質（係数・テクスチャ・KHR_texture_transform・alphaMode・doubleSided）、扱わない形（skin・sparse・線）の誤り、敷物の板。
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { GltfError, parseGltf } from "../../src/synthetic/cc0/gltf.ts";
import { boundsOf, computeTangents, flattenGltf, toFurnitureFrame, triangleCount } from "../../src/synthetic/cc0/model.ts";
import { buildRugSlab } from "../../src/synthetic/cc0/rug-slab.ts";
import type { Cc0Asset } from "../../src/synthetic/cc0/manifest.ts";

const CLOSE = 1e-6;
const FLOAT = 5126;
const UNSIGNED_BYTE = 5121;
const UNSIGNED_SHORT = 5123;
const SQRT_HALF = Math.SQRT1_2;

// 1 枚の三角形。頂点ごとに POSITION と NORMAL を 24 バイトで混ぜ、UV は正規化した unsigned byte、indices は unsigned short
function buildBuffer(): Uint8Array {
  const interleaved = new Float32Array([0, 0, 0, 0, 0, 1, 1, 0, 0, 0, 0, 1, 0, 1, 0, 0, 0, 1]);
  const uv = Uint8Array.from([0, 0, 255, 0, 0, 255, 0, 0]);
  const indices = new Uint16Array([0, 1, 2, 0]);
  const bytes = new Uint8Array(72 + 8 + 8);
  bytes.set(new Uint8Array(interleaved.buffer), 0);
  bytes.set(uv, 72);
  bytes.set(new Uint8Array(indices.buffer), 80);
  return bytes;
}

type Json = Record<string, unknown>;

function baseGltf(overrides: Json = {}): Json {
  return {
    asset: { version: "2.0" },
    buffers: [{ uri: "tri.bin", byteLength: 88 }],
    bufferViews: [
      { buffer: 0, byteOffset: 0, byteLength: 72, byteStride: 24 },
      { buffer: 0, byteOffset: 72, byteLength: 8 },
      { buffer: 0, byteOffset: 80, byteLength: 6, target: 34963 },
    ],
    accessors: [
      { bufferView: 0, byteOffset: 0, componentType: FLOAT, count: 3, type: "VEC3" },
      { bufferView: 0, byteOffset: 12, componentType: FLOAT, count: 3, type: "VEC3" },
      { bufferView: 1, componentType: UNSIGNED_BYTE, normalized: true, count: 3, type: "VEC2", byteOffset: 0 },
      { bufferView: 2, componentType: UNSIGNED_SHORT, count: 3, type: "SCALAR" },
    ],
    meshes: [{ name: "tri", primitives: [{ attributes: { POSITION: 0, NORMAL: 1, TEXCOORD_0: 2 }, indices: 3, material: 0 }] }],
    materials: [
      {
        name: "wood",
        pbrMetallicRoughness: {
          baseColorFactor: [0.5, 0.25, 1, 1],
          baseColorTexture: { index: 0, extensions: { KHR_texture_transform: { offset: [0.5, 0], rotation: 0.25, scale: [2, 3] } } },
          metallicFactor: 0,
          roughnessFactor: 0.75,
          metallicRoughnessTexture: { index: 1 },
        },
        normalTexture: { index: 2, scale: 0.5 },
        occlusionTexture: { index: 1, strength: 0.8 },
        alphaMode: "MASK",
        alphaCutoff: 0.3,
        doubleSided: true,
      },
    ],
    textures: [{ source: 0, sampler: 0 }, { source: 1 }, { source: 2 }],
    samplers: [{ magFilter: 9729, minFilter: 9987, wrapS: 33071 }],
    images: [{ uri: "textures/diff.jpg" }, { uri: "textures/arm.jpg" }, { uri: "textures/nor.jpg" }],
    // 親は Y のまわりに 90 度回して 2 倍に広げ、X に 1 動かす。子は matrix で Y に 0.5 動かす
    nodes: [
      { name: "parent", translation: [1, 0, 0], rotation: [0, SQRT_HALF, 0, SQRT_HALF], scale: [2, 2, 2], children: [1] },
      { name: "child", mesh: 0, matrix: [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0.5, 0, 1] },
    ],
    scenes: [{ nodes: [0] }],
    scene: 0,
    ...overrides,
  };
}

const resolve = (uri: string): Uint8Array => {
  assert.equal(uri, "tri.bin");
  return buildBuffer();
};

const near = (actual: ArrayLike<number>, expected: readonly number[]): void => {
  assert.equal(actual.length, expected.length);
  expected.forEach((value, index) => {
    assert.ok(Math.abs((actual[index] ?? Number.NaN) - value) < CLOSE, `${String(index)} 番目 ${String(actual[index])} が ${String(value)} でない`);
  });
};

describe("glTF の読み込み", () => {
  it("byteStride で混ぜた頂点と、正規化した UV と、unsigned short の indices を読む", () => {
    const model = parseGltf(baseGltf(), resolve);
    const primitive = model.meshes[0]?.primitives[0];
    assert.ok(primitive !== undefined);
    near(primitive.positions, [0, 0, 0, 1, 0, 0, 0, 1, 0]);
    near(primitive.normals ?? [], [0, 0, 1, 0, 0, 1, 0, 0, 1]);
    near(primitive.texcoords0 ?? [], [0, 0, 1, 0, 0, 1]);
    assert.deepEqual([...primitive.indices], [0, 1, 2]);
    assert.equal(primitive.tangents, null);
    assert.equal(primitive.material, 0);
  });

  it("材質の係数・テクスチャ・KHR_texture_transform・alphaMode・doubleSided と、画像のファイルへの対応を読む", () => {
    const [material] = parseGltf(baseGltf(), resolve).materials;
    assert.ok(material !== undefined);
    assert.deepEqual(material.baseColorFactor, [0.5, 0.25, 1, 1]);
    assert.equal(material.baseColorTexture?.imageUri, "textures/diff.jpg");
    assert.deepEqual(material.baseColorTexture.transform, { offset: [0.5, 0], rotation: 0.25, scale: [2, 3], texCoord: null });
    assert.deepEqual(material.baseColorTexture.sampler, { magFilter: 9729, minFilter: 9987, wrapS: 33071, wrapT: 10497 });
    assert.equal(material.metallicRoughnessTexture?.imageUri, "textures/arm.jpg");
    assert.equal(material.normalTexture?.imageUri, "textures/nor.jpg");
    assert.equal(material.normalTexture.scale, 0.5);
    assert.equal(material.occlusionTexture?.strength, 0.8);
    assert.equal(material.metallicFactor, 0);
    assert.equal(material.roughnessFactor, 0.75);
    assert.equal(material.alphaMode, "MASK");
    assert.equal(material.alphaCutoff, 0.3);
    assert.equal(material.doubleSided, true);
    assert.equal(material.emissiveStrength, 1);
  });

  it("ノードの木の TRS と matrix を掛け、法線も回す", () => {
    const [primitive] = flattenGltf(parseGltf(baseGltf(), resolve));
    assert.ok(primitive !== undefined);
    // 子で Y に 0.5、親で 2 倍・Y のまわりに 90 度（X → -Z）・X に 1
    near(primitive.positions, [1, 1, 0, 1, 1, -2, 1, 3, 0]);
    near(primitive.normals ?? [], [1, 0, 0, 1, 0, 0, 1, 0, 0]);
    assert.deepEqual([...primitive.indices], [0, 1, 2]);
  });

  it("裏返す変換（拡大が負）では、三角形の回り順を逆にし、法線は外向きのまま", () => {
    const mirrored = baseGltf({ nodes: [{ name: "mirror", mesh: 0, scale: [-1, 1, 1] }], scenes: [{ nodes: [0] }] });
    const [primitive] = flattenGltf(parseGltf(mirrored, resolve));
    assert.ok(primitive !== undefined);
    near(primitive.positions, [0, 0, 0, -1, 0, 0, 0, 1, 0]);
    assert.deepEqual([...primitive.indices], [0, 2, 1]);
    near(primitive.normals ?? [], [0, 0, 1, 0, 0, 1, 0, 0, 1]);
  });

  it("家具の座標へは、外形の底の中央を原点にし、frontYawDeg だけ回す", () => {
    const flat = flattenGltf(parseGltf(baseGltf(), resolve));
    const moved = toFurnitureFrame(flat);
    near([moved.bounds.min.x, moved.bounds.min.y, moved.bounds.min.z, moved.bounds.max.x, moved.bounds.max.y, moved.bounds.max.z], [0, 0, -1, 0, 2, 1]);
    const turned = toFurnitureFrame(flat, 90);
    // 90 度で X ← Z、Z ← -X。奥行き 2 の向きが幅に移る
    near([turned.bounds.min.x, turned.bounds.max.x, turned.bounds.min.z, turned.bounds.max.z], [-1, 1, 0, 0]);
    near(turned.primitives[0]?.normals ?? [], [0, 0, -1, 0, 0, -1, 0, 0, -1]);
  });

  it("UV から作った接線は法線に直交して u の向きを向き、w は glTF の決まり（従法線が v の減る向き）にそろう", () => {
    const [primitive] = flattenGltf(parseGltf(baseGltf({ nodes: [{ mesh: 0 }], scenes: [{ nodes: [0] }] }), resolve));
    assert.ok(primitive !== undefined);
    // v は +Y の向きに増えるので、従法線 cross(N, T) × w は -Y を向く。cross((0,0,1), (1,0,0)) = (0,1,0) なので w = -1
    near(computeTangents(primitive), [1, 0, 0, -1, 1, 0, 0, -1, 1, 0, 0, -1]);
  });

  it("skin・骨の重み・sparse・三角形でない形・2.0 でない版は、分かる誤りで止める", () => {
    assert.throws(() => parseGltf(baseGltf({ skins: [{ joints: [0] }] }), resolve), (error: unknown) => error instanceof GltfError && error.message.includes("skin"));
    const withSkinNode = baseGltf({ nodes: [{ mesh: 0, skin: 0 }] });
    assert.throws(() => parseGltf(withSkinNode, resolve), /skin/);
    const weights = baseGltf({ meshes: [{ primitives: [{ attributes: { POSITION: 0, JOINTS_0: 1 } }] }] });
    assert.throws(() => parseGltf(weights, resolve), /skin/);
    const accessors = (baseGltf().accessors as Json[]).map((accessor, index) => (index === 0 ? { ...accessor, sparse: { count: 1 } } : accessor)); // baseGltf の accessors は配列
    assert.throws(() => parseGltf(baseGltf({ accessors }), resolve), /sparse/);
    const lines = baseGltf({ meshes: [{ primitives: [{ attributes: { POSITION: 0 }, mode: 1 }] }] });
    assert.throws(() => parseGltf(lines, resolve), /三角形/);
    assert.throws(() => parseGltf(baseGltf({ asset: { version: "1.0" } }), resolve), /2\.x/);
  });
});

describe("敷物の板", () => {
  const asset: Cc0Asset = {
    id: "test_rug",
    kind: "rug",
    name: "Test Rug",
    authors: [{ name: "test", role: "All" }],
    license: "CC0-1.0",
    page: "https://polyhaven.com/a/test_rug",
    shape: { kind: "self-made-slab", widthMm: 2000, depthMm: 1400, thicknessMm: 10, textureTileMm: [600, 600] },
    files: [
      { path: "d.jpg", role: "diffuse", url: "https://dl.polyhaven.org/d.jpg", md5: "0".repeat(32), bytes: 1 },
      { path: "n.jpg", role: "normal", url: "https://dl.polyhaven.org/n.jpg", md5: "0".repeat(32), bytes: 1 },
      { path: "r.jpg", role: "roughness", url: "https://dl.polyhaven.org/r.jpg", md5: "0".repeat(32), bytes: 1 },
    ],
    partCuts: [],
  };

  it("幅・奥行き・厚みのとおりの 12 枚の三角形の箱で、底が床（Y = 0）にある", () => {
    const model = buildRugSlab(asset);
    const bounds = boundsOf(model.primitives);
    near([bounds.min.x, bounds.min.y, bounds.min.z, bounds.max.x, bounds.max.y, bounds.max.z], [-1, 0, -0.7, 1, 0.01, 0.7]);
    assert.equal(triangleCount(model.primitives), 12);
  });

  it("表の UV は模様 1 枚の実物の大きさ（600mm）で繰り返し、材質は色・法線・粗さの 3 枚を指す", () => {
    const model = buildRugSlab(asset);
    const [primitive] = model.primitives;
    assert.ok(primitive !== undefined);
    // 表の面の 1 隅目は (-1, 0.01, 0.7)。u = -1 / 0.6、v = 0.7 / 0.6
    near([primitive.texcoords0?.[0] ?? Number.NaN, primitive.texcoords0?.[1] ?? Number.NaN], [-1 / 0.6, 0.7 / 0.6]);
    const [material] = model.materials;
    assert.equal(material?.baseColorTexture?.imageUri, "d.jpg");
    assert.equal(material.normalTexture?.imageUri, "n.jpg");
    assert.equal(material.metallicRoughnessTexture?.imageUri, "r.jpg");
    assert.equal(material.metallicFactor, 0);
  });
});
