// 条件 7 と仕様書 9 章の「AI なし」「費用」: 部品の一覧と許諾、学習済みのモデルのファイルを調べる。
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { evaluateParts, type PartsPolicy } from "../../scripts/parts-policy.ts";

const POLICY: PartsPolicy = {
  allowedLicenses: ["MIT", "Apache-2.0"],
  runtimePackages: ["three"],
  modelFileExtensions: [".onnx", ".tflite"],
};

const CLEAN_LOCK = {
  packages: {
    "": { dependencies: { three: "0.187.0" }, devDependencies: { vite: "8.4.4" } },
    "node_modules/three": { version: "0.187.0", license: "MIT" },
    "node_modules/vite": { version: "8.4.4", license: "MIT", dev: true },
  },
};

describe("部品の検査（条件 7）", () => {
  it("許した許諾と部品だけなら、指摘は 0 件", () => {
    assert.deepEqual(evaluateParts(CLEAN_LOCK, [], POLICY), []);
  });

  it("許していない許諾の部品を指摘する", () => {
    const lock = {
      packages: { ...CLEAN_LOCK.packages, "node_modules/paid": { version: "1.0.0", license: "SEE LICENSE IN EULA", dev: true } },
    };
    assert.deepEqual(evaluateParts(lock, [], POLICY), ["許諾 node_modules/paid: SEE LICENSE IN EULA は許した一覧に無い"]);
  });

  it("配る部品に、一覧の外の部品があれば指摘する", () => {
    const lock = {
      packages: { ...CLEAN_LOCK.packages, "node_modules/onnxruntime-web": { version: "1.0.0", license: "MIT" } },
    };
    assert.deepEqual(evaluateParts(lock, [], POLICY), ["配る部品 node_modules/onnxruntime-web は許した一覧（three）に無い"]);
  });

  it("学習済みのモデルのファイルがあれば指摘する", () => {
    assert.deepEqual(evaluateParts(CLEAN_LOCK, ["dist/assets/room.onnx"], POLICY), [
      "モデル dist/assets/room.onnx は学習済みのモデルの形のファイル",
    ]);
  });

  it("版を範囲で書いた部品を指摘する", () => {
    const lock = {
      packages: { ...CLEAN_LOCK.packages, "": { dependencies: { three: "^0.187.0" }, devDependencies: { vite: "8.4.4" } } },
    };
    assert.deepEqual(evaluateParts(lock, [], POLICY), ["版の固定 three: ^0.187.0 は範囲。版を 1 つに固定する"]);
  });
});
