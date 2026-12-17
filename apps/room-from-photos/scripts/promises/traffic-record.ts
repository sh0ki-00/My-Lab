// 画面の試験（tests/screen/promise-no-send.spec.ts）が書き、約束の検査（scripts/check-promises.ts）が読む、通信の記録の形。
// 記録から指摘を作る関数（trafficFindings）も、ここに 1 つだけ置く。画面の試験と入口が同じ判定を使うため。
import { isFields, type Fields } from "../../src/shared/narrow.ts";

// 記録を書く置き場を、この名前の環境変数で渡す。無いときは、画面の試験は記録を書かずに判定だけする
export const RECORD_DIR_VARIABLE = "PROMISE_NO_SEND_RECORD";
// 全部の操作を終え、時計を進めて遅らせた処理を起こしている間の印
export const AFTER_OPERATIONS_PHASE = "時計を進めた間";

// 画面の試験が包んだ API の呼び出し。WebRTC は CSP でも網の記録でも見えないので、作られた時点で止めて記録する
export interface GuardedCall {
  readonly api: string;
  readonly detail: string;
  // 呼ばれたときの段（読み込み、操作の名前、時計を進めた間）
  readonly phase: string;
}

export interface TrafficRecord {
  // CSP を効かせた回か、外した回か
  readonly mode: string;
  readonly origin: string;
  readonly operations: readonly string[];
  readonly requests: readonly string[];
  readonly outside: readonly string[];
  // 主のフレームが配信の外へ移ろうとした住所。route で止めるので、実際には移らない
  readonly navigations: readonly string[];
  // 画面と Worker が出したエラー。CSP が文書の中で止めた要求は、網には出ず、ここに出る
  readonly consoleErrors: readonly string[];
  readonly guardedCalls: readonly GuardedCall[];
  // 操作を終えた後の DOM に残った、外への先読みの link と meta refresh
  readonly liveHtmlFindings: readonly string[];
  readonly workers: number;
}

const WEBRTC_API = "WebRTC";
const WORKER_API = "Worker";
const LONG_LIVED_APIS = new Set(["SharedWorker", "ServiceWorker"]);

function readList(fields: Fields, key: string): readonly string[] {
  const list = fields[key];
  if (!Array.isArray(list) || !list.every((item): item is string => typeof item === "string")) {
    throw new TypeError(`通信の記録の ${key} は文字列の配列で書く`);
  }
  return list;
}

function readCalls(fields: Fields): readonly GuardedCall[] {
  const list = fields.guardedCalls;
  const isCall = (item: unknown): item is GuardedCall =>
    isFields(item) && typeof item.api === "string" && typeof item.detail === "string" && typeof item.phase === "string";
  if (!Array.isArray(list) || !list.every(isCall)) throw new TypeError("通信の記録の guardedCalls は api・detail・phase を持つ物の配列で書く");
  return list;
}

export function parseTrafficRecord(value: unknown): TrafficRecord {
  if (!isFields(value) || typeof value.mode !== "string" || typeof value.origin !== "string" || typeof value.workers !== "number") {
    throw new TypeError("通信の記録は mode・origin・workers を持つ JSON のオブジェクトで書く");
  }
  return {
    mode: value.mode,
    origin: value.origin,
    operations: readList(value, "operations"),
    requests: readList(value, "requests"),
    outside: readList(value, "outside"),
    navigations: readList(value, "navigations"),
    consoleErrors: readList(value, "consoleErrors"),
    guardedCalls: readCalls(value),
    liveHtmlFindings: readList(value, "liveHtmlFindings"),
    workers: value.workers,
  };
}

function callFinding(call: GuardedCall): string | undefined {
  if (call.api === WEBRTC_API) return `${call.phase}に ${call.detail} を作ろうとした（試験が止めた）。WebRTC の通信は CSP でも網の記録でも止まらない`;
  if (LONG_LIVED_APIS.has(call.api)) return `${call.phase}に ${call.api}（${call.detail}）を起こそうとした（試験が止めた）。ページを閉じた後も動き、試験の外で送れる`;
  if (call.api === WORKER_API && call.phase === AFTER_OPERATIONS_PHASE) {
    return `${call.phase}に Worker（${call.detail}）が起きた。操作から離れて起きた Worker の中で遅らせた送信は、試験の時間の外に出る`;
  }
  return undefined;
}

// 記録から、約束「送らない」を破った所を全部出す。空なら破っていない
export function trafficFindings(record: TrafficRecord): string[] {
  const where = `${record.mode} の回で`;
  return [
    ...record.outside.map((url) => `${where}、配信の外へ要求した: ${url}`),
    ...record.navigations.map((url) => `${where}、ページが配信の外へ移ろうとした: ${url}`),
    ...record.consoleErrors.map((text) => `${where}、画面がエラーを出した（CSP が止めた試みを含む）: ${text}`),
    ...record.guardedCalls.map(callFinding).filter((finding): finding is string => finding !== undefined).map((finding) => `${where}、${finding}`),
    ...record.liveHtmlFindings.map((finding) => `${where}、操作の後の DOM で ${finding}`),
  ];
}
