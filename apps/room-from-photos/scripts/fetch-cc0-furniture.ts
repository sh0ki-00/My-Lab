// 本物の CC0 の家具を Poly Haven から取る（Issue #59）。npm run fetch:furniture で回す。
//   node scripts/fetch-cc0-furniture.ts                     目録のファイルを .cache/cc0-furniture/ に取る。md5 が合う物は取り直さない
//   node scripts/fetch-cc0-furniture.ts --refresh-manifest  API を引いて目録 tests/fixtures/cc0-furniture-manifest.json を書き直す
// 取った物は git に入れない。md5 か大きさが目録と違えば、書かずに止まる（終了コード 1）。
// container ではプロキシを読ませるため NODE_USE_ENV_PROXY=1 を付けて回す。利用者の Mac では要らない。
import { mkdirSync, renameSync, writeFileSync } from "node:fs";
import { dirname } from "node:path";
import { parseArgs } from "node:util";
import type { FurnitureKind } from "../src/synthetic/furniture-types.ts";
import { isFields, isFiniteNumber, type Fields } from "../src/shared/narrow.ts";
import { CC0_SPDX, type Cc0Asset, type FrontYawDeg, type Cc0Author, type Cc0File, type Cc0Manifest, type Cc0PartCut } from "../src/synthetic/cc0/manifest.ts";
import { MANIFEST_PATH, cacheProblems, cachedFileProblem, cachedPath, md5Of, readCc0Manifest } from "./cc0-furniture-cache.ts";

const USER_AGENT = "room-from-photos-fixture-fetch/1.0";
const API = "https://api.polyhaven.com";
const LICENSE_URL = "https://polyhaven.com/license";
const RESOLUTION = "1k";
const TIMEOUT_MS = 60_000;
const ATTEMPTS = 2;
const JSON_INDENT = 2;

// 選んだ立体 19 個と敷物の模様 2 枚。差し替えたときは、理由を tmp/flow/room-impl/59/cc0-assets.md に書く
interface Pick {
  readonly id: string;
  readonly kind: FurnitureKind;
}
interface ModelPick extends Pick {
  readonly frontYawDeg?: FrontYawDeg;
  // arm の模様の赤を遮蔽として結ぶか。省けば true
  readonly armOcclusion?: boolean;
}
interface RugPick extends Pick {
  readonly widthMm: number;
  readonly depthMm: number;
  readonly thicknessMm: number;
}
// wooden_display_shelves_01 だけは glTF の中で 90 度回っている（X が 371.5mm、Z が 1077.8mm で、API の幅と奥行きが入れ替わる）。
// 前後は対称（±X の外向きの面がどちらも 0.560m²）なので、どちらを正面にしても形は同じになる
const MODELS: readonly ModelPick[] = [
  { id: "SchoolDesk_01", kind: "desk", frontYawDeg: 180 },
  { id: "metal_office_desk", kind: "desk" },
  { id: "round_wooden_table_01", kind: "desk" },
  { id: "SchoolChair_01", kind: "chair" },
  { id: "plastic_monobloc_chair_01", kind: "chair" },
  { id: "GreenChair_01", kind: "chair" },
  { id: "Sofa_01", kind: "sofa" },
  { id: "sofa_02", kind: "sofa" },
  { id: "sofa_03", kind: "sofa" },
  { id: "wooden_display_shelves_01", kind: "shelf", frontYawDeg: 90 },
  { id: "wooden_bookshelf_worn", kind: "shelf" },
  { id: "painted_wooden_shelves", kind: "shelf" },
  { id: "GothicCommode_01", kind: "chest" },
  { id: "ClassicNightstand_01", kind: "chest" },
  { id: "vintage_wooden_drawer_01", kind: "chest" },
  { id: "GothicBed_01", kind: "bed" },
  { id: "vintage_day_bed", kind: "bed" },
  // arm の模様の赤が空（頂点の UV で引いた平均が 0.001〜0.007）なので、遮蔽として結ばない
  { id: "modern_ceiling_lamp_01", kind: "lamp", armOcclusion: false },
  { id: "industrial_pipe_lamp", kind: "lamp" },
];
// 敷物の形はこのリポジトリの式で作る板。寸法は市販の敷物の大きさ（200×140cm と 160×230cm）から決めた
const RUGS: readonly RugPick[] = [
  { id: "dirty_carpet", kind: "rug", widthMm: 2000, depthMm: 1400, thicknessMm: 10 },
  { id: "floral_jacquard", kind: "rug", widthMm: 1600, depthMm: 2300, thicknessMm: 8 },
];
// 敷物の模様の 3 枚。files API の鍵と、目録の役割
const RUG_MAPS = [
  { key: "Diffuse", role: "diffuse" },
  { key: "nor_gl", role: "normal" },
  { key: "Rough", role: "roughness" },
] as const;

