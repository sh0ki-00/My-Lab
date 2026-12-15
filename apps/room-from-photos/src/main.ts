// 画面の入口。状態の置き場を 1 つ作り、画面と立体の枠はそれを購読して描く。
import { requestSampleComputation } from "./compute/sample-client.ts";
import messages from "./i18n/ja.json";
import type { SampleRequest } from "./protocol/sample-messages.ts";
import { drawEmptyScene } from "./scene/empty-scene.ts";
import { createStore, initialAppState, reduceAppState, type AppEvent, type AppState } from "./state/app-state.ts";
import { createAppView } from "./ui/app-view.ts";

// 種は模擬計算（camera-check.mjs）と同じ値。3 秒は Issue #56 の完了の条件 3 の長さ
const SAMPLE_REQUEST: SampleRequest = { kind: "start", seed: 20261215, sampleCount: 200_000, minDurationMs: 3000 };

const root = document.getElementById("app");
if (root === null) throw new Error("index.html に #app の要素が無い");

const store = createStore<AppState, AppEvent>(initialAppState, reduceAppState);

const startSample = async (): Promise<void> => {
  store.dispatch({ type: "computation-started" });
  const response = await requestSampleComputation(SAMPLE_REQUEST);
  store.dispatch(
    response.kind === "done"
      ? { type: "computation-finished", result: response.result, elapsedMs: response.elapsedMs }
      : { type: "computation-failed" },
  );
};

const view = createAppView(root, messages, {
  onStart: () => {
    void startSample();
  },
  onPress: () => {
    store.dispatch({ type: "pressed" });
  },
});
store.subscribe(view.render);
view.render(store.getState());

drawEmptyScene(view.sceneCanvas).then(
  (scene) => {
    store.dispatch({ type: scene === "drawn" ? "scene-drawn" : "scene-unavailable" });
  },
  () => {
    store.dispatch({ type: "scene-unavailable" });
  },
);
