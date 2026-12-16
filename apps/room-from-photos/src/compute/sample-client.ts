// 画面の側から、見本の計算を Worker に頼む。返事は unknown で受け、形を確かめてから状態へ渡す。
import { parseSampleResponse, type SampleRequest, type SampleResponse } from "../protocol/sample-messages.ts";

const FAILED: SampleResponse = { kind: "failed" };

export function requestSampleComputation(request: SampleRequest): Promise<SampleResponse> {
  return new Promise((resolve) => {
    const worker = new Worker(new URL("../worker/sample-worker.ts", import.meta.url), { type: "module" });
    const finish = (response: SampleResponse): void => {
      worker.terminate();
      resolve(response);
    };
    worker.addEventListener("message", (event: MessageEvent<unknown>) => {
      finish(parseSampleResponse(event.data) ?? FAILED);
    });
    worker.addEventListener("error", () => {
      finish(FAILED);
    });
    worker.postMessage(request);
  });
}
