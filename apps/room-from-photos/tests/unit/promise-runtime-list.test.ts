// Issue #84 の完了の条件 1 と 3: 配る部品を、許した一覧（runtimePackages）と照らす。禁じた名前の一覧に無い部品も、ここで落ちる。
// lock の配る部品と、vite build が dist に束ねた部品の記録の両方を見る。開発用の部品でも、import すれば dist に入るため。
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { classifyModules, packageNameOf, parseBundledModules } from "../../scripts/promises/bundled-packages.ts";
import { listLockedPackages } from "../../scripts/promises/locked-packages.ts";
import { evaluateRuntimeList } from "../../scripts/promises/runtime-packages.ts";
import { isFields } from "../../src/shared/narrow.ts";
import { POLICY, readAppJson } from "./promise-helpers.ts";

const APP_DIR = "/work/app";
const THREE_ONLY = { packages: ["three"], outsideFiles: [] };

describe("配る部品と許した一覧（AI なし・費用 0 円）", () => {
  it("本物の package-lock.json と、three だけを束ねた記録は、指摘 0 件", () => {
    const result = evaluateRuntimeList(listLockedPackages(readAppJson("package-lock.json")), THREE_ONLY, POLICY);
    assert.deepEqual(result.findings, []);
  });

  it("禁じた名前に無い部品でも、配る依存に足すと落とす（本物の lock に tesseract.js を足す）", () => {
    const lock = readAppJson("package-lock.json");
    assert.ok(isFields(lock) && isFields(lock.packages));
    const packages = { ...lock.packages, "node_modules/tesseract.js": { version: "7.0.0", license: "Apache-2.0" } };
    const result = evaluateRuntimeList(listLockedPackages({ packages }), THREE_ONLY, POLICY);
    assert.deepEqual(result.findings, ["配る部品 node_modules/tesseract.js@7.0.0 は許した一覧（three）に無い"]);
  });

  it("開発用の部品でも、dist に束ねたら落とす", () => {
    const lock = { packages: { "": {}, "node_modules/@ai-sdk/openai": { version: "4.0.138", license: "Apache-2.0", dev: true } } };
    const bundled = { packages: ["@ai-sdk/openai", "three"], outsideFiles: [] };
    const result = evaluateRuntimeList(listLockedPackages(lock), bundled, POLICY);
    assert.equal(result.lockFindings, 0);
    assert.deepEqual(result.findings, ["dist に束ねた部品 @ai-sdk/openai は許した一覧（three）に無い。開発用の部品でも、import すると dist に入る"]);
  });

  it("src と node_modules の外から束ねたファイル（file: で入れた部品ほか）を落とす", () => {
    const result = evaluateRuntimeList([], { packages: [], outsideFiles: ["vendor/onnxruntime-web/dist/ort.mjs"] }, POLICY);
    assert.match(result.findings.join("\n"), /dist に束ねたファイル vendor\/onnxruntime-web\/dist\/ort\.mjs は、src と node_modules の外/);
  });
});

describe("dist に束ねた部品の記録", () => {
  it("道から部品の名前を取る（スコープ付き、入れ子、問いの付いた道）", () => {
    assert.equal(packageNameOf("/work/app/node_modules/three/build/three.module.js"), "three");
    assert.equal(packageNameOf("/work/app/node_modules/@ai-sdk/openai/dist/index.mjs"), "@ai-sdk/openai");
    assert.equal(packageNameOf("/work/app/node_modules/a/node_modules/b/index.js"), "b");
    assert.equal(packageNameOf("/work/app/src/main.ts"), undefined);
  });

  it("仮の部品とアプリ自身のファイルを除き、部品とアプリの外のファイルに分ける", () => {
    const ids = [
      "\0vite/preload-helper.js",
      `${APP_DIR}/index.html`,
      `${APP_DIR}/src/main.ts`,
      `${APP_DIR}/src/worker/sample-worker.ts?worker_file&type=module`,
      `${APP_DIR}/node_modules/three/build/three.module.js`,
      `${APP_DIR}/node_modules/three/build/three.core.js`,
      `${APP_DIR}/vendor/onnxruntime-web/dist/ort.mjs`,
    ];
    assert.deepEqual(classifyModules(ids, APP_DIR), { packages: ["three"], outsideFiles: ["vendor/onnxruntime-web/dist/ort.mjs"] });
  });

  it("形の合わない記録は読まずに断る", () => {
    assert.deepEqual(parseBundledModules(THREE_ONLY), THREE_ONLY);
    assert.throws(() => parseBundledModules({ packages: ["three"] }), /outsideFiles/);
  });
});
