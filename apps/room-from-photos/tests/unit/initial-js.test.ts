// 性能予算: 初期表示の JS は、入口の塊と、そこから静かに読む塊だけを数える。後から読む塊（three.js）は数えない。
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { collectInitialFiles } from "../../scripts/initial-js.ts";

const MANIFEST = {
  "index.html": { file: "assets/index-a.js", isEntry: true, imports: ["_shared-b.js"], dynamicImports: ["node_modules/three/build/three.module.js"] },
  "_shared-b.js": { file: "assets/shared-b.js", imports: [] },
  "node_modules/three/build/three.module.js": { file: "assets/three-c.js", isDynamicEntry: true },
};

describe("初期表示の JS の塊（性能予算）", () => {
  it("入口と静かに読む塊を数え、後から読む塊を数えない", () => {
    assert.deepEqual(collectInitialFiles(MANIFEST, "index.html"), ["assets/index-a.js", "assets/shared-b.js"]);
  });

  it("入口が manifest に無ければ、Error で止まる", () => {
    assert.throws(() => collectInitialFiles(MANIFEST, "missing.html"), /入口/);
  });
});
