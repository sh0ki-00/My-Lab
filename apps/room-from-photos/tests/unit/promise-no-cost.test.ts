// Issue #84 の完了の条件 3 と仕様書 9 章の「費用」: 有料の部品を、許諾と名前の 2 つで見つける。
// 違反を入れた偽の package-lock で落ち、本物の今の部品で通ることを確かめる。
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";
import { listLockedPackages } from "../../scripts/promises/locked-packages.ts";
import { evaluateNoCost, isLicenseAllowed } from "../../scripts/promises/no-cost.ts";
import { parsePromisePolicy } from "../../scripts/promises/promise-policy.ts";

const APP_DIR = new URL("../../", import.meta.url);
const readJson = (relativePath: string): unknown => JSON.parse(readFileSync(new URL(relativePath, APP_DIR), "utf8"));
const POLICY = parsePromisePolicy(readJson("config/parts-policy.json"));
const VIOLATING = evaluateNoCost(listLockedPackages(readJson("tests/fixtures/promises/violating-package-lock.json")), POLICY);

function findingFor(path: string): string {
  return VIOLATING.findings.filter((finding) => finding.includes(`${path}@`)).join("\n");
}

describe("有料の部品（費用 0 円）", () => {
  it("本物の package-lock.json の部品は、許諾も名前も指摘 0 件", () => {
    const result = evaluateNoCost(listLockedPackages(readJson("package-lock.json")), POLICY);
    assert.deepEqual(result.findings, []);
  });

  const licenseCases: readonly (readonly [string, RegExp])[] = [
    ["node_modules/no-license", /許諾の記載が無い/],
    ["node_modules/blank-license", /許諾の記載が無い/],
    ["node_modules/private-kit", /UNLICENSED は UNLICENSED を含む/],
    ["node_modules/custom-terms", /SEE LICENSE IN EULA\.txt は SEE LICENSE IN を含む/],
    ["node_modules/source-available", /BUSL-1\.1 は BUSL を含む/],
    ["node_modules/search-kit", /Elastic-2\.0 は Elastic を含む/],
    ["node_modules/db-kit", /SSPL-1\.0 は SSPL を含む/],
    ["node_modules/clause-kit", /Apache-2\.0 WITH Commons-Clause は Commons Clause を含む/],
    ["node_modules/gpl-kit", /GPL-3\.0-only は許した一覧に無い/],
  ];
  for (const [path, expected] of licenseCases) {
    it(`偽の package-lock の ${path} を、許諾で落とす`, () => {
      assert.match(findingFor(path), expected);
    });
  }

});

describe("有料のサービスの SDK（費用 0 円）", () => {
  it("許諾が MIT や Apache-2.0 でも、有料のサービスの SDK を名前で落とす", () => {
    assert.match(findingFor("node_modules/@googlemaps/js-api-loader"), /有料のサービス .* @googlemaps\/\* に当たる/);
    assert.match(findingFor("node_modules/stripe"), /有料のサービス .* stripe に当たる/);
    assert.match(findingFor("node_modules/mapbox-gl"), /mapbox-gl@3\.9\.0 は禁じた名前 mapbox-gl に当たる/);
  });

  it("偽の package-lock の指摘は、許諾 10 件と有料のサービス 3 個で、AWS の S3 の SDK と three は落とさない", () => {
    assert.equal(VIOLATING.licenseFindings, 10);
    assert.equal(VIOLATING.paidServiceFindings, 3);
    assert.equal(findingFor("node_modules/@aws-sdk/client-s3"), "");
    assert.equal(findingFor("node_modules/three"), "");
  });

});

describe("禁じた名前に足した有料のサービスと、許諾の印の比べ方（費用 0 円）", () => {
  const paidNames = ["@aws-sdk/client-rekognition", "@aws-sdk/client-bedrock-runtime", "@aws-sdk/client-textract", "@ai-sdk/openai", "firebase", "algoliasearch"];
  for (const name of paidNames) {
    it(`禁じた名前に足した有料のサービス ${name} を落とす`, () => {
      const lock = { packages: { "": {}, [`node_modules/${name}`]: { version: "1.0.0", license: "Apache-2.0", dev: true } } };
      assert.equal(evaluateNoCost(listLockedPackages(lock), POLICY).paidServiceFindings, 1);
    });
  }

  it("許諾の印は、大文字と小文字、空白と _ と - の違いを消して比べる", () => {
    const lock = { packages: { "": {}, "node_modules/x": { version: "1.0.0", license: "MIT_with_commons_CLAUSE", dev: true } } };
    assert.match(evaluateNoCost(listLockedPackages(lock), POLICY).findings.join("\n"), /は Commons Clause を含む/);
  });

  it("mapbox-gl は 2.0.0 から有料の利用規約なので、1.13.0 は名前では落とさない", () => {
    const lock = {
      packages: {
        "": {},
        "node_modules/mapbox-gl": { version: "1.13.0", license: "BSD-3-Clause" },
        "node_modules/a/node_modules/mapbox-gl": { version: "2.0.0", license: "BSD-3-Clause" },
      },
    };
    assert.deepEqual(
      evaluateNoCost(listLockedPackages(lock), POLICY).findings.map((finding) => finding.slice(0, finding.indexOf(" は"))),
      ["有料のサービス node_modules/a/node_modules/mapbox-gl@2.0.0"],
    );
  });
});

describe("SPDX の式の許諾（費用 0 円）", () => {
  const allowed = ["MIT", "Apache-2.0", "BSD-3-Clause"];
  const cases: readonly (readonly [string, boolean])[] = [
    ["MIT", true],
    ["(MIT OR Apache-2.0)", true],
    ["(MIT OR GPL-3.0-only)", true],
    ["(GPL-3.0-only OR AGPL-3.0-only)", false],
    ["MIT AND Apache-2.0", true],
    ["MIT AND GPL-3.0-only", false],
    ["(MIT AND BSD-3-Clause) OR GPL-3.0-only", true],
    ["Apache-2.0 WITH LLVM-exception", false],
    ["(MIT", false],
    ["MIT OR", false],
  ];
  for (const [expression, expected] of cases) {
    it(`${expression} は ${expected ? "通す" : "落とす"}`, () => {
      assert.equal(isLicenseAllowed(expression, allowed), expected);
    });
  }

  it("OR の式の部品は、どれか 1 つが一覧にあれば指摘しない", () => {
    const lock = { packages: { "": {}, "node_modules/dual": { version: "1.0.0", license: "(MIT OR Apache-2.0)", dev: true } } };
    assert.deepEqual(evaluateNoCost(listLockedPackages(lock), POLICY).findings, []);
  });
});