async function fetchWithRetry(url: string): Promise<Response> {
  let lastError: unknown = null;
  for (let attempt = 1; attempt <= ATTEMPTS; attempt += 1) {
    try {
      const response = await fetch(url, { headers: { "User-Agent": USER_AGENT }, signal: AbortSignal.timeout(TIMEOUT_MS) });
      if (response.ok) return response;
      lastError = new Error(`${url} が HTTP ${String(response.status)} を返した`);
    } catch (error) {
      lastError = error;
    }
  }
  throw lastError instanceof Error ? lastError : new Error(`${url} を取れなかった`);
}

async function fetchJson(url: string): Promise<Fields> {
  const value: unknown = await (await fetchWithRetry(url)).json();
  if (!isFields(value)) throw new TypeError(`${url} の応答がオブジェクトでない`);
  return value;
}

function field(value: unknown, ...keys: readonly string[]): Fields {
  let current = value;
  for (const key of keys) {
    if (!isFields(current)) throw new TypeError(`API の応答に ${keys.join(".")} が無い`);
    current = current[key];
  }
  if (!isFields(current)) throw new TypeError(`API の応答の ${keys.join(".")} がオブジェクトでない`);
  return current;
}

function fileEntry(path: string, role: Cc0File["role"], value: unknown): Cc0File {
  if (!isFields(value) || typeof value.url !== "string" || typeof value.md5 !== "string" || !isFiniteNumber(value.size)) {
    throw new TypeError(`API の応答の ${path} に url・md5・size が揃っていない`);
  }
  return { path, role, url: value.url, md5: value.md5, bytes: value.size };
}

function authorsOf(assetInfo: Fields): Cc0Author[] {
  return Object.entries(field(assetInfo, "authors")).map(([name, role]) => ({ name, role: String(role) }));
}

function dimensionsOf(assetInfo: Fields, length: number): number[] {
  const dimensions = assetInfo.dimensions;
  if (!Array.isArray(dimensions) || dimensions.length !== length || !dimensions.every(isFiniteNumber)) {
    throw new TypeError(`API の dimensions が数 ${String(length)} 個でない`);
  }
  return dimensions;
}

function textOf(assetInfo: Fields, key: string): string {
  const value = assetInfo[key];
  if (typeof value !== "string") throw new TypeError(`API の応答の ${key} が文字列でない`);
  return value;
}

async function modelAsset(pick: ModelPick, partCuts: readonly Cc0PartCut[]): Promise<Cc0Asset> {
  const assetInfo = await fetchJson(`${API}/info/${pick.id}`);
  const gltf = field(await fetchJson(`${API}/files/${pick.id}`), "gltf", RESOLUTION, "gltf");
  const includes = Object.entries(field(gltf, "include")).map(([path, value]) =>
    fileEntry(path, path.endsWith(".bin") ? "buffer" : "texture", value),
  );
  const [x, y, z] = dimensionsOf(assetInfo, 3);
  const polycount = assetInfo.polycount;
  if (x === undefined || y === undefined || z === undefined || !isFiniteNumber(polycount)) throw new TypeError(`${pick.id} の寸法か面の数が無い`);
  return {
    id: pick.id,
    kind: pick.kind,
    name: textOf(assetInfo, "name"),
    authors: authorsOf(assetInfo),
    license: CC0_SPDX,
    page: `https://polyhaven.com/a/${pick.id}`,
    shape: { kind: "polyhaven-gltf", dimensionsMm: [x, y, z], polycount, frontYawDeg: pick.frontYawDeg ?? 0, armOcclusion: pick.armOcclusion ?? true },
    files: [fileEntry(`${pick.id}_${RESOLUTION}.gltf`, "gltf", gltf), ...includes],
    partCuts,
  };
}

