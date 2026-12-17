// 本物の CC0 の家具（Issue #59、2026-12-16 の指示で Q-008 を変えた）の目録の型と読み込み。
// 目録は tests/fixtures/cc0-furniture-manifest.json にあり、Poly Haven の API から取った値だけを持つ。
// 立体と模様の中身は git に入れず、apps/room-from-photos/.cache/cc0-furniture/<id>/ に置く。
import type { FurnitureKind, PartKey } from "../furniture-types.ts";
import { isFields, isFiniteNumber, type Fields } from "../../shared/narrow.ts";

export const CC0_SPDX = "CC0-1.0";
const CC0_KINDS: readonly FurnitureKind[] = ["desk", "chair", "sofa", "shelf", "chest", "bed", "lamp", "rug"];

// gltf は .gltf、buffer は .bin、texture は立体の模様。diffuse・normal・roughness は敷物の模様の 3 枚
export type Cc0FileRole = "gltf" | "buffer" | "texture" | "diffuse" | "normal" | "roughness";
const FILE_ROLES: readonly Cc0FileRole[] = ["gltf", "buffer", "texture", "diffuse", "normal", "roughness"];

export type FrontYawDeg = 0 | 90 | 180 | 270;
const FRONT_YAWS: readonly FrontYawDeg[] = [0, 90, 180, 270];

export interface Cc0File {
  // 置き場 .cache/cc0-furniture/<id>/ からの相対パス。.gltf の中の uri と同じ
  readonly path: string;
  readonly role: Cc0FileRole;
  readonly url: string;
  readonly md5: string;
  readonly bytes: number;
}

export interface Cc0Author {
  readonly name: string;
  readonly role: string;
}

// 立体は Poly Haven の glTF。敷物は形を式で作り（厚み 8〜10mm の板）、模様だけを Poly Haven から取る
export type Cc0Shape =
  | {
      readonly kind: "polyhaven-gltf";
      // API の dimensions。並びは [幅 X, 奥行き, 高さ]（glTF の X・Z・Y の外形の長さ）
      readonly dimensionsMm: readonly [number, number, number];
      readonly polycount: number;
      // 正面を +Z に向けるために、glTF の座標を +Y のまわりに回す角度（上から見て反時計回り）。API の値でなく、このリポジトリで決めた値
      readonly frontYawDeg: FrontYawDeg;
      // arm の模様（赤が遮蔽）の赤を、遮蔽として結ぶか。赤が空の立体（modern_ceiling_lamp_01）だけ false にする。
      // API の値でなく、このリポジトリで決めた値。試験（cc0-assets-models）が、模様の赤の平均と食い違わないかを見る
      readonly armOcclusion: boolean;
    }
  | {
      readonly kind: "self-made-slab";
      readonly widthMm: number;
      readonly depthMm: number;
      readonly thicknessMm: number;
      // 模様 1 枚が覆う実物の大きさ（API の dimensions）。板の UV はこの大きさで繰り返す
      readonly textureTileMm: readonly [number, number];
    };

// 部品の寸法を測る切り方の指定（furniture-parts.ts の式で使う）。座標は家具の座標（床の中央が原点、mm）。
// 値はこのリポジトリで断面を見て決めた物で、API の値ではない
export interface Cc0PartCut {
  readonly part: PartKey;
  readonly heightMm: readonly [number, number];
  readonly xMm: readonly [number, number];
  readonly zMm: readonly [number, number];
}
const PART_KEYS: readonly PartKey[] = ["topThicknessM", "legThicknessM", "seatHeightM"];

export interface Cc0Asset {
  readonly id: string;
  readonly kind: FurnitureKind;
  readonly name: string;
  readonly authors: readonly Cc0Author[];
  readonly license: typeof CC0_SPDX;
  readonly page: string;
  readonly shape: Cc0Shape;
  readonly files: readonly Cc0File[];
  readonly partCuts: readonly Cc0PartCut[];
}

