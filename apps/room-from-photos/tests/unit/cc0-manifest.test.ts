// Issue #59（2026-12-16 の指示で、作り物の家具を本物の CC0 の立体に替えた）: 目録の数・種類の内訳・許諾・出どころ。
// 目録だけを読むので、置き場（.cache）が無くても回る。置き場が無いときの誤りの文もここで見る。
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import type { FurnitureKind } from "../../src/synthetic/furniture-types.ts";
import { gltfFileOf, parseCc0Manifest } from "../../src/synthetic/cc0/manifest.ts";
import { FETCH_HINT, assertCc0CacheReady, readCc0Manifest } from "../../scripts/cc0-furniture-cache.ts";

// 仕様書 8 章の内訳。目録の側の定数を使わず、ここに書き写して突き合わせる
const SPEC_COUNTS: Readonly<Record<FurnitureKind, number>> = { desk: 3, chair: 3, sofa: 3, shelf: 3, chest: 3, bed: 2, lamp: 2, rug: 2 };
const SPEC_TOTAL = 21;
const SPEC_LICENSE = "CC0-1.0";
const MD5_HEX = /^[0-9a-f]{32}$/;
// 敷物の板の厚み（依頼の 8〜10mm）
const RUG_THICKNESS_MM = { min: 8, max: 10 };
const RUG_MAPS = ["diffuse", "normal", "roughness"];

const manifest = readCc0Manifest();

describe("本物の CC0 の家具の目録", () => {
  it("21 個あり、種類ごとの数が仕様書 8 章の内訳（3/3/3/3/3/2/2/2）と合う", () => {
    assert.equal(manifest.assets.length, SPEC_TOTAL);
    const counts = new Map<string, number>();
    for (const asset of manifest.assets) counts.set(asset.kind, (counts.get(asset.kind) ?? 0) + 1);
    assert.deepEqual(Object.fromEntries(counts), SPEC_COUNTS);
  });

  it("全部の許諾が CC0-1.0 で、元のページが Poly Haven の id のページを指す", () => {
    for (const asset of manifest.assets) {
      assert.equal(asset.license, SPEC_LICENSE, asset.id);
      assert.equal(asset.page, `https://polyhaven.com/a/${asset.id}`);
      assert.ok(asset.authors.length > 0, `${asset.id} に作者が無い`);
    }
    assert.equal(manifest.licenseUrl, "https://polyhaven.com/license");
  });

  it("ファイルごとに URL・md5（16 進 32 桁）・正の大きさがあり、id ごとにパスが重ならない", () => {
    for (const asset of manifest.assets) {
      const paths = asset.files.map((file) => file.path);
      assert.equal(new Set(paths).size, paths.length, `${asset.id} のパスが重なる`);
      for (const file of asset.files) {
        assert.match(file.md5, MD5_HEX, `${asset.id}/${file.path}`);
        assert.ok(file.bytes > 0, `${asset.id}/${file.path}`);
        assert.ok(file.url.startsWith("https://dl.polyhaven.org/"), `${asset.id}/${file.path}`);
      }
    }
  });

  it("立体 19 個は .gltf と .bin を 1 つずつと JPEG の模様を持ち、敷物 2 個は式の板と布の模様 3 枚を持つ", () => {
    const models = manifest.assets.filter((asset) => asset.shape.kind === "polyhaven-gltf");
    const rugs = manifest.assets.filter((asset) => asset.shape.kind === "self-made-slab");
    assert.equal(models.length, SPEC_TOTAL - SPEC_COUNTS.rug);
    assert.ok(models.every((asset) => asset.kind !== "rug"));
    for (const asset of models) {
      assert.equal(asset.files.filter((file) => file.role === "gltf").length, 1, asset.id);
      assert.equal(asset.files.filter((file) => file.role === "buffer").length, 1, asset.id);
      assert.ok(gltfFileOf(asset).path.endsWith("_1k.gltf"), asset.id);
      assert.ok(asset.files.filter((file) => file.role === "texture").every((file) => file.path.endsWith(".jpg")), asset.id);
    }
    assert.deepEqual(
      rugs.map((asset) => asset.kind),
      ["rug", "rug"],
    );
    for (const asset of rugs) {
      if (asset.shape.kind !== "self-made-slab") continue;
      assert.ok(asset.shape.thicknessMm >= RUG_THICKNESS_MM.min && asset.shape.thicknessMm <= RUG_THICKNESS_MM.max, asset.id);
      assert.deepEqual(
        asset.files.map((file) => file.role),
        RUG_MAPS,
      );
      assert.throws(() => gltfFileOf(asset), /\.gltf が無い/);
    }
  });

  it("CC0 でない許諾や、置き場の外を指すパスは、読む前に止める", () => {
    const withLicense = (license: string): unknown => ({ ...manifest, assets: manifest.assets.map((asset) => ({ ...asset, license })) });
    assert.throws(() => parseCc0Manifest(withLicense("CC-BY-4.0")), /CC0-1\.0 だけを許す/);
    const [first] = manifest.assets;
    assert.ok(first !== undefined);
    const escaping = { ...manifest, assets: [{ ...first, files: [{ ...first.files[0], path: "../outside.bin" }] }] };
    assert.throws(() => parseCc0Manifest(escaping), /置き場の外/);
  });

  it("置き場に無いファイルがあれば、npm run fetch:furniture を先に回すよう書いた誤りで止まる", () => {
    const [first] = manifest.assets;
    assert.ok(first !== undefined);
    const missing = { ...manifest, assets: [{ ...first, id: "missing_asset_for_test" }] };
    assert.throws(
      () => {
        assertCc0CacheReady(missing);
      },
      (error: unknown) => error instanceof Error && error.message.includes(FETCH_HINT) && error.message.includes("missing_asset_for_test"),
    );
  });
});

describe("目録の armOcclusion（Issue #59 の F18 の遮蔽）", () => {
  it("立体の armOcclusion（arm の赤を遮蔽に結ぶか）は true か false で書き、欠けたら読む前に止める", () => {
    const [first] = manifest.assets;
    assert.ok(first?.shape.kind === "polyhaven-gltf");
    const withoutFlag: Record<string, unknown> = { ...first.shape };
    delete withoutFlag.armOcclusion;
    const missing = { ...manifest, assets: [{ ...first, shape: withoutFlag }] };
    assert.throws(() => parseCc0Manifest(missing), /armOcclusion は true か false/);
    const wrongType = { ...manifest, assets: [{ ...first, shape: { ...first.shape, armOcclusion: "no" } }] };
    assert.throws(() => parseCc0Manifest(wrongType), /armOcclusion は true か false/);
  });
});
