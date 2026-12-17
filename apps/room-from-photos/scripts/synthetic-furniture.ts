// 作り物の家具の絵と正解を、本物の CC0 の立体と種から作り直して書き出す（Issue #59）。絵はリポジトリに入れず、要約値だけを置く。
//   node scripts/synthetic-furniture.ts --out <置き場>          21 個の 8 方向の PNG と正解の JSON、偽物の PNG と一覧の JSON を書く
//   node scripts/synthetic-furniture.ts --out <置き場> --maps   正解の絵（基本色・面の向き・粗さ）の PNG も書く
//   node scripts/synthetic-furniture.ts --write-digests         tests/fixtures の要約値を書き直す（描き方を変えたときだけ）
//   node scripts/synthetic-furniture.ts --check-determinism     本物と偽物の全部を、作り直して 2 回描き、違う画素と記録した要約値を比べる。
//                                                               描いた絵の写った画素が、輪郭の正解と 1 画素も違わないことも見る
// 置き場（.cache/cc0-furniture/）が無いときは、npm run fetch:furniture を先に回す。
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { parseArgs } from "node:util";
import { renderFakeView, type FakeFurniture } from "../src/synthetic/furniture-fakes.ts";
import type { BuiltFurniture } from "../src/synthetic/furniture-generator.ts";
import { maskFromSilhouette, renderFurnitureView } from "../src/synthetic/furniture-render.ts";
import type { FurnitureRender, FurnitureScene, TruthMaps } from "../src/synthetic/furniture-types.ts";
import type { Photo } from "../src/synthetic/room-types.ts";
import { isFields } from "../src/shared/narrow.ts";
import { buildAllFurniture, buildFakes } from "./furniture-sources.ts";
import { encodePng } from "./png-encode.ts";
import { photoDigest } from "./photo-digest.ts";

const DIGESTS_PATH = new URL("../tests/fixtures/synthetic-furniture-digests.json", import.meta.url);
const JSON_INDENT = 2;
const MAX_CHANNEL = 255;
const HALF = 0.5;
const RGB = 3;
// 正解の絵は、基本色・面の向き・粗さの 3 枚
const MAP_FILES_PER_VIEW = 3;

// 面の向き（-1〜1）を、色（0〜255）に直して絵にする
function normalPhoto(maps: TruthMaps, base: Photo): Photo {
  const rgb = new Uint8Array(base.rgb.length);
  maps.normals.forEach((value, index) => {
    rgb[index] = maps.materialIndex[Math.floor(index / RGB)] === MAX_CHANNEL ? MAX_CHANNEL : Math.round((value * HALF + HALF) * MAX_CHANNEL);
  });
  return { widthPx: base.widthPx, heightPx: base.heightPx, rgb };
}

// 基本色の正解の絵。家具の外は、ほかの 2 枚と同じく白にする
function albedoPhoto(maps: TruthMaps, base: Photo): Photo {
  const rgb = new Uint8Array(base.rgb.length).fill(MAX_CHANNEL);
  maps.materialIndex.forEach((material, pixel) => {
    if (material !== MAX_CHANNEL) rgb.set(maps.albedo.subarray(pixel * RGB, pixel * RGB + RGB), pixel * RGB);
  });
  return { widthPx: base.widthPx, heightPx: base.heightPx, rgb };
}

// 粗さ（0〜1）を灰色の絵にする。家具の外は白
function roughnessPhoto(maps: TruthMaps, base: Photo): Photo {
  const rgb = new Uint8Array(base.rgb.length).fill(MAX_CHANNEL);
  maps.roughness.forEach((value, pixel) => {
    if (maps.materialIndex[pixel] === MAX_CHANNEL) return;
    rgb.fill(Math.round(Math.min(1, Math.max(0, value)) * MAX_CHANNEL), pixel * RGB, pixel * RGB + RGB);
  });
  return { widthPx: base.widthPx, heightPx: base.heightPx, rgb };
}

// 書いたファイルの数を返す
function writeTruth(directory: string, built: BuiltFurniture, withMaps: boolean): number {
  const { truth, scene } = built;
  writeFileSync(join(directory, `${truth.id}.json`), `${JSON.stringify(truth, null, JSON_INDENT)}\n`);
  let written = 1;
  for (const view of truth.views) {
    const { photo, maps } = renderFurnitureView(scene, view.index, { withMaps });
    writeFileSync(join(directory, `${truth.id}-${String(view.index)}.png`), encodePng(photo));
    written += 1;
    if (maps === null) continue;
    writeFileSync(join(directory, `${truth.id}-${String(view.index)}-albedo.png`), encodePng(albedoPhoto(maps, photo)));
    writeFileSync(join(directory, `${truth.id}-${String(view.index)}-normal.png`), encodePng(normalPhoto(maps, photo)));
    writeFileSync(join(directory, `${truth.id}-${String(view.index)}-roughness.png`), encodePng(roughnessPhoto(maps, photo)));
    written += MAP_FILES_PER_VIEW;
  }
  return written;
}

type DigestTable = Record<string, string[]>;

interface RenderedSet {
  readonly digests: DigestTable;
  readonly photos: Map<string, Photo[]>;
  // 描いた絵の写った画素と、輪郭の正解（view.silhouette）の違う画素の数。キーは ID と向きの番号
  readonly silhouetteMismatches: Map<string, number>;
}