async function rugAsset(pick: RugPick, partCuts: readonly Cc0PartCut[]): Promise<Cc0Asset> {
  const assetInfo = await fetchJson(`${API}/info/${pick.id}`);
  const files = await fetchJson(`${API}/files/${pick.id}`);
  const [u, v] = dimensionsOf(assetInfo, 2);
  if (u === undefined || v === undefined) throw new TypeError(`${pick.id} の模様の大きさが無い`);
  return {
    id: pick.id,
    kind: pick.kind,
    name: textOf(assetInfo, "name"),
    authors: authorsOf(assetInfo),
    license: CC0_SPDX,
    page: `https://polyhaven.com/a/${pick.id}`,
    shape: { kind: "self-made-slab", widthMm: pick.widthMm, depthMm: pick.depthMm, thicknessMm: pick.thicknessMm, textureTileMm: [u, v] },
    files: RUG_MAPS.map(({ key, role }) => {
      const entry = field(files, key, RESOLUTION, "jpg");
      const url = textOf(entry, "url");
      return fileEntry(url.slice(url.lastIndexOf("/") + 1), role, entry);
    }),
    partCuts,
  };
}

// 部品の切り方（partCuts）は API に無く、このリポジトリで断面を見て決めた値なので、今の目録から引き継ぐ
function currentPartCuts(): ReadonlyMap<string, readonly Cc0PartCut[]> {
  try {
    return new Map(readCc0Manifest().assets.map((asset) => [asset.id, asset.partCuts]));
  } catch {
    return new Map();
  }
}

async function refreshManifest(): Promise<void> {
  const cuts = currentPartCuts();
  const assets: Cc0Asset[] = [];
  for (const pick of MODELS) assets.push(await modelAsset(pick, cuts.get(pick.id) ?? []));
  for (const pick of RUGS) assets.push(await rugAsset(pick, cuts.get(pick.id) ?? []));
  const manifest: Cc0Manifest & { readonly description: string } = {
    description:
      "本物の CC0 の家具の目録（Issue #59）。値は Poly Haven の API（info と files）から取った。中身は .cache/cc0-furniture/<id>/ に置き、git に入れない。敷物の 2 個は、形がこのリポジトリの式の板で、模様だけが Poly Haven の CC0。partCuts は部品の寸法を測る切り方の指定（家具の座標、mm）で、このリポジトリで断面を見て決めた。",
    source: "Poly Haven（https://polyhaven.com）",
    licenseUrl: LICENSE_URL,
    userAgent: USER_AGENT,
    fetchedOn: new Date().toISOString().slice(0, "yyyy-mm-dd".length),
    assets,
  };
  writeFileSync(MANIFEST_PATH, `${JSON.stringify(manifest, null, JSON_INDENT)}\n`);
  process.stdout.write(`目録を書いた: ${MANIFEST_PATH}（${String(assets.length)} 個）\n`);
}

async function download(asset: Cc0Asset, file: Cc0File): Promise<void> {
  const bytes = new Uint8Array(await (await fetchWithRetry(file.url)).arrayBuffer());
  if (bytes.length !== file.bytes) throw new Error(`${asset.id}/${file.path} の大きさ ${String(bytes.length)} が目録の ${String(file.bytes)} と違う`);
  const md5 = md5Of(bytes);
  if (md5 !== file.md5) throw new Error(`${asset.id}/${file.path} の md5 ${md5} が目録の ${file.md5} と違う`);
  const path = cachedPath(asset, file);
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(`${path}.part`, bytes);
  renameSync(`${path}.part`, path);
}

async function fetchAll(): Promise<void> {
  const manifest = readCc0Manifest();
  let fetched = 0;
  let kept = 0;
  for (const asset of manifest.assets) {
    // 置き場の物が目録と合うファイルは取り直さない
    const missing = asset.files.filter((file) => cachedFileProblem(asset, file) !== null);
    kept += asset.files.length - missing.length;
    for (const file of missing) {
      await download(asset, file);
      fetched += 1;
      process.stdout.write(`取った ${asset.id}/${file.path}（${String(file.bytes)} バイト）\n`);
    }
  }
  const problems = cacheProblems(manifest);
  for (const problem of problems) process.stdout.write(`FAIL fetch-cc0-furniture ${problem}\n`);
  const verdict = problems.length === 0 ? "PASS" : "FAIL";
  process.stdout.write(
    `RESULT: ${verdict} fetch-cc0-furniture（家具 ${String(manifest.assets.length)} 個、取った ${String(fetched)} 個、取り直さなかった ${String(kept)} 個）\n`,
  );
  process.exitCode = problems.length === 0 ? 0 : 1;
}

const { values } = parseArgs({ options: { "refresh-manifest": { type: "boolean", default: false } } });
try {
  await (values["refresh-manifest"] ? refreshManifest() : fetchAll());
} catch (error) {
  process.stdout.write(`FAIL fetch-cc0-furniture ${error instanceof Error ? error.message : String(error)}\n`);
  process.exitCode = 1;
}