export interface Cc0Manifest {
  readonly source: string;
  readonly licenseUrl: string;
  readonly userAgent: string;
  readonly fetchedOn: string;
  readonly assets: readonly Cc0Asset[];
}

const MD5_HEX = /^[0-9a-f]{32}$/;
const SAFE_PATH = /^[A-Za-z0-9_.-]+(?:\/[A-Za-z0-9_.-]+)*$/;
const PAGE_PREFIX = "https://polyhaven.com/a/";
const URL_PREFIX = "https://dl.polyhaven.org/";

function text(fields: Fields, key: string, where: string): string {
  const value = fields[key];
  if (typeof value !== "string" || value === "") throw new TypeError(`目録の ${where}.${key} は空でない文字列で書く`);
  return value;
}

function count(fields: Fields, key: string, where: string): number {
  const value = fields[key];
  if (!isFiniteNumber(value) || value <= 0) throw new TypeError(`目録の ${where}.${key} は正の数で書く`);
  return value;
}

function list(fields: Fields, key: string, where: string): readonly unknown[] {
  const value = fields[key];
  if (!Array.isArray(value)) throw new TypeError(`目録の ${where}.${key} は配列で書く`);
  return value;
}

function numbers(values: readonly unknown[], length: number, where: string): number[] {
  if (values.length !== length || !values.every((value) => isFiniteNumber(value) && value > 0)) {
    throw new TypeError(`目録の ${where} は正の数 ${String(length)} 個で書く`);
  }
  return values.map(Number);
}

function parseFile(value: unknown, where: string): Cc0File {
  if (!isFields(value)) throw new TypeError(`目録の ${where} はオブジェクトで書く`);
  const path = text(value, "path", where);
  if (!SAFE_PATH.test(path) || path.split("/").includes("..")) throw new TypeError(`目録の ${where}.path ${path} は置き場の外を指す`);
  const role = text(value, "role", where);
  const found = FILE_ROLES.find((candidate) => candidate === role);
  if (found === undefined) throw new TypeError(`目録の ${where}.role ${role} は ${FILE_ROLES.join("・")} のどれか`);
  const url = text(value, "url", where);
  if (!url.startsWith(URL_PREFIX)) throw new TypeError(`目録の ${where}.url は ${URL_PREFIX} で始める`);
  const md5 = text(value, "md5", where);
  if (!MD5_HEX.test(md5)) throw new TypeError(`目録の ${where}.md5 は 16 進 32 桁で書く`);
  return { path, role: found, url, md5, bytes: count(value, "bytes", where) };
}

function parseShape(value: unknown, where: string): Cc0Shape {
  if (!isFields(value)) throw new TypeError(`目録の ${where} はオブジェクトで書く`);
  const kind = text(value, "kind", where);
  if (kind === "polyhaven-gltf") {
    const [x, y, z] = numbers(list(value, "dimensionsMm", where), 3, `${where}.dimensionsMm`);
    if (x === undefined || y === undefined || z === undefined) throw new TypeError(`目録の ${where}.dimensionsMm が欠けた`);
    const yaw = FRONT_YAWS.find((candidate) => candidate === value.frontYawDeg);
    if (yaw === undefined) throw new TypeError(`目録の ${where}.frontYawDeg は 0・90・180・270 のどれか`);
    const { armOcclusion } = value;
    if (typeof armOcclusion !== "boolean") throw new TypeError(`目録の ${where}.armOcclusion は true か false で書く`);
    return { kind, dimensionsMm: [x, y, z], polycount: count(value, "polycount", where), frontYawDeg: yaw, armOcclusion };
  }
  if (kind === "self-made-slab") {
    const [u, v] = numbers(list(value, "textureTileMm", where), 2, `${where}.textureTileMm`);
    if (u === undefined || v === undefined) throw new TypeError(`目録の ${where}.textureTileMm が欠けた`);
    return {
      kind,
      widthMm: count(value, "widthMm", where),
      depthMm: count(value, "depthMm", where),
      thicknessMm: count(value, "thicknessMm", where),
      textureTileMm: [u, v],
    };
  }
  throw new TypeError(`目録の ${where}.kind ${kind} は polyhaven-gltf か self-made-slab`);
}

