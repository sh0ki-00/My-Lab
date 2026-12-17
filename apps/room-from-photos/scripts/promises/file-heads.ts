// 置き場の下の全部のファイルについて、道と大きさと先頭の HEAD_BYTES バイトを読む。リンクは追わない（node_modules/.bin の重なりを避ける）。
// file: で入れた部品の中身は node_modules の外にあるので、呼ぶ側がリンクの先の置き場を relativeDirs に足す。
// zip のファイルは目次の全部の名前も読む。wholeFileDirs の下のファイル（配る dist）は、埋め込んだ印を探すために中身の全部も読む。
import { closeSync, existsSync, openSync, readdirSync, readFileSync, readSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { HEAD_BYTES, type FileHead } from "./model-signatures.ts";
import { findDirectory, readDirectoryNames, TAIL_BYTES } from "./zip-directory.ts";

const ZIP_MARK = [0x50, 0x4b, 0x03, 0x04];

function readRange(path: string, start: number, length: number): Uint8Array {
  const bytes = new Uint8Array(Math.max(0, length));
  const descriptor = openSync(path, "r");
  try {
    readSync(descriptor, bytes, 0, bytes.length, start);
  } finally {
    closeSync(descriptor);
  }
  return bytes;
}

function readZipNames(path: string, head: Uint8Array, size: number): readonly string[] | undefined {
  if (!ZIP_MARK.every((byte, index) => head[index] === byte)) return undefined;
  const tailStart = Math.max(0, size - TAIL_BYTES);
  const place = findDirectory(readRange(path, tailStart, size - tailStart));
  if (place === undefined || place.offset + place.size > size) return undefined;
  return readDirectoryNames(readRange(path, place.offset, place.size));
}

function isUnder(path: string, dirs: readonly string[]): boolean {
  return dirs.some((dir) => path === dir || path.startsWith(`${dir}/`));
}

export function readFileHeads(rootDir: string, relativeDirs: readonly string[], wholeFileDirs: readonly string[] = []): FileHead[] {
  const heads: FileHead[] = [];
  for (const relativeDir of relativeDirs) {
    const dir = join(rootDir, relativeDir);
    if (!existsSync(dir)) continue;
    for (const entry of readdirSync(dir, { recursive: true, withFileTypes: true })) {
      if (!entry.isFile()) continue;
      const absolute = join(entry.parentPath, entry.name);
      const path = relative(rootDir, absolute);
      const { size } = statSync(absolute);
      const head = readRange(absolute, 0, Math.min(size, HEAD_BYTES));
      const zipNames = readZipNames(absolute, head, size);
      heads.push({
        path,
        size,
        head,
        ...(zipNames === undefined ? {} : { zipNames }),
        ...(isUnder(path, wholeFileDirs) ? { content: readFileSync(absolute) } : {}),
      });
    }
  }
  return heads;
}
