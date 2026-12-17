// Issue #59 の条件 1: 作り物の家具 21 個が種類ごとの数どおりにあり、写真の 3 条件が 7 個ずつ混ざる。
// 2026-12-16 の依頼者の指示で、形は本物の CC0 の立体（Poly Haven）に替えた。一覧の行が目録の立体を 1 つずつ指し、
// 種類に要る部品の切り方（partCuts）が目録にそろうかも見る。一覧と目録だけを読むので、置き場（.cache）が無くても回る。
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { readCc0Manifest } from "../../scripts/cc0-furniture-cache.ts";
import { parseCc0Manifest } from "../../src/synthetic/cc0/manifest.ts";
import { FURNITURE_CATALOG } from "../../src/synthetic/furniture-catalog.ts";
import { REQUIRED_PARTS_BY_KIND } from "../../src/synthetic/furniture-truth-check.ts";
import type { FurnitureKind, PhotoCondition } from "../../src/synthetic/furniture-types.ts";

// 仕様書 8 章の内訳。一覧の側の定数を使わず、ここに書き写して突き合わせる
const SPEC_COUNTS: Readonly<Record<FurnitureKind, number>> = { desk: 3, chair: 3, sofa: 3, shelf: 3, chest: 3, bed: 2, lamp: 2, rug: 2 };
const SPEC_TOTAL = 21;
const CONDITIONS: readonly PhotoCondition[] = ["white-background", "drop-shadow", "telephoto"];
const PER_CONDITION = 7;

const manifest = readCc0Manifest();

describe("作り物の家具 21 個の内訳（Issue #59 の条件 1）", () => {
  it("全部で 21 個あり、ID と種と立体が重ならない", () => {
    assert.equal(FURNITURE_CATALOG.length, SPEC_TOTAL);
    for (const key of ["id", "seed", "assetId"] as const) {
      assert.equal(new Set(FURNITURE_CATALOG.map((entry) => entry[key])).size, SPEC_TOTAL, `${key} が重なる`);
    }
  });

  it("種類ごとの数が、机 3・椅子 3・ソファ 3・棚 3・たんす 3・ベッド 2・照明 2・敷物 2", () => {
    const counts = new Map<string, number>();
    for (const entry of FURNITURE_CATALOG) counts.set(entry.kind, (counts.get(entry.kind) ?? 0) + 1);
    assert.deepEqual(Object.fromEntries(counts), SPEC_COUNTS);
  });

  it("どの行も目録の立体を指し、種類が目録と同じ。目録の 21 個を 1 回ずつ使う", () => {
    for (const entry of FURNITURE_CATALOG) {
      const asset = manifest.assets.find((candidate) => candidate.id === entry.assetId);
      assert.ok(asset !== undefined, `${entry.id} の ${entry.assetId} が目録に無い`);
      assert.equal(asset.kind, entry.kind, entry.id);
    }
    assert.deepEqual(manifest.assets.map((asset) => asset.id).sort(), FURNITURE_CATALOG.map((entry) => entry.assetId).sort());
  });

  it("形は、Poly Haven の立体が 19 個、自作の板に CC0 の布の模様を貼った敷物が 2 個", () => {
    const shapeOf = (assetId: string): string | undefined => manifest.assets.find((asset) => asset.id === assetId)?.shape.kind;
    const rugs = FURNITURE_CATALOG.filter((entry) => shapeOf(entry.assetId) === "self-made-slab");
    assert.equal(FURNITURE_CATALOG.filter((entry) => shapeOf(entry.assetId) === "polyhaven-gltf").length, SPEC_TOTAL - SPEC_COUNTS.rug);
    assert.deepEqual(rugs.map((entry) => entry.kind), ["rug", "rug"]);
  });
});

describe("写真の 3 条件（Issue #59 の条件 1）", () => {
  it("白い背景・足した影・望遠が 7 個ずつで、3 個ある種類には 3 つとも入り、2 個の種類は 2 つが違う", () => {
    for (const condition of CONDITIONS) {
      assert.equal(FURNITURE_CATALOG.filter((entry) => entry.condition === condition).length, PER_CONDITION, condition);
    }
    for (const [kind, count] of Object.entries(SPEC_COUNTS)) {
      const conditions = new Set(FURNITURE_CATALOG.filter((entry) => entry.kind === kind).map((entry) => entry.condition));
      assert.equal(conditions.size, count, `${kind} の条件が重なる`);
    }
  });
});

describe("部品の切り方の指定（Issue #59 の部品の正解）", () => {
  it("21 個とも、種類に要る部品の切り方が目録にちょうどそろい、範囲は下の端が上の端より小さい", () => {
    let cuts = 0;
    for (const entry of FURNITURE_CATALOG) {
      const asset = manifest.assets.find((candidate) => candidate.id === entry.assetId);
      assert.ok(asset !== undefined);
      assert.deepEqual(asset.partCuts.map((cut) => cut.part).sort(), [...REQUIRED_PARTS_BY_KIND[entry.kind]].sort(), entry.id);
      for (const cut of asset.partCuts) {
        for (const range of [cut.heightMm, cut.xMm, cut.zMm]) assert.ok(range[0] < range[1], `${entry.id} の ${cut.part}`);
        cuts += 1;
      }
    }
    // 机 3×2・椅子 3×2・ソファ 3×2・棚 3×1・たんす 3×2・ベッド 2×2・照明 2×1・敷物 2×1
    assert.equal(cuts, 35);
  });

  it("天板の厚み・脚の太さ・座面の高さの 3 つが、どれも 1 種類以上で要る", () => {
    const used = new Set(Object.values(REQUIRED_PARTS_BY_KIND).flat());
    assert.deepEqual([...used].sort(), ["legThicknessM", "seatHeightM", "topThicknessM"]);
  });

  it("目録の切り方の部品の名前が違うか、同じ部品が 2 度あるか、範囲が小さい順の数 2 つでなければ、読まずに止まる", () => {
    const raw: unknown = JSON.parse(JSON.stringify(manifest));
    const withCuts = (partCuts: unknown): unknown => {
      // raw は目録を読んで JSON に戻した物なので、assets の並びを持つ形が決まっている
      const copy = structuredClone(raw) as { assets: { partCuts: unknown }[] };
      const [first] = copy.assets;
      assert.ok(first !== undefined);
      first.partCuts = partCuts;
      return copy;
    };
    const cut = { part: "topThicknessM", heightMm: [700, 760], xMm: [-100, 100], zMm: [-100, 100] };
    assert.doesNotThrow(() => parseCc0Manifest(withCuts([cut])));
    assert.throws(() => parseCc0Manifest(withCuts([{ ...cut, part: "armHeightM" }])), /partCuts\[0\]\.part/);
    assert.throws(() => parseCc0Manifest(withCuts([cut, cut])), /同じ部品/);
    assert.throws(() => parseCc0Manifest(withCuts([{ ...cut, heightMm: [700] }])), /heightMm/);
    assert.throws(() => parseCc0Manifest(withCuts([{ ...cut, xMm: [100, -100] }])), /xMm/);
    assert.throws(() => parseCc0Manifest(withCuts(undefined)), /partCuts/);
  });
});
