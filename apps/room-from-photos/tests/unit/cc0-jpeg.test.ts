// Issue #59: 自作のベースラインの JPEG の復号を、小さな fixture で確かめる。置き場（.cache）が無くても回る。
// 正解は Pillow（libjpeg-turbo）で復号した画素で、scripts/make-jpeg-fixtures.ts が tests/fixtures/jpeg/reference.json に書いた。
// 差は依頼の目安（最大 3 以内、平均 0.5 以内）で見る。自作の復号の SHA-256 も記録と比べ、機械をまたいで同じ画素になることを見る。
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";
import { JpegError, decodeJpeg, toRgb } from "../../src/synthetic/cc0/jpeg.ts";
import { isFields } from "../../src/shared/narrow.ts";

const DIR = new URL("../fixtures/jpeg/", import.meta.url);
const MAX_LIMIT = 3;
const MEAN_LIMIT = 0.5;
// fixture の形の内訳。名前は make-jpeg-fixtures.ts と同じ
const EXPECTED = [
  "pil-444.jpg",
  "pil-422.jpg",
  "pil-420.jpg",
  "pil-gray.jpg",
  "pil-420-restart.jpg",
  "pil-adobe-rgb.jpg",
  "own-440.jpg",
  "own-411.jpg",
  "own-420-separate-scans-restart.jpg",
  "own-gray-restart.jpg",
];

interface Entry {
  readonly channels: number;
  readonly decodedSha256: string;
  readonly pil: Buffer;
}

function readReference(): { readonly widthPx: number; readonly heightPx: number; readonly progressive: string; readonly entries: Map<string, Entry> } {
  const parsed: unknown = JSON.parse(readFileSync(new URL("reference.json", DIR), "utf8"));
  assert.ok(isFields(parsed) && isFields(parsed.fixtures));
  const entries = new Map<string, Entry>();
  for (const [name, value] of Object.entries(parsed.fixtures)) {
    assert.ok(isFields(value) && typeof value.pilPixelsBase64 === "string" && typeof value.decodedSha256 === "string" && typeof value.channels === "number");
    entries.set(name, { channels: value.channels, decodedSha256: value.decodedSha256, pil: Buffer.from(value.pilPixelsBase64, "base64") });
  }
  assert.ok(typeof parsed.widthPx === "number" && typeof parsed.heightPx === "number" && typeof parsed.progressive === "string");
  return { widthPx: parsed.widthPx, heightPx: parsed.heightPx, progressive: parsed.progressive, entries };
}

const reference = readReference();
const read = (name: string): Buffer => readFileSync(new URL(name, DIR));

describe("ベースラインの JPEG の復号", () => {
  it("fixture は 10 枚あり、4:4:4・4:2:2・4:2:0・4:4:0・4:1:1・グレースケール・リスタート・分けたスキャン・Adobe の RGB を含む", () => {
    assert.deepEqual([...reference.entries.keys()].sort(), [...EXPECTED].sort());
  });

  for (const name of EXPECTED) {
    it(`${name} を Pillow と最大 ${String(MAX_LIMIT)}・平均 ${String(MEAN_LIMIT)} 以内で戻し、記録と同じ画素にする`, () => {
      const entry = reference.entries.get(name);
      assert.ok(entry !== undefined);
      const image = decodeJpeg(read(name));
      assert.equal(image.widthPx, reference.widthPx);
      assert.equal(image.heightPx, reference.heightPx);
      assert.equal(image.channels, entry.channels);
      assert.equal(image.data.length, entry.pil.length);
      let max = 0;
      let sum = 0;
      image.data.forEach((value, index) => {
        const diff = Math.abs(value - (entry.pil[index] ?? 0));
        max = Math.max(max, diff);
        sum += diff;
      });
      assert.ok(max <= MAX_LIMIT, `最大の差 ${String(max)}`);
      assert.ok(sum / image.data.length <= MEAN_LIMIT, `平均の差 ${String(sum / image.data.length)}`);
      assert.equal(createHash("sha256").update(image.data).digest("hex"), entry.decodedSha256);
    });
  }

  it("プログレッシブの JPEG は、プログレッシブと分かる誤りで止まる", () => {
    assert.throws(
      () => decodeJpeg(read(reference.progressive)),
      (error: unknown) => error instanceof JpegError && error.message.includes("プログレッシブ"),
    );
  });

  it("JPEG でない中身と、途中で切れた JPEG は誤りで止まる", () => {
    assert.throws(() => decodeJpeg(Uint8Array.from([0x89, 0x50, 0x4e, 0x47])), JpegError);
    const whole = read("pil-420.jpg");
    assert.throws(() => decodeJpeg(whole.subarray(0, 200)), JpegError);
  });

  it("グレースケールを RGB に広げると、3 つの値がそろう", () => {
    const gray = decodeJpeg(read("pil-gray.jpg"));
    const rgb = toRgb(gray);
    assert.equal(rgb.length, gray.data.length * 3);
    gray.data.forEach((value, index) => {
      assert.deepEqual([rgb[index * 3], rgb[index * 3 + 1], rgb[index * 3 + 2]], [value, value, value]);
    });
  });
});
