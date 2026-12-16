// 写真を PNG に書く。部品を足さず、圧縮は node:zlib の deflate、検査の値は node:zlib の crc32 を使う。
// 形は 8 bit の RGB（色の種類 2）で、行の頭の絞り込みは全部 0（そのまま）にする。
import { crc32, deflateSync } from "node:zlib";
import type { Photo } from "../src/synthetic/room-types.ts";

const SIGNATURE = Uint8Array.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
const BIT_DEPTH = 8;
const COLOR_TYPE_RGB = 2;
const RGB_CHANNELS = 3;
const HEADER_BYTES = 13;
// IHDR の中の位置。幅（4 バイト）と高さ（4 バイト）の後に、色の深さと色の種類が 1 バイトずつ並ぶ
const BIT_DEPTH_OFFSET = 8;
const COLOR_TYPE_OFFSET = 9;
const UINT32_BYTES = 4;
const FILTER_NONE = 0;

function chunk(type: string, body: Uint8Array): Buffer {
  const typeAndBody = Buffer.concat([Buffer.from(type, "latin1"), body]);
  const length = Buffer.alloc(UINT32_BYTES);
  length.writeUInt32BE(body.length);
  const checksum = Buffer.alloc(UINT32_BYTES);
  checksum.writeUInt32BE(crc32(typeAndBody));
  return Buffer.concat([length, typeAndBody, checksum]);
}

export function encodePng(photo: Photo): Uint8Array {
  const header = Buffer.alloc(HEADER_BYTES);
  header.writeUInt32BE(photo.widthPx, 0);
  header.writeUInt32BE(photo.heightPx, UINT32_BYTES);
  header.writeUInt8(BIT_DEPTH, BIT_DEPTH_OFFSET);
  header.writeUInt8(COLOR_TYPE_RGB, COLOR_TYPE_OFFSET);
  // 残りの 3 バイト（圧縮・絞り込み・飛び越しの方式）は、どれも 0 が標準
  const rowBytes = photo.widthPx * RGB_CHANNELS;
  const filtered = Buffer.alloc((rowBytes + 1) * photo.heightPx);
  for (let row = 0; row < photo.heightPx; row += 1) {
    filtered[row * (rowBytes + 1)] = FILTER_NONE;
    filtered.set(photo.rgb.subarray(row * rowBytes, (row + 1) * rowBytes), row * (rowBytes + 1) + 1);
  }
  return Buffer.concat([SIGNATURE, chunk("IHDR", header), chunk("IDAT", deflateSync(filtered)), chunk("IEND", new Uint8Array())]);
}
