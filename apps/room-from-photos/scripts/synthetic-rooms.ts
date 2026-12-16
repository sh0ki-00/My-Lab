// 作り物の部屋の写真を、種から作り直して書き出す（Issue #58）。写真はリポジトリに入れず、要約値だけを置く。
//   node scripts/synthetic-rooms.ts --out <置き場>            34 個の PNG と正解の JSON を書く
//   node scripts/synthetic-rooms.ts --out <置き場> --pose 12  立ち位置の組の 12 番を 1 枚だけ書く
//   node scripts/synthetic-rooms.ts --write-digests           tests/fixtures の要約値を書き直す（描き方を変えたときだけ）
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { parseArgs } from "node:util";
import { buildPoseSampleTruth, listPoseSamples } from "../src/synthetic/pose-set.ts";
import { renderRoomPhoto } from "../src/synthetic/render-photo.ts";
import { ROOM_CATALOG } from "../src/synthetic/room-catalog.ts";
import { buildRoomTruth } from "../src/synthetic/room-generator.ts";
import type { RoomTruth } from "../src/synthetic/room-types.ts";
import { encodePng } from "./png-encode.ts";
import { photoDigest } from "./photo-digest.ts";

const DIGESTS_PATH = new URL("../tests/fixtures/synthetic-photo-digests.json", import.meta.url);
const JSON_INDENT = 2;

function writePair(directory: string, truth: RoomTruth): void {
  writeFileSync(join(directory, `${truth.id}.png`), encodePng(renderRoomPhoto(truth)));
  writeFileSync(join(directory, `${truth.id}.json`), `${JSON.stringify(truth, null, JSON_INDENT)}\n`);
}

function writeDigests(): void {
  const digests = Object.fromEntries(ROOM_CATALOG.map((entry) => [entry.id, photoDigest(renderRoomPhoto(buildRoomTruth(entry)))]));
  writeFileSync(DIGESTS_PATH, `${JSON.stringify(digests, null, JSON_INDENT)}\n`);
  process.stdout.write(`要約値を ${String(Object.keys(digests).length)} 個書いた: ${DIGESTS_PATH.pathname}\n`);
}

function writePoseSample(directory: string, poseText: string): void {
  const index = Number(poseText);
  const sample = listPoseSamples()[index];
  if (!Number.isInteger(index) || sample === undefined) throw new RangeError(`--pose は 0 から 999 の整数にする（受け取った値: ${poseText}）`);
  const entry = ROOM_CATALOG.find((candidate) => candidate.id === sample.roomId);
  if (entry === undefined) throw new Error(`一覧に無い部屋 ${sample.roomId}`);
  writePair(directory, buildPoseSampleTruth(sample, buildRoomTruth(entry)));
  process.stdout.write(`立ち位置の組 ${String(index)} 番を書いた: ${directory}\n`);
}

function main(): void {
  const { values } = parseArgs({
    options: { out: { type: "string" }, pose: { type: "string" }, "write-digests": { type: "boolean", default: false } },
  });
  if (values["write-digests"]) {
    writeDigests();
    return;
  }
  if (values.out === undefined) throw new Error("--out <置き場> か --write-digests を付ける");
  mkdirSync(values.out, { recursive: true });
  if (values.pose !== undefined) {
    writePoseSample(values.out, values.pose);
    return;
  }
  for (const entry of ROOM_CATALOG) writePair(values.out, buildRoomTruth(entry));
  process.stdout.write(`写真と正解を ${String(ROOM_CATALOG.length)} 組書いた: ${values.out}\n`);
}

main();
