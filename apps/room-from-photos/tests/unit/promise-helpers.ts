// 約束の検査の単体の試験が使う、偽の入力を作る関数。バイト列、zip のファイル、決まりの JSON の読み込み。
import { readFileSync } from "node:fs";
import type { FileHead } from "../../scripts/promises/model-signatures.ts";
import { parsePromisePolicy } from "../../scripts/promises/promise-policy.ts";

const APP_DIR = new URL("../../", import.meta.url);
// zip の形（PKWARE の APPNOTE.TXT）。項目の頭・目次の項目・終わりの記録の印と大きさ
const LOCAL_MARK = 0x04034b50;
const ENTRY_MARK = 0x02014b50;
const END_MARK = 0x06054b50;
const LOCAL_BYTES = 30;
const ENTRY_BYTES = 46;
const END_BYTES = 22;
const LOCAL_SIZES_AT = [18, 22];
const LOCAL_NAME_LENGTH_AT = 26;
const ENTRY_SIZES_AT = [20, 24];
const ENTRY_NAME_LENGTH_AT = 28;
const ENTRY_OFFSET_AT = 42;
const END_COUNTS_AT = [8, 10];
const END_SIZE_AT = 12;
const END_OFFSET_AT = 16;

export const readAppJson = (relativePath: string): unknown => JSON.parse(readFileSync(new URL(relativePath, APP_DIR), "utf8"));
export const POLICY = parsePromisePolicy(readAppJson("config/parts-policy.json"));

export function bytes(...parts: readonly (string | readonly number[] | Uint8Array)[]): Uint8Array {
  // 文字列は 1 文字を 1 バイトにする（ここで使うのは 0x00〜0xff の文字だけ）
  const numbers = parts.flatMap((part) =>
    typeof part === "string" ? Array.from({ length: part.length }, (_, index) => part.charCodeAt(index)) : [...part],
  );
  return Uint8Array.from(numbers);
}

export function fileHead(path: string, head: Uint8Array, content?: Uint8Array): FileHead {
  return { path, size: head.length, head, ...(content === undefined ? {} : { content }) };
}

function header(length: number, mark: number, fields: readonly (readonly [number, number, 16 | 32])[]): Uint8Array {
  const block = new Uint8Array(length);
  const view = new DataView(block.buffer);
  view.setUint32(0, mark, true);
  for (const [at, value, width] of fields) {
    if (width === 16) view.setUint16(at, value, true);
    else view.setUint32(at, value, true);
  }
  return block;
}

// 縮めずに入れた zip。項目の頭、目次、終わりの記録の 3 つを持つ
export function zipFile(entries: readonly { readonly name: string; readonly data: Uint8Array }[]): Uint8Array {
  const locals: Uint8Array[] = [];
  const directory: Uint8Array[] = [];
  let offset = 0;
  for (const entry of entries) {
    const name = bytes(entry.name);
    const sizes = (at: readonly number[]): (readonly [number, number, 32])[] => at.map((place) => [place, entry.data.length, 32] as const);
    const local = bytes(header(LOCAL_BYTES, LOCAL_MARK, [...sizes(LOCAL_SIZES_AT), [LOCAL_NAME_LENGTH_AT, name.length, 16]]), name, entry.data);
    const central = header(ENTRY_BYTES, ENTRY_MARK, [...sizes(ENTRY_SIZES_AT), [ENTRY_NAME_LENGTH_AT, name.length, 16], [ENTRY_OFFSET_AT, offset, 32]]);
    locals.push(local);
    directory.push(bytes(central, name));
    offset += local.length;
  }
  const directorySize = directory.reduce((total, part) => total + part.length, 0);
  const counts = END_COUNTS_AT.map((at) => [at, entries.length, 16] as const);
  const end = header(END_BYTES, END_MARK, [...counts, [END_SIZE_AT, directorySize, 32], [END_OFFSET_AT, offset, 32]]);
  return bytes(...locals, ...directory, end);
}
