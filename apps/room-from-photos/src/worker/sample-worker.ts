// 見本の計算を、画面と別の流れ（Web Worker）で回す。仕様書 10.5 節の「重い計算の場所」。
// 見本の計算は 1 回では数 ms で終わるので、同じ計算を繰り返して、頼まれた時間（3 秒）の重さを作る。
// 繰り返しても結果は毎回同じなので、返す結果は入力と種だけで決まる（条件 4）。
import { runSampleComputation, type SampleInput, type SampleResult } from "../core/sample-computation.ts";
import { parseSampleRequest, type SampleResponse } from "../protocol/sample-messages.ts";

function runForAtLeast(input: SampleInput, minDurationMs: number): SampleResponse {
  const startedAt = performance.now();
  let result: SampleResult = runSampleComputation(input);
  while (performance.now() - startedAt < minDurationMs) {
    result = runSampleComputation(input);
  }
  return { kind: "done", result, elapsedMs: performance.now() - startedAt };
}

addEventListener("message", (event: MessageEvent<unknown>) => {
  const request = parseSampleRequest(event.data);
  const failed: SampleResponse = { kind: "failed" };
  if (request === undefined) {
    postMessage(failed);
    return;
  }
  try {
    postMessage(runForAtLeast(request, request.minDurationMs));
  } catch (error: unknown) {
    // 範囲の外の入力は RangeError になる。画面に失敗を知らせ、ほかの誤りは投げ直して Worker の error に回す
    if (!(error instanceof RangeError)) throw error;
    postMessage(failed);
  }
});