// 写った画素の並びと、輪郭の正解を広げた並びの、違う画素の数
function silhouetteMismatch(render: FurnitureRender, scene: FurnitureScene, index: number): number {
  const view = scene.views[index];
  if (view === undefined) return render.mask.length;
  const expected = maskFromSilhouette(view.silhouette, view.camera.imageWidthPx, view.camera.imageHeightPx);
  let different = 0;
  for (let pixel = 0; pixel < expected.length; pixel += 1) if (expected[pixel] !== render.mask[pixel]) different += 1;
  return different;
}

function renderDigests(sources: readonly BuiltFurniture[], fakes: readonly FakeFurniture[]): RenderedSet {
  const photos = new Map<string, Photo[]>();
  const silhouetteMismatches = new Map<string, number>();
  const renderAll = (id: string, scene: FurnitureScene, draw: (index: number) => FurnitureRender): void => {
    photos.set(
      id,
      scene.views.map((view) => {
        const render = draw(view.index);
        silhouetteMismatches.set(`${id}-${String(view.index)}`, silhouetteMismatch(render, scene, view.index));
        return render.photo;
      }),
    );
  };
  for (const { truth, scene } of sources) renderAll(truth.id, scene, (index) => renderFurnitureView(scene, index));
  for (const fake of fakes) renderAll(fake.entry.id, fake.scene, (index) => renderFakeView(fake, index));
  const digests: DigestTable = {};
  for (const [id, list] of photos) digests[id] = list.map((photo) => photoDigest(photo));
  return { digests, photos, silhouetteMismatches };
}

function writeDigests(): void {
  const sources = buildAllFurniture();
  const { digests } = renderDigests(sources, buildFakes(sources));
  writeFileSync(DIGESTS_PATH, `${JSON.stringify(digests, null, JSON_INDENT)}\n`);
  process.stdout.write(`要約値を ${String(Object.keys(digests).length)} 組（1 組 8 方向）書いた: ${DIGESTS_PATH.pathname}\n`);
}

const countDifferent = (first: Photo, second: Photo): number => {
  let different = 0;
  for (let offset = 0; offset < first.rgb.length; offset += RGB) {
    if (first.rgb[offset] !== second.rgb[offset] || first.rgb[offset + 1] !== second.rgb[offset + 1] || first.rgb[offset + 2] !== second.rgb[offset + 2]) different += 1;
  }
  return different;
};

// 本物と偽物の全部を、正解から作り直して 2 回描く。違う画素の数と、記録した要約値との違いを数える
function checkDeterminism(): void {
  const started = performance.now();
  const runs = [0, 1].map(() => {
    const sources = buildAllFurniture();
    return renderDigests(sources, buildFakes(sources));
  });
  const [first, second] = runs;
  if (first === undefined || second === undefined) throw new Error("2 回分がそろわない");
  const recorded: unknown = JSON.parse(readFileSync(DIGESTS_PATH, "utf8"));
  if (!isFields(recorded)) throw new Error("要約値のファイルが読めない");
  let images = 0;
  let differentPixels = 0;
  let digestMismatches = 0;
  for (const [id, photos] of first.photos) {
    const again = second.photos.get(id) ?? [];
    const recordedList = recorded[id];
    photos.forEach((photo, index) => {
      images += 1;
      const other = again[index];
      differentPixels += other === undefined ? photo.rgb.length / RGB : countDifferent(photo, other);
      if (!Array.isArray(recordedList) || recordedList[index] !== first.digests[id]?.[index]) digestMismatches += 1;
    });
  }
  const silhouetteMisses = [...first.silhouetteMismatches].filter(([, count]) => count > 0);
  const seconds = ((performance.now() - started) / 1000).toFixed(1);
  process.stdout.write(
    `本物と偽物 ${String(first.photos.size)} 組・${String(images)} 枚を 2 回作った。違う画素 ${String(differentPixels)} 個、記録と違う要約値 ${String(digestMismatches)} 枚、記録の組 ${String(Object.keys(recorded).length)}、` +
      `輪郭の正解と写った画素が違う絵 ${String(silhouetteMisses.length)} 枚 / ${String(first.silhouetteMismatches.size)} 枚（${seconds} 秒）\n`,
  );
  for (const [key, count] of silhouetteMisses) process.stdout.write(`  輪郭の正解と違う: ${key} の ${String(count)} 画素\n`);
  if (differentPixels > 0 || digestMismatches > 0 || silhouetteMisses.length > 0 || Object.keys(recorded).length !== first.photos.size) process.exitCode = 1;
}

function writeAll(directory: string, withMaps: boolean): void {
  mkdirSync(directory, { recursive: true });
  const sources = buildAllFurniture();
  let files = 0;
  for (const source of sources) files += writeTruth(directory, source, withMaps);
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
    options: {
      out: { type: "string" },
      maps: { type: "boolean", default: false },
      "write-digests": { type: "boolean", default: false },
      "check-determinism": { type: "boolean", default: false },
    },
  });
  if (values["write-digests"]) {
    writeDigests();
    return;
  }
  if (values["check-determinism"]) {
    checkDeterminism();
    return;
  }
  if (values.out === undefined) throw new Error("--out <置き場>、--write-digests、--check-determinism のどれかを付ける");
  writeAll(values.out, values.maps);
}

main();