function interval(value: unknown, where: string): readonly [number, number] {
  const pair: readonly unknown[] = Array.isArray(value) ? value : [];
  const [low, high] = pair;
  if (pair.length !== 2 || !isFiniteNumber(low) || !isFiniteNumber(high)) throw new TypeError(`目録の ${where} は数 2 個で書く`);
  if (!(low < high)) throw new TypeError(`目録の ${where} は小さい値から書く`);
  return [low, high];
}

function parsePartCut(value: unknown, where: string): Cc0PartCut {
  if (!isFields(value)) throw new TypeError(`目録の ${where} はオブジェクトで書く`);
  const partText = text(value, "part", where);
  const part = PART_KEYS.find((candidate) => candidate === partText);
  if (part === undefined) throw new TypeError(`目録の ${where}.part ${partText} は ${PART_KEYS.join("・")} のどれか`);
  return { part, heightMm: interval(value.heightMm, `${where}.heightMm`), xMm: interval(value.xMm, `${where}.xMm`), zMm: interval(value.zMm, `${where}.zMm`) };
}

function parseAuthor(value: unknown, where: string): Cc0Author {
  if (!isFields(value)) throw new TypeError(`目録の ${where} はオブジェクトで書く`);
  return { name: text(value, "name", where), role: text(value, "role", where) };
}

function parseAsset(value: unknown, index: number): Cc0Asset {
  const where = `assets[${String(index)}]`;
  if (!isFields(value)) throw new TypeError(`目録の ${where} はオブジェクトで書く`);
  const id = text(value, "id", where);
  const kindText = text(value, "kind", where);
  const kind = CC0_KINDS.find((candidate) => candidate === kindText);
  if (kind === undefined) throw new TypeError(`目録の ${where}.kind ${kindText} は家具の種類の名前でない`);
  if (value.license !== CC0_SPDX) throw new TypeError(`目録の ${where}.license は ${CC0_SPDX} だけを許す`);
  const page = text(value, "page", where);
  if (page !== `${PAGE_PREFIX}${id}`) throw new TypeError(`目録の ${where}.page は ${PAGE_PREFIX}${id}`);
  const authors = list(value, "authors", where).map((author, at) => parseAuthor(author, `${where}.authors[${String(at)}]`));
  if (authors.length === 0) throw new TypeError(`目録の ${where}.authors が空`);
  const files = list(value, "files", where).map((file, at) => parseFile(file, `${where}.files[${String(at)}]`));
  const partCuts = list(value, "partCuts", where).map((cut, at) => parsePartCut(cut, `${where}.partCuts[${String(at)}]`));
  if (new Set(partCuts.map((cut) => cut.part)).size !== partCuts.length) throw new TypeError(`目録の ${where}.partCuts に同じ部品が 2 度ある`);
  return { id, kind, name: text(value, "name", where), authors, license: CC0_SPDX, page, shape: parseShape(value.shape, `${where}.shape`), files, partCuts };
}

export function parseCc0Manifest(value: unknown): Cc0Manifest {
  if (!isFields(value)) throw new TypeError("目録は JSON のオブジェクトで書く");
  const assets = list(value, "assets", "").map(parseAsset);
  const ids = new Set(assets.map((asset) => asset.id));
  if (ids.size !== assets.length) throw new TypeError("目録の id が重なっている");
  return {
    source: text(value, "source", ""),
    licenseUrl: text(value, "licenseUrl", ""),
    userAgent: text(value, "userAgent", ""),
    fetchedOn: text(value, "fetchedOn", ""),
    assets,
  };
}

// 立体の .gltf を 1 つ返す。敷物（self-made-slab）には無いので誤りにする
export function gltfFileOf(asset: Cc0Asset): Cc0File {
  const found = asset.files.find((file) => file.role === "gltf");
  if (found === undefined) throw new Error(`${asset.id} に .gltf が無い（種類 ${asset.kind}、形 ${asset.shape.kind}）`);
  return found;
}
