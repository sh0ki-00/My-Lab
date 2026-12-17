// 作り物の家具 21 個を、置き場の本物の CC0 の立体から作る（Issue #59）。試験と書き出しのスクリプトが使う。
// 置き場（.cache/cc0-furniture/）が目録と合わなければ、取り方を添えて止まる。
import { FURNITURE_CATALOG } from "../src/synthetic/furniture-catalog.ts";
import { buildFakeFurniture, listFurnitureFakes, type FakeFurniture } from "../src/synthetic/furniture-fakes.ts";
import { buildFurniture, type BuiltFurniture } from "../src/synthetic/furniture-generator.ts";
import { prepareRenderModel } from "../src/synthetic/furniture-model.ts";
import type { FurnitureCatalogEntry, RenderModel } from "../src/synthetic/furniture-types.ts";
import type { Cc0Asset, Cc0Manifest } from "../src/synthetic/cc0/manifest.ts";
import { assertCc0CacheReady, loadCc0Model, readCc0Image, readCc0Manifest } from "./cc0-furniture-cache.ts";

// 目録の 1 行の立体を、描く層の形にする。模様は初めて引かれたときに復号する
export function loadRenderModel(asset: Cc0Asset): RenderModel {
  return prepareRenderModel(loadCc0Model(asset), (uri) => readCc0Image(asset, uri));
}

export function assetOf(manifest: Cc0Manifest, entry: Pick<FurnitureCatalogEntry, "id" | "assetId">): Cc0Asset {
  const asset = manifest.assets.find((candidate) => candidate.id === entry.assetId);
  if (asset === undefined) throw new Error(`${entry.id} の立体 ${entry.assetId} が目録に無い`);
  return asset;
}

// 一覧の行を 1 つ作る。manifest を渡さなければ目録を読み、置き場を確かめる
export function buildCatalogFurniture(entry: FurnitureCatalogEntry, manifest: Cc0Manifest = readReadyManifest()): BuiltFurniture {
  const asset = assetOf(manifest, entry);
  return buildFurniture(entry, asset, loadRenderModel(asset));
}

export function readReadyManifest(): Cc0Manifest {
  const manifest = readCc0Manifest();
  assertCc0CacheReady(manifest);
  return manifest;
}

// 21 個を全部作る
export function buildAllFurniture(entries: readonly FurnitureCatalogEntry[] = FURNITURE_CATALOG): BuiltFurniture[] {
  const manifest = readReadyManifest();
  return entries.map((entry) => buildCatalogFurniture(entry, manifest));
}

// 偽物の全部を、元の家具から作る
export function buildFakes(sources: readonly BuiltFurniture[]): FakeFurniture[] {
  return listFurnitureFakes(sources.map((source) => source.truth)).map((entry) => {
    const source = sources.find((built) => built.truth.id === entry.sourceId);
    if (source === undefined) throw new Error(`一覧に無い元の家具 ${entry.sourceId}`);
    return buildFakeFurniture(entry, source);
  });
}
