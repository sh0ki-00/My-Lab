// 部品の切り方の指定が正しい部品を指しているかを、断面の絵で確かめる（Issue #59）。絵はリポジトリに入れない。
//   node scripts/furniture-part-sections.ts --out <置き場>
// 1 つの指定につき 1 枚（左は全体、右は範囲の付近を拡大）。黒は断面の線、赤は切り方の指定の範囲。
//   脚の太さ: 範囲の高さの中央で横に切った断面を、上から見る（右が +X、下が +Z）
//   天板の厚み・座面の高さ: 範囲の Z の中央で縦に切った断面を、正面から見る（右が +X、上が +Y）。青は測った値の高さ
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { parseArgs } from "node:util";
import { measurePart, planeSection, type PartCut } from "../src/synthetic/furniture-parts.ts";
import type { RenderModel } from "../src/synthetic/furniture-types.ts";
import type { Photo } from "../src/synthetic/room-types.ts";
import { encodePng } from "./png-encode.ts";
import { loadRenderModel, readReadyManifest } from "./furniture-sources.ts";

const PANEL_PX = 600;
const MARGIN_PX = 30;
const MM_PER_M = 1000;
const RGB = 3;
const HALF = 0.5;
const ZOOM_MARGIN = 0.5;
const BLACK = [0, 0, 0] as const;
const RED = [220, 30, 30] as const;
const BLUE = [30, 80, 230] as const;
const GRAY = [235, 235, 235] as const;

interface Panel {
  readonly photo: Photo;
  readonly offsetX: number;
  // 図の座標（m）の範囲
  readonly minU: number;
  readonly maxV: number;
  readonly scale: number;
}

function setPixel(photo: Photo, x: number, y: number, color: readonly number[]): void {
  if (x < 0 || y < 0 || x >= photo.widthPx || y >= photo.heightPx) return;
  photo.rgb.set(color, (y * photo.widthPx + x) * RGB);
}

function line(panel: Panel, u0: number, v0: number, u1: number, v1: number, color: readonly number[]): void {
  const x0 = panel.offsetX + MARGIN_PX + (u0 - panel.minU) * panel.scale;
  const y0 = MARGIN_PX + (panel.maxV - v0) * panel.scale;
  const x1 = panel.offsetX + MARGIN_PX + (u1 - panel.minU) * panel.scale;
  const y1 = MARGIN_PX + (panel.maxV - v1) * panel.scale;
  const steps = Math.max(1, Math.ceil(Math.max(Math.abs(x1 - x0), Math.abs(y1 - y0))));
  for (let step = 0; step <= steps; step += 1) {
    const t = step / steps;
    const x = Math.round(x0 + (x1 - x0) * t);
    const y = Math.round(y0 + (y1 - y0) * t);
    if (x < panel.offsetX || x >= panel.offsetX + PANEL_PX) continue;
    setPixel(panel.photo, x, y, color);
  }
}

function rectangle(panel: Panel, u0: number, v0: number, u1: number, v1: number, color: readonly number[]): void {
  line(panel, u0, v0, u1, v0, color);
  line(panel, u1, v0, u1, v1, color);
  line(panel, u1, v1, u0, v1, color);
  line(panel, u0, v1, u0, v0, color);
}

// 図の範囲 [minU, maxU] × [minV, maxV] を、余白を除いた正方形に収める
function panelOf(photo: Photo, offsetX: number, minU: number, maxU: number, minV: number, maxV: number): Panel {
  const scale = (PANEL_PX - 2 * MARGIN_PX) / Math.max(maxU - minU, maxV - minV);
  return { photo, offsetX, minU, maxV, scale };
}

// 図の座標（u, v）での線分。脚は (X, -Z)、ほかは (X, Y) で、v が上向きになるように並べる
function sectionSegments(model: RenderModel, cut: PartCut): number[] {
  if (cut.part === "legThicknessM") {
    const y = (cut.heightMm[0] + cut.heightMm[1]) * HALF / MM_PER_M;
    return planeSection(model, 1, y).map((value, index) => (index % 2 === 1 ? -value : value));
  }
  const z = (cut.zMm[0] + cut.zMm[1]) * HALF / MM_PER_M;
  return planeSection(model, 2, z);
}

// 範囲の長方形（図の座標、m）
function cutRectangle(cut: PartCut): readonly [number, number, number, number] {
  const m = (mm: number): number => mm / MM_PER_M;
  if (cut.part === "legThicknessM") return [m(cut.xMm[0]), -m(cut.zMm[1]), m(cut.xMm[1]), -m(cut.zMm[0])];
  return [m(cut.xMm[0]), m(cut.heightMm[0]), m(cut.xMm[1]), m(cut.heightMm[1])];
}

function drawCut(model: RenderModel, cut: PartCut, valueM: number | null): Photo {
  const photo: Photo = { widthPx: PANEL_PX * 2, heightPx: PANEL_PX, rgb: new Uint8Array(PANEL_PX * 2 * PANEL_PX * RGB).fill(MAX_WHITE) };
  const segments = sectionSegments(model, cut);
  const { min, max } = model.bounds;
  const overall = cut.part === "legThicknessM" ? ([min.x, -max.z, max.x, -min.z] as const) : ([min.x, min.y, max.x, max.y] as const);
  const [r0, s0, r1, s1] = cutRectangle(cut);
  const padU = (r1 - r0) * ZOOM_MARGIN;
  const padV = (s1 - s0) * ZOOM_MARGIN;
  const panels = [panelOf(photo, 0, overall[0], overall[2], overall[1], overall[3]), panelOf(photo, PANEL_PX, r0 - padU, r1 + padU, s0 - padV, s1 + padV)];
  for (let y = 0; y < PANEL_PX; y += 1) setPixel(photo, PANEL_PX, y, GRAY);
  for (const panel of panels) {
    for (let at = 0; at < segments.length; at += 4) line(panel, segments[at] ?? 0, segments[at + 1] ?? 0, segments[at + 2] ?? 0, segments[at + 3] ?? 0, BLACK);
    rectangle(panel, r0, s0, r1, s1, RED);
    if (valueM !== null && cut.part === "seatHeightM") line(panel, r0, valueM, r1, valueM, BLUE);
  }
  return photo;
}

const MAX_WHITE = 255;

function main(): void {
  const { values } = parseArgs({ options: { out: { type: "string" } } });
  if (values.out === undefined) throw new Error("--out <置き場> を付ける");
  mkdirSync(values.out, { recursive: true });
  const manifest = readReadyManifest();
  let written = 0;
  for (const asset of manifest.assets) {
    const model = loadRenderModel(asset);
    for (const cut of asset.partCuts) {
      const measured = measurePart(model, cut);
      writeFileSync(join(values.out, `${asset.id}-${cut.part}.png`), encodePng(drawCut(model, cut, measured?.valueM ?? null)));
      written += 1;
      const value = measured === null ? "測れない" : `${(measured.valueM * MM_PER_M).toFixed(1)}mm（${String(measured.samples)} 個、${(measured.minM * MM_PER_M).toFixed(1)}〜${(measured.maxM * MM_PER_M).toFixed(1)}mm）`;
      process.stdout.write(`${asset.id}\t${cut.part}\t${value}\n`);
    }
  }
  process.stdout.write(`断面の絵を ${String(written)} 枚書いた: ${values.out}\n`);
}

main();
