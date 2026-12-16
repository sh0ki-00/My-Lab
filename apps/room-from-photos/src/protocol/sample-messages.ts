// 画面と Worker の間で送る知らせの形。postMessage で届く値は unknown として受け、ここで 1 回だけ形を確かめる。
import type { SampleResult } from "../core/sample-computation.ts";
import { isFields, isFiniteNumber } from "../shared/narrow.ts";

export interface SampleRequest {
  readonly kind: "start";
  readonly seed: number;
  readonly sampleCount: number;
  readonly minDurationMs: number;
}

export type SampleResponse =
  | { readonly kind: "done"; readonly result: SampleResult; readonly elapsedMs: number }
  | { readonly kind: "failed" };

function parseSampleResult(value: unknown): SampleResult | undefined {
  if (!isFields(value)) return undefined;
  const { seed, sampleCount, insideCount, estimate } = value;
  if (!isFiniteNumber(seed) || !isFiniteNumber(sampleCount) || !isFiniteNumber(insideCount) || !isFiniteNumber(estimate)) {
    return undefined;
  }
  return { seed, sampleCount, insideCount, estimate };
}

export function parseSampleRequest(value: unknown): SampleRequest | undefined {
  if (!isFields(value) || value.kind !== "start") return undefined;
  const { seed, sampleCount, minDurationMs } = value;
  if (!isFiniteNumber(seed) || !isFiniteNumber(sampleCount) || !isFiniteNumber(minDurationMs)) return undefined;
  return { kind: "start", seed, sampleCount, minDurationMs };
}

export function parseSampleResponse(value: unknown): SampleResponse | undefined {
  if (!isFields(value)) return undefined;
  if (value.kind === "failed") return { kind: "failed" };
  if (value.kind !== "done" || !isFiniteNumber(value.elapsedMs)) return undefined;
  const result = parseSampleResult(value.result);
  return result === undefined ? undefined : { kind: "done", result, elapsedMs: value.elapsedMs };
}
