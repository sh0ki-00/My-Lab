// 写真を PNG に書く関数（Issue #58 で人が写真を見るための道具）。node:zlib で戻して、画素と検査の値を確かめる。
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { crc32, inflateSync } from "node:zlib";
import { encodePng } from "../../scripts/png-encode.ts";

const SIGNATURE = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a];
const LENGTH_BYTES = 4;
const TYPE_BYTES = 4;
const CRC_BYTES = 4;

interface Chunk {
  readonly type: string;
  readonly body: Buffer;
  readonly isCrcValid: boolean;
}

const readChunks = (png: Buffer): Chunk[] => {
  const chunks: Chunk[] = [];
  let offset = SIGNATURE.length;
  while (offset < png.length) {
    const length = png.readUInt32BE(offset);
    const typeAndBody = png.subarray(offset + LENGTH_BYTES, offset + LENGTH_BYTES + TYPE_BYTES + length);
    const storedCrc = png.readUInt32BE(offset + LENGTH_BYTES + TYPE_BYTES + length);
    chunks.push({
      type: typeAndBody.subarray(0, TYPE_BYTES).toString("latin1"),
      body: typeAndBody.subarray(TYPE_BYTES),
      isCrcValid: crc32(typeAndBody) === storedCrc,
    });
    offset += LENGTH_BYTES + TYPE_BYTES + length + CRC_BYTES;
  }
  return chunks;
};

describe("PNG に書く", () => {
  const photo = { widthPx: 2, heightPx: 2, rgb: Uint8Array.from([255, 0, 0, 0, 255, 0, 0, 0, 255, 10, 20, 30]) };
  const png = Buffer.from(encodePng(photo));

  it("PNG の印で始まり、IHDR・IDAT・IEND の順で、検査の値が合う", () => {
    assert.deepEqual([...png.subarray(0, SIGNATURE.length)], SIGNATURE);
    const chunks = readChunks(png);
    assert.deepEqual(
      chunks.map((chunk) => chunk.type),
      ["IHDR", "IDAT", "IEND"],
    );
    assert.ok(chunks.every((chunk) => chunk.isCrcValid));
  });

  it("IHDR に幅・高さ・8 bit の RGB が入り、IDAT を戻すと行ごとの画素になる", () => {
    const [header, data] = readChunks(png);
    assert.ok(header !== undefined && data !== undefined);
    assert.equal(header.body.readUInt32BE(0), 2);
    assert.equal(header.body.readUInt32BE(4), 2);
    assert.deepEqual([...header.body.subarray(8)], [8, 2, 0, 0, 0]);
    // 行の頭の 1 バイトは絞り込みの種類で、0（そのまま）
    assert.deepEqual([...inflateSync(data.body)], [0, 255, 0, 0, 0, 255, 0, 0, 0, 0, 255, 10, 20, 30]);
  });
});
