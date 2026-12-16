// 条件 3: 計算の途中でも、押した数を数えられる。状態の置き場は 1 つで、次の状態は reduce だけが作る。
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { createStore, initialAppState, reduceAppState } from "../../src/state/app-state.ts";

const RESULT = { seed: 1, sampleCount: 10, insideCount: 8, estimate: 3.2 };

describe("画面の状態（条件 3）", () => {
  it("計算を始めると、計算中になる", () => {
    const next = reduceAppState(initialAppState, { type: "computation-started" });
    assert.equal(next.computation.kind, "running");
  });

  it("計算中に押すと、計算中のまま押した数が 1 増える", () => {
    const running = reduceAppState(initialAppState, { type: "computation-started" });
    const pressed = reduceAppState(running, { type: "pressed" });
    assert.deepEqual([pressed.computation.kind, pressed.pressCount], ["running", 1]);
  });

  it("計算中に終わりの知らせが来ると、結果とかかった時間を持つ", () => {
    const running = reduceAppState(initialAppState, { type: "computation-started" });
    const done = reduceAppState(running, { type: "computation-finished", result: RESULT, elapsedMs: 3004 });
    assert.deepEqual(done.computation, { kind: "done", result: RESULT, elapsedMs: 3004 });
  });

  it("計算していないときの終わりの知らせは、捨てる", () => {
    const next = reduceAppState(initialAppState, { type: "computation-finished", result: RESULT, elapsedMs: 3004 });
    assert.equal(next, initialAppState);
  });

  it("計算の失敗の知らせで、失敗の状態になる", () => {
    const running = reduceAppState(initialAppState, { type: "computation-started" });
    const failed = reduceAppState(running, { type: "computation-failed" });
    assert.equal(failed.computation.kind, "failed");
  });
});

describe("立体の枠の状態（条件 1）", () => {
  it("初めは読み込み中で、描けたら drawn になる", () => {
    const drawn = reduceAppState(initialAppState, { type: "scene-drawn" });
    assert.deepEqual([initialAppState.scene, drawn.scene], ["loading", "drawn"]);
  });

  it("WebGL2 が使えなければ unavailable になる", () => {
    const next = reduceAppState(initialAppState, { type: "scene-unavailable" });
    assert.equal(next.scene, "unavailable");
  });
});

describe("状態の置き場", () => {
  it("dispatch のあとに、購読した関数が新しい状態で呼ばれる", () => {
    const store = createStore(initialAppState, reduceAppState);
    const seen: number[] = [];
    store.subscribe((state) => {
      seen.push(state.pressCount);
    });
    store.dispatch({ type: "pressed" });
    assert.deepEqual(seen, [1]);
  });
});
