// 本物の CC0 の家具の置き場（.cache/cc0-furniture/<id>/）を読む道具（Issue #59）。
// 目録の読み込み、ファイルの md5 の確かめ、立体と模様の読み込みをまとめる。中身の解釈は src/synthetic/cc0/ にある。
import { createHash } from "node:crypto";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { decodeJpeg, type DecodedImage } from "../src/synthetic/cc0/jpeg.ts";
import { parseGltf, type GltfModel } from "../src/synthetic/cc0/gltf.ts";
import { gltfFileOf, parseCc0Manifest, type Cc0Asset, type Cc0File, type Cc0Manifest } from "../src/synthetic/cc0/manifest.ts";
import { modelFromGltf, type Cc0Model } from "../src/synthetic/cc0/model.ts";
import { buildRugSlab } from "../src/synthetic/cc0/rug-slab.ts";

export const MANIFEST_PATH = fileURLToPath(new URL("../tests/fixtures/cc0-furniture-manifest.json", import.meta.url));
export const CACHE_DIR = fileURLToPath(new URL("../.cache/cc0-furniture/", import.meta.url));
export const FETCH_HINT = "npm run fetch:furniture を先に回す（apps/room-from-photos で）";

export function readCc0Manifest(): Cc0Manifest {
  return parseCc0Manifest(JSON.parse(readFileSync(MANIFEST_PATH, "utf8")));
}

export function cachedPath(asset: Cc0Asset, file: Cc0File): string {
  return join(CACHE_DIR, asset.id, file.path);
}

export function md5Of(bytes: Uint8Array): string {
  return createHash("md5").update(bytes).digest("hex");
}

// 置き場のファイル 1 つが目録と合わない理由。合えば null
export function cachedFileProblem(asset: Cc0Asset, file: Cc0File): string | null {
  const path = cachedPath(asset, file);
  if (!existsSync(path)) return `${asset.id}/${file.path} が無い`;
  const bytes = readFileSync(path);
  if (bytes.length !== file.bytes) return `${asset.id}/${file.path} の大きさ ${String(bytes.length)} が目録の ${String(file.bytes)} と違う`;
  if (md5Of(bytes) !== file.md5) return `${asset.id}/${file.path} の md5 が目録と違う`;
  return null;
}

// 置き場のファイルが目録と合うか。合わない理由を 1 行ずつ返す。全部合えば空の配列
export function cacheProblems(manifest: Cc0Manifest): string[] {
  return manifest.assets.flatMap((asset) => asset.files.map((file) => cachedFileProblem(asset, file))).filter((problem) => problem !== null);
}

// 置き場が揃っていなければ、取り方を添えて止まる。試験と描画の最初に呼ぶ
export function assertCc0CacheReady(manifest: Cc0Manifest): void {
  const problems = cacheProblems(manifest);
  if (problems.length === 0) return;
  const shown = problems.slice(0, 5).join("、");
  throw new Error(`本物の CC0 の家具の置き場が揃っていない（${String(problems.length)} 件: ${shown}）。${FETCH_HINT}`);
}

function readCached(asset: Cc0Asset, file: Cc0File): Uint8Array {
  const path = cachedPath(asset, file);
  if (!existsSync(path)) throw new Error(`${asset.id}/${file.path} が置き場に無い。${FETCH_HINT}`);
  return readFileSync(path);
}

function fileByPath(asset: Cc0Asset, path: string): Cc0File {
  const found = asset.files.find((file) => file.path === path);
  if (found === undefined) throw new Error(`${asset.id} の .gltf が指す ${path} は目録に無い`);
  return found;
}

// 立体を読む。.gltf と .bin だけを読み、模様の JPEG は readCc0Image で頼まれたときに復号する
export function loadCc0Gltf(asset: Cc0Asset): GltfModel {
  const gltf = gltfFileOf(asset);
  const json: unknown = JSON.parse(new TextDecoder().decode(readCached(asset, gltf)));
  return parseGltf(json, (uri) => readCached(asset, fileByPath(asset, decodeURIComponent(uri))));
}

// 模様の JPEG を 1 枚復号する。path は目録の相対パス（.gltf の images[].uri と同じ）
export function readCc0Image(asset: Cc0Asset, path: string): DecodedImage {
  return decodeJpeg(readCached(asset, fileByPath(asset, path)));
}

// 家具 1 個を、描く層の形（家具の座標）で返す。立体は .gltf を読み、敷物は板を作る。模様はまだ復号しない
export function loadCc0Model(asset: Cc0Asset): Cc0Model {
  return asset.shape.kind === "self-made-slab" ? buildRugSlab(asset) : modelFromGltf(asset, loadCc0Gltf(asset));
}
