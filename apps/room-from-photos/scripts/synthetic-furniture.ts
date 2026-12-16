// 作り物の家具の絵と正解を、種から作り直して書き出す（Issue #59）。絵はリポジトリに入れず、要約値だけを置く。
//   node scripts/synthetic-furniture.ts --out <置き場>        21 個の 8 方向の PNG と正解の JSON、偽物の PNG と一覧の JSON を書く
//   node scripts/synthetic-furniture.ts --out <置き場> --maps 正解の絵（色・面の向き）の PNG も書く
//   node scripts/synthetic-furniture.ts --write-digests       tests/fixtures の要約値を書き直す（描き方を変えたときだけ）
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { parseArgs } from "node:util";
import { FURNITURE_CATALOG } from "../src/synthetic/furniture-catalog.ts";
import { buildFakeFurniture, listFurnitureFakes, renderFakeView, type FakeFurniture } from "../src/synthetic/furniture-fakes.ts";
import { buildFurnitureTruth } from "../src/synthetic/furniture-generator.ts";
import { renderFurnitureView } from "../src/synthetic/furniture-render.ts";
import type { FurnitureTruth, TruthMaps } from "../src/synthetic/furniture-types.ts";
import type { Photo } from "../src/synthetic/room-types.ts";
import { encodePng } from "./png-encode.ts";
import { photoDigest } from "./photo-digest.ts";

const DIGESTS_PATH = new URL("../tests/fixtures/synthetic-furniture-digests.json", import.meta.url);
const JSON_INDENT = 2;
const MAX_CHANNEL = 255;
const HALF = 0.5;
// 正解の絵は、色と面の向きの 2 枚
const MAP_FILES_PER_VIEW = 2;

const truths = (): FurnitureTruth[] => FURNITURE_CATALOG.map((entry) => buildFurnitureTruth(entry));

function buildFakes(sources: readonly FurnitureTruth[]): FakeFurniture[] {
  return listFurnitureFakes(sources).map((entry) => {
    const source = sources.find((truth) => truth.id === entry.sourceId);
    if (source === undefined) throw new Error(`一覧に無い元の家具 ${entry.sourceId}`);
    return buildFakeFurniture(entry, source);
  });
}

// 面の向き（-1〜1）を、色（0〜255）に直して絵にする
function normalPhoto(maps: TruthMaps, base: Photo): Photo {
  const rgb = new Uint8Array(base.rgb.length);
  maps.normals.forEach((value, index) => {
    rgb[index] = Math.round((value * HALF + HALF) * MAX_CHANNEL);
  });
  return { widthPx: base.widthPx, heightPx: base.heightPx, rgb };
}

// 書いたファイルの数を返す
function writeTruth(directory: string, truth: FurnitureTruth, withMaps: boolean): number {
  writeFileSync(join(directory, `${truth.id}.json`), `${JSON.stringify(truth, null, JSON_INDENT)}\n`);
  let written = 1;
  for (const view of truth.views) {
    const { photo, maps } = renderFurnitureView(truth, view.index, { withMaps });
    writeFileSync(join(directory, `${truth.id}-${String(view.index)}.png`), encodePng(photo));
    written += 1;
    if (maps === null) continue;
    const albedo: Photo = { widthPx: photo.widthPx, heightPx: photo.heightPx, rgb: maps.albedo };
    writeFileSync(join(directory, `${truth.id}-${String(view.index)}-albedo.png`), encodePng(albedo));
    writeFileSync(join(directory, `${truth.id}-${String(view.index)}-normal.png`), encodePng(normalPhoto(maps, photo)));
    written += MAP_FILES_PER_VIEW;
  }
  return written;
}

function writeDigests(): void {
  const sources = truths();
  const real = sources.map((truth) => [truth.id, truth.views.map((view) => photoDigest(renderFurnitureView(truth, view.index).photo))] as const);
  const fake = buildFakes(sources).map((one) => [one.entry.id, one.scene.views.map((view) => photoDigest(renderFakeView(one, view.index).photo))] as const);
  const digests = Object.fromEntries([...real, ...fake]);
  writeFileSync(DIGESTS_PATH, `${JSON.stringify(digests, null, JSON_INDENT)}\n`);
  process.stdout.write(`要約値を ${String(Object.keys(digests).length)} 組（1 組 8 方向）書いた: ${DIGESTS_PATH.pathname}\n`);
}

function writeAll(directory: string, withMaps: boolean): void {
  mkdirSync(directory, { recursive: true });
  const sources = truths();
  let files = 0;
  for (const truth of sources) files += writeTruth(directory, truth, withMaps);
  const fakes = buildFakes(sources);
  for (const fake of fakes) {
    for (const view of fake.scene.views) {
      writeFileSync(join(directory, `${fake.entry.id}-${String(view.index)}.png`), encodePng(renderFakeView(fake, view.index).photo));
      files += 1;
    }
  }
  writeFileSync(join(directory, "fakes.json"), `${JSON.stringify(fakes.map((fake) => fake.entry), null, JSON_INDENT)}\n`);
  files += 1;
  process.stdout.write(`家具 ${String(sources.length)} 個と偽物 ${String(fakes.length)} 個の絵と正解、${String(files)} 個のファイルを書いた: ${directory}\n`);
}

function main(): void {
  const { values } = parseArgs({
    options: { out: { type: "string" }, maps: { type: "boolean", default: false }, "write-digests": { type: "boolean", default: false } },
  });
  if (values["write-digests"]) {
    writeDigests();
    return;
  }
  if (values.out === undefined) throw new Error("--out <置き場> か --write-digests を付ける");
  writeAll(values.out, values.maps);
}

main();
