// zip の目次（中央ディレクトリ）から、全部の項目の名前を読む。最初の項目を README にして、2 つ目にモデルを隠す置き方を見つけるため。
// 形は PKWARE の APPNOTE.TXT の 4.3.12 節（中央ディレクトリの項目）と 4.3.16 節（中央ディレクトリの終わりの記録）に従う。
// zip64 の大きさ（0xffffffff）は読まず、undefined を返す。そのときは、呼ぶ側が最初の項目の名前だけで見る。

const END_RECORD_MARK = 0x06054b50;
const ENTRY_MARK = 0x02014b50;
const END_RECORD_BYTES = 22;
const MAX_COMMENT_BYTES = 0xffff;
// 終わりの記録の中の、目次の大きさと位置
const DIRECTORY_SIZE_AT = 12;
const DIRECTORY_OFFSET_AT = 16;
// 目次の項目の中の、名前の長さ・付け足しの長さ・注釈の長さと、名前の位置
const NAME_LENGTH_AT = 28;
const EXTRA_LENGTH_AT = 30;
const COMMENT_LENGTH_AT = 32;
const ENTRY_HEADER_BYTES = 46;
const ZIP64_MARKER = 0xffffffff;

export interface DirectoryPlace {
  readonly offset: number;
  readonly size: number;
}

// 終わりの記録を末尾から探す。tail はファイルの末尾の最大 22 + 65535 バイト
export function findDirectory(tail: Uint8Array): DirectoryPlace | undefined {
  const view = new DataView(tail.buffer, tail.byteOffset, tail.byteLength);
  const lowest = Math.max(0, tail.length - END_RECORD_BYTES - MAX_COMMENT_BYTES);
  for (let at = tail.length - END_RECORD_BYTES; at >= lowest; at -= 1) {
    if (view.getUint32(at, true) !== END_RECORD_MARK) continue;
    const size = view.getUint32(at + DIRECTORY_SIZE_AT, true);
    const offset = view.getUint32(at + DIRECTORY_OFFSET_AT, true);
    return size === ZIP64_MARKER || offset === ZIP64_MARKER ? undefined : { offset, size };
  }
  return undefined;
}

export function readDirectoryNames(directory: Uint8Array): string[] {
  const view = new DataView(directory.buffer, directory.byteOffset, directory.byteLength);
  const decoder = new TextDecoder();
  const names: string[] = [];
  let at = 0;
  while (at + ENTRY_HEADER_BYTES <= directory.length && view.getUint32(at, true) === ENTRY_MARK) {
    const nameLength = view.getUint16(at + NAME_LENGTH_AT, true);
    const skipped = view.getUint16(at + EXTRA_LENGTH_AT, true) + view.getUint16(at + COMMENT_LENGTH_AT, true);
    names.push(decoder.decode(directory.subarray(at + ENTRY_HEADER_BYTES, at + ENTRY_HEADER_BYTES + nameLength)));
    at += ENTRY_HEADER_BYTES + nameLength + skipped;
  }
  return names;
}

export const TAIL_BYTES = END_RECORD_BYTES + MAX_COMMENT_BYTES;
