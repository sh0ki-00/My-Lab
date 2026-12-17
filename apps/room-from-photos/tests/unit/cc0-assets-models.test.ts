// Issue #59: 取った本物の立体 19 個と敷物 2 個を全部読み、寸法と面の数を API の値と比べる。
// 置き場（.cache/cc0-furniture）が要る。無ければ skip にせず、npm run fetch:furniture を先に回すよう書いた誤りで落とす。
import assert from "node:assert/strict";
import { before, describe, it } from "node:test";
import { assertCc0CacheReady, cacheProblems, loadCc0Gltf, loadCc0Model, readCc0Image, readCc0Manifest } from "../../scripts/cc0-furniture-cache.ts";
import { loadRenderModel } from "../../scripts/furniture-sources.ts";
import type { Cc0Model } from "../../src/synthetic/cc0/model.ts";
import { triangleCount } from "../../src/synthetic/cc0/model.ts";

const MM_PER_M = 1000;
// 外形の寸法の差の上限。Float32 の座標（m）の丸めは 2.7m で 0.0003mm ほどなので、0.01mm で見る
const SIZE_LIMIT_MM = 0.01;
// API の polycount と glTF の三角形の数の差。GothicBed_01 だけ 4 多い（退化した三角形は 0 個。原因は API の側の数え方で、調べた結果は tmp/flow/room-impl/59/cc0-assets.md）
const POLYCOUNT_EXCEPTIONS: Readonly<Record<string, number>> = { GothicBed_01: 4 };

// arm の模様の赤（遮蔽）が空と見なす線。頂点の UV で引いた赤の平均（0〜1）がこれより小さければ、遮蔽として結ばない。
// 測った値は、modern_ceiling_lamp_01 の 3 つの材質が 0.001〜0.007、ほかの 18 個は 0.51〜1.00
const EMPTY_ARM_RED = 0.05;
const ARM_MARK = "_arm_";
const MAX_CHANNEL = 255;

const manifest = readCc0Manifest();

// 材質ごとに、arm の模様の赤を、その材質の三角形の頂点の UV（最も近い画素）で引いた平均。arm の無い材質は返さない
function armRedByMaterial(asset: Parameters<typeof readCc0Image>[0], model: Cc0Model): Map<string, number> {
  const means = new Map<string, number>();
  model.materials.forEach((material, materialIndex) => {
    const ref = material.metallicRoughnessTexture;
    if (ref === null) return;
    const uri = ref.imageUri ?? "";
    if (!uri.includes(ARM_MARK)) return;
    const image = readCc0Image(asset, uri);
    let sum = 0;
    let count = 0;
    for (const primitive of model.primitives.filter((candidate) => candidate.material === materialIndex)) {
      const uv = ref.texCoord === 1 ? primitive.texcoords1 : primitive.texcoords0;
      for (let at = 0; uv !== null && at < uv.length; at += 2) {
        const u = (((uv[at] ?? 0) % 1) + 1) % 1;
        const v = (((uv[at + 1] ?? 0) % 1) + 1) % 1;
        const x = Math.min(image.widthPx - 1, Math.floor(u * image.widthPx));
        const y = Math.min(image.heightPx - 1, Math.floor(v * image.heightPx));
        sum += (image.data[(y * image.widthPx + x) * image.channels] ?? 0) / MAX_CHANNEL;
        count += 1;
      }
    }
    means.set(material.name, count === 0 ? 0 : sum / count);
  });
  return means;
}

describe("取った本物の家具を読む", () => {
  before(() => {
    assertCc0CacheReady(manifest);
  });

  it("置き場の 102 個のファイルが、目録の大きさと md5 に合う", () => {
    assert.deepEqual(cacheProblems(manifest), []);
    assert.equal(
      manifest.assets.reduce((sum, asset) => sum + asset.files.length, 0),
      102,
    );
  });

  it("立体 19 個は skin・骨・必須の拡張なしで読め、どのプリミティブにも法線と UV がある", () => {
    for (const asset of manifest.assets.filter((candidate) => candidate.shape.kind === "polyhaven-gltf")) {
      const gltf = loadCc0Gltf(asset);
      assert.ok(gltf.meshes.length > 0, asset.id);
      for (const primitive of gltf.meshes.flatMap((mesh) => mesh.primitives)) {
        assert.ok(primitive.normals !== null && primitive.texcoords0 !== null, asset.id);
      }
      const uris = new Set(gltf.images.map((image) => image.uri));
      const textures = new Set(asset.files.filter((file) => file.role === "texture").map((file) => file.path));
      assert.deepEqual([...uris].sort(), [...textures].sort(), `${asset.id} の画像と目録の模様が合わない`);
    }
  });

  it("家具の座標に移した外形が、API の dimensions（幅・奥行き・高さ）と 0.01mm 以内で合い、底が Y = 0 で中央が原点", () => {
    for (const asset of manifest.assets) {
      const { bounds } = loadCc0Model(asset);
      const size = [bounds.max.x - bounds.min.x, bounds.max.z - bounds.min.z, bounds.max.y - bounds.min.y].map((value) => value * MM_PER_M);
      const api = asset.shape.kind === "polyhaven-gltf" ? asset.shape.dimensionsMm : [asset.shape.widthMm, asset.shape.depthMm, asset.shape.thicknessMm];
      size.forEach((value, axis) => {
        assert.ok(Math.abs(value - (api[axis] ?? 0)) <= SIZE_LIMIT_MM, `${asset.id} の軸 ${String(axis)}: ${value.toFixed(4)}mm と API ${String(api[axis])}mm`);
      });
      assert.ok(Math.abs(bounds.min.y) < 1e-6, asset.id);
      assert.ok(Math.abs(bounds.min.x + bounds.max.x) < 1e-6 && Math.abs(bounds.min.z + bounds.max.z) < 1e-6, asset.id);
    }
  });

  it("arm の赤を遮蔽に結ばない立体（armOcclusion が false）は、赤が空の modern_ceiling_lamp_01 だけで、描く層の材質にも遮蔽が無い", () => {
    for (const asset of manifest.assets) {
      if (asset.shape.kind !== "polyhaven-gltf") continue;
      const means = armRedByMaterial(asset, loadCc0Model(asset));
      // arm の模様を持たない立体（sofa_03 は粗さだけの模様を持つ）は、結ぶ物が無いので true のままにする
      const isEmpty = means.size > 0 && [...means.values()].every((mean) => mean < EMPTY_ARM_RED);
      const shown = [...means].map(([name, mean]) => `${name} ${mean.toFixed(3)}`).join("、");
      assert.equal(asset.shape.armOcclusion, !isEmpty, `${asset.id} の armOcclusion が赤の平均（${shown}）と食い違う`);
      const occluded = loadRenderModel(asset).materials.filter((material) => material.occlusion !== null).length;
      assert.equal(occluded, asset.shape.armOcclusion ? means.size : 0, `${asset.id} の遮蔽を結んだ材質の数`);
    }
    const empty = manifest.assets.filter((asset) => asset.shape.kind === "polyhaven-gltf" && !asset.shape.armOcclusion).map((asset) => asset.id);
    assert.deepEqual(empty, ["modern_ceiling_lamp_01"]);
  });

  it("三角形の数が API の polycount と合う（GothicBed_01 は 4 多い）", () => {
    for (const asset of manifest.assets) {
      if (asset.shape.kind !== "polyhaven-gltf") continue;
      const triangles = triangleCount(loadCc0Model(asset).primitives);
      assert.equal(triangles - asset.shape.polycount, POLYCOUNT_EXCEPTIONS[asset.id] ?? 0, asset.id);
    }
  });
});
