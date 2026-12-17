// JPEG の復号の試験の fixture を作る（Issue #59）。node scripts/make-jpeg-fixtures.ts で回す。python3 の Pillow が要る。
// 37×23 の絵（幅も高さもブロックの境で割り切れない）を、形を変えて 11 枚の JPEG にし、tests/fixtures/jpeg/ に置く。
// Pillow で書く 7 枚: 4:4:4・4:2:2・4:2:0・グレースケール・リスタートマーカー・Adobe の RGB・プログレッシブ（誤りの試験）。
// 自作の書き出しで書く 4 枚: 4:4:0・4:1:1・成分ごとに分けたスキャンとリスタート・グレースケールの分けたスキャン。
// 正解は Pillow で復号した画素で、reference.json に base64 で入れる。自作の復号の結果の SHA-256 も入れ、機械をまたいだ一致を見る。
import { createHash } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { decodeJpeg } from "../src/synthetic/cc0/jpeg.ts";
import { encodeBaselineJpeg, type EncoderComponent } from "./jpeg-fixture-encoder.ts";
import { pilDecode, pilSave, pilVersion, pixelDifference } from "./pil-reference.ts";

const DIR = new URL("../tests/fixtures/jpeg/", import.meta.url);
const WIDTH = 37;
const HEIGHT = 23;
const JSON_INDENT = 2;

// 横の色の段、縦の明るさの段、斜めの縞、真ん中の円。色の境が多いと、色差の拡大の違いが出やすい
function testImage(): Uint8Array {
  const rgb = new Uint8Array(WIDTH * HEIGHT * 3);
  for (let y = 0; y < HEIGHT; y += 1) {
    for (let x = 0; x < WIDTH; x += 1) {
      const at = (y * WIDTH + x) * 3;
      const inDisc = (x - 18) ** 2 + (y - 11) ** 2 < 36;
      const stripe = (x + y) % 6 < 3;
      rgb[at] = inDisc ? 230 : Math.round((x * 255) / (WIDTH - 1));
      rgb[at + 1] = inDisc ? 40 : stripe ? 200 : Math.round((y * 255) / (HEIGHT - 1));
      rgb[at + 2] = inDisc ? 60 : (x * 7 + y * 13) % 256;
    }
  }
  return rgb;
}

function toGray(rgb: Uint8Array): Uint8Array {
  return Uint8Array.from({ length: WIDTH * HEIGHT }, (_, i) =>
    Math.round(0.299 * (rgb[i * 3] ?? 0) + 0.587 * (rgb[i * 3 + 1] ?? 0) + 0.114 * (rgb[i * 3 + 2] ?? 0)),
  );
}

interface PilFixture {
  readonly name: string;
  readonly mode: "RGB" | "L";
  readonly options: Readonly<Record<string, unknown>>;
}
interface OwnFixture {
  readonly name: string;
  readonly gray: boolean;
  readonly components: readonly EncoderComponent[];
  readonly interleaved: boolean;
  readonly restartInterval: number;
}

const PIL_FIXTURES: readonly PilFixture[] = [
  { name: "pil-444.jpg", mode: "RGB", options: { quality: 90, subsampling: 0 } },
  { name: "pil-422.jpg", mode: "RGB", options: { quality: 90, subsampling: 1 } },
  { name: "pil-420.jpg", mode: "RGB", options: { quality: 75, subsampling: 2 } },
  { name: "pil-gray.jpg", mode: "L", options: { quality: 85 } },
  { name: "pil-420-restart.jpg", mode: "RGB", options: { quality: 80, subsampling: 2, restart_marker_blocks: 3 } },
  { name: "pil-adobe-rgb.jpg", mode: "RGB", options: { quality: 90, subsampling: 0, keep_rgb: true } },
  { name: "pil-progressive.jpg", mode: "RGB", options: { quality: 80, progressive: true } },
];
const YCC = (y: readonly [number, number]): EncoderComponent[] => [
  { id: 1, h: y[0], v: y[1] },
  { id: 2, h: 1, v: 1 },
  { id: 3, h: 1, v: 1 },
];
const OWN_FIXTURES: readonly OwnFixture[] = [
  { name: "own-440.jpg", gray: false, components: YCC([1, 2]), interleaved: true, restartInterval: 0 },
  { name: "own-411.jpg", gray: false, components: YCC([4, 1]), interleaved: true, restartInterval: 0 },
  { name: "own-420-separate-scans-restart.jpg", gray: false, components: YCC([2, 2]), interleaved: false, restartInterval: 2 },
  { name: "own-gray-restart.jpg", gray: true, components: [{ id: 1, h: 1, v: 1 }], interleaved: false, restartInterval: 4 },
];
// プログレッシブは復号せず、誤りで止まることを見る
const PROGRESSIVE = "pil-progressive.jpg";

const rgb = testImage();
for (const fixture of PIL_FIXTURES) pilSave(rgb, WIDTH, HEIGHT, fixture.mode, fileURLToPath(new URL(fixture.name, DIR)), fixture.options);
for (const fixture of OWN_FIXTURES) {
  const bytes = encodeBaselineJpeg({
    widthPx: WIDTH,
    heightPx: HEIGHT,
    pixels: fixture.gray ? toGray(rgb) : rgb,
    components: fixture.components,
    interleaved: fixture.interleaved,
    restartInterval: fixture.restartInterval,
    quality: 85,
  });
  writeFileSync(new URL(fixture.name, DIR), bytes);
}

const entries: Record<string, unknown> = {};
for (const name of [...PIL_FIXTURES, ...OWN_FIXTURES].map((fixture) => fixture.name).filter((name) => name !== PROGRESSIVE)) {
  const path = fileURLToPath(new URL(name, DIR));
  const reference = pilDecode(path);
  const decoded = decodeJpeg(readFileSync(path));
  const difference = pixelDifference(decoded.data, reference.data);
  entries[name] = {
    channels: decoded.channels,
    pilMode: reference.mode,
    decodedSha256: createHash("sha256").update(decoded.data).digest("hex"),
    pilPixelsBase64: Buffer.from(reference.data).toString("base64"),
  };
  process.stdout.write(`${name}: Pillow との差 最大 ${String(difference.max)}、平均 ${difference.mean.toFixed(4)}、違う値 ${String(difference.differing)} 個\n`);
}
const reference = {
  description: "JPEG の復号の試験の正解（Issue #59）。scripts/make-jpeg-fixtures.ts が書く。pilPixelsBase64 は Pillow で復号した画素、decodedSha256 は自作の復号の結果",
  pil: pilVersion(),
  widthPx: WIDTH,
  heightPx: HEIGHT,
  progressive: PROGRESSIVE,
  fixtures: entries,
};
writeFileSync(new URL("reference.json", DIR), `${JSON.stringify(reference, null, JSON_INDENT)}\n`);
process.stdout.write(`書いた: ${fileURLToPath(DIR)}（JPEG ${String(PIL_FIXTURES.length + OWN_FIXTURES.length)} 枚と reference.json）\n`);
