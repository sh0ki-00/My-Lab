// 本物の CC0 の家具 21 個を全部読み、数を測って表にする（Issue #59）。先に npm run fetch:furniture を回す。
//   node scripts/cc0-furniture-report.ts                   面の数・模様の数・外形の寸法の差・JPEG の Pillow との差を出す（python3 の Pillow が要る）
//   node scripts/cc0-furniture-report.ts --no-pil          Pillow と比べず、自作の復号だけを回す
//   node scripts/cc0-furniture-report.ts --write-digests   自作の復号の結果の SHA-256 を tests/fixtures/cc0-texture-digests.json に書く
import { createHash } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import { parseArgs } from "node:util";
import { decodeJpeg } from "../src/synthetic/cc0/jpeg.ts";
import { triangleCount } from "../src/synthetic/cc0/model.ts";
import { assertCc0CacheReady, cachedPath, loadCc0Model, readCc0Manifest } from "./cc0-furniture-cache.ts";
import { pilDecode, pilVersion, pixelDifference } from "./pil-reference.ts";

const DIGESTS_PATH = new URL("../tests/fixtures/cc0-texture-digests.json", import.meta.url);
const MM_PER_M = 1000;
const JSON_INDENT = 2;
const DIGITS = 3;

const { values } = parseArgs({ options: { "no-pil": { type: "boolean", default: false }, "write-digests": { type: "boolean", default: false } } });
const withPil = !values["no-pil"];
const manifest = readCc0Manifest();
assertCc0CacheReady(manifest);
const out = (line: string): void => {
  process.stdout.write(`${line}\n`);
};

out("| id | 種類 | 三角形 | API の polycount | 頂点 | プリミティブ | 材質 | 画像の参照 | 模様のファイル | 幅 X の差 mm | 奥行き Z の差 mm | 高さ Y の差 mm |");
out("|---|---|---|---|---|---|---|---|---|---|---|---|");
for (const asset of manifest.assets) {
  const model = loadCc0Model(asset);
  const size = {
    x: (model.bounds.max.x - model.bounds.min.x) * MM_PER_M,
    y: (model.bounds.max.y - model.bounds.min.y) * MM_PER_M,
    z: (model.bounds.max.z - model.bounds.min.z) * MM_PER_M,
  };
  const api =
    asset.shape.kind === "polyhaven-gltf"
      ? { x: asset.shape.dimensionsMm[0], z: asset.shape.dimensionsMm[1], y: asset.shape.dimensionsMm[2], polycount: String(asset.shape.polycount) }
      : { x: asset.shape.widthMm, z: asset.shape.depthMm, y: asset.shape.thicknessMm, polycount: "（板）" };
  const vertices = model.primitives.reduce((sum, primitive) => sum + primitive.positions.length / 3, 0);
  out(
    [
      "",
      asset.id,
      asset.kind,
      String(triangleCount(model.primitives)),
      api.polycount,
      String(vertices),
      String(model.primitives.length),
      String(model.materials.length),
      String(model.images.length),
      String(new Set(model.images.map((image) => image.uri)).size),
      (size.x - api.x).toFixed(DIGITS),
      (size.z - api.z).toFixed(DIGITS),
      (size.y - api.y).toFixed(DIGITS),
      "",
    ].join(" | ").trim(),
  );
}

if (withPil) out(`\n独立した復号: Pillow ${pilVersion()}`);
out("\n| ファイル | 大きさ | 成分 | 自作の復号 ms | Pillow との差の最大 | 平均 | 違う値の数 |");
out("|---|---|---|---|---|---|---|");
const digests: Record<string, unknown> = {};
let worstMax = 0;
let meanSum = 0;
let differingTotal = 0;
let valuesTotal = 0;
let decodeMs = 0;
let images = 0;
for (const asset of manifest.assets) {
  for (const file of asset.files.filter((candidate) => candidate.path.endsWith(".jpg"))) {
    const path = cachedPath(asset, file);
    const started = performance.now();
    const decoded = decodeJpeg(readFileSync(path));
    const elapsed = performance.now() - started;
    decodeMs += elapsed;
    images += 1;
    digests[`${asset.id}/${file.path}`] = {
      widthPx: decoded.widthPx,
      heightPx: decoded.heightPx,
      channels: decoded.channels,
      sha256: createHash("sha256").update(decoded.data).digest("hex"),
    };
    let cells = ["—", "—", "—"];
    if (withPil) {
      const difference = pixelDifference(decoded.data, pilDecode(path).data);
      worstMax = Math.max(worstMax, difference.max);
      meanSum += difference.mean * decoded.data.length;
      differingTotal += difference.differing;
      valuesTotal += decoded.data.length;
      cells = [String(difference.max), difference.mean.toFixed(4), String(difference.differing)];
    }
    out(`| ${asset.id}/${file.path} | ${String(decoded.widthPx)}×${String(decoded.heightPx)} | ${String(decoded.channels)} | ${elapsed.toFixed(0)} | ${cells.join(" | ")} |`);
  }
}
out(`\nJPEG ${String(images)} 枚、自作の復号の合計 ${decodeMs.toFixed(0)} ms`);
if (withPil) {
  out(`Pillow との差: 最大 ${String(worstMax)}、全部の値の平均 ${(meanSum / valuesTotal).toFixed(4)}、違う値 ${String(differingTotal)} / ${String(valuesTotal)} 個`);
}
if (values["write-digests"]) {
  const body = { description: "本物の CC0 の家具の模様を自作の復号で戻した画素の SHA-256（Issue #59）。scripts/cc0-furniture-report.ts --write-digests が書く", textures: digests };
  writeFileSync(DIGESTS_PATH, `${JSON.stringify(body, null, JSON_INDENT)}\n`);
  out(`書いた: ${DIGESTS_PATH.pathname}`);
}
