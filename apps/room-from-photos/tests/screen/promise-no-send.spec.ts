// 約束「送らない」の通信の半分（仕様書 9 章、Issue #84 の完了の条件 2）。サインインしない間の全部の操作をしている間の通信を全部記録し、
// 配信の住所（試験のサーバーの origin）の外への要求が 0 回であることを見る。サインインしたあとの通信は #90 で足す。
// csp.spec.ts は「外へ読みに行くと CSP が止める」を見る。この試験は「画面の操作では、そもそも外へ送ろうとしない」を見る。
// 回し方は 2 通り。CSP を効かせた配る物と、CSP を外した物。CSP が止めた要求は網に出ないので、外した回で全部の試みを数える。
// CSP は meta と、preview のサーバーの応答のヘッダー（vite.config.ts）の 2 か所にある。ヘッダーの CSP は Worker にも効き、
// bypassCSP では外れないので、外した回は応答からヘッダーを取り除く。
// 遅らせた処理（setTimeout ほか）は、ページの時計を入れ替え、操作の後に 10 分進めて試験の中で起こす。Worker の中の時計は進まない。
// そのため、操作から離れて起きた Worker を落とす（中で遅らせた送信は、CSP を外した回では見えない）。
// 操作は、操作のたびに部品を拾い直し、新しい部品が出なくなるまで回す。キーボードの主なキーも押す。
// WebRTC・SharedWorker・ServiceWorker は、ページの読み込みの前に包み、作られたら止めて記録に入れる。STUN の UDP は CSP でも網でも見えない。
// 外への要求は route で、外への WebSocket は routeWebSocket で止めて数え、本当には送らない。npm run check:promises がこの試験を回す。
import { mkdirSync, writeFileSync } from "node:fs";
import { request as httpRequest } from "node:http";
import { join } from "node:path";
import { expect, test, type BrowserContext, type Locator, type Page, type Request } from "@playwright/test";
import { loadDestinations } from "../../config/destinations.ts";
import { evaluateHtmlNavigation } from "../../scripts/promises/no-send-html.ts";
import {
  AFTER_OPERATIONS_PHASE,
  RECORD_DIR_VARIABLE,
  trafficFindings,
  type GuardedCall,
  type TrafficRecord,
} from "../../scripts/promises/traffic-record.ts";
import { buildCsp } from "../../src/security/csp.ts";

interface Traffic {
  readonly requests: string[];
  readonly outside: string[];
  readonly navigations: string[];
  // routeWebSocket が、つながずに閉じた WebSocket（ページの WebSocket だけ。Worker の中の WebSocket には効かない）
  readonly closedSockets: string[];
  // つなげなかった WebSocket と、その理由。Worker の中の WebSocket は、閉じた口の代理（playwright.promises.config.ts）で落ちる
  readonly socketErrors: string[];
}

interface Watch {
  phase: string;
  readonly calls: GuardedCall[];
}

const NETWORK_PROTOCOLS = new Set(["http:", "https:", "ws:", "wss:"]);
// 押せる物と入れられる物。ここに当たって、下の操作の表に無い種類の部品があれば、試験を落として操作を足させる
const CONTROLS = [
  "button", "input", "select", "textarea", "a[href]", "summary", "[contenteditable]", "[tabindex]", "[role=button]", "[role=link]",
  "[role=checkbox]", "[role=radio]", "[role=switch]", "[role=slider]", "[role=tab]", "[role=menuitem]", "[role=option]",
  "[role=textbox]", "[role=combobox]",
];
// 操作した部品に付ける印。操作のたびに、印の無い部品だけを拾い直す
const OPERATED = "data-promise-operated";
const FRESH_CONTROLS = CONTROLS.map((selector) => `${selector}:not([${OPERATED}])`).join(", ");
const TEXT_INPUT_TYPES = new Set(["text", "search", "number", "email", "url", "tel", "password", ""]);
// フォーカスを移すキーと、フォーカスした部品に押すキー
const KEYS = ["Enter", "Space", "Escape", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"];
const SAMPLE_TEXT = "1";
const DRAG_DISTANCE_PX = 55;
const WHEEL_DELTA_PX = 89;
// 計算（Worker）が終わり、押せない部品が 0 個に戻るまでの上限。見本の計算は 3 秒
const SETTLE_TIMEOUT_MS = 15_000;
// 操作の後に進める時計の長さ（10 分）。setTimeout で遅らせた送信を、試験の中で起こす
const LONG_RUN = "10:00";
// 時計を進めた後に、起きた処理の要求が網に出るのを待つ長さ
const QUIET_MS = 987;
// 新しい部品を拾い直す回数と、操作の数の上限。超えたら、画面が部品を出し続けているとみて落とす
const MAX_ROUNDS = 8;
const MAX_OPERATIONS = 89;
const GUARD_BINDING = "__promiseGuard";
const CSP_HEADER = "content-security-policy";
// ページの読み込みの前に入れる包み。作られた時点で記録の関数を呼ぶ。WebRTC と長く生きる Worker は、作らせずに止める
const GUARD_SCRIPT = `(() => {
  const report = (api, detail) => { void window.${GUARD_BINDING}?.(api, String(detail)); };
  for (const name of ["RTCPeerConnection", "webkitRTCPeerConnection"]) {
    if (!(name in window)) continue;
    const blocked = function () { report("WebRTC", name); throw new DOMException(name + " は約束の試験が止めた", "SecurityError"); };
    Object.defineProperty(window, name, { value: blocked, configurable: true, writable: true });
  }
  if (typeof window.SharedWorker === "function") {
    const blocked = function (url) { report("SharedWorker", url); throw new DOMException("SharedWorker は約束の試験が止めた", "SecurityError"); };
    Object.defineProperty(window, "SharedWorker", { value: blocked, configurable: true, writable: true });
  }
  const NativeWorker = window.Worker;
  const Watched = class extends NativeWorker { constructor(url, options) { report("Worker", url); super(url, options); } };
  Object.defineProperty(window, "Worker", { value: Watched, configurable: true, writable: true });
  if (navigator.serviceWorker) {
    navigator.serviceWorker.register = (url) => {
      report("ServiceWorker", url);
      return Promise.reject(new DOMException("ServiceWorker は約束の試験が止めた", "SecurityError"));
    };
  }
})();`;

function isOutside(url: string, origin: string): boolean {
  const parsed = new URL(url);
  return NETWORK_PROTOCOLS.has(parsed.protocol) && parsed.origin !== origin;
}

async function recordTraffic(context: BrowserContext, page: Page, origin: string): Promise<Traffic> {
  const traffic: Traffic = { requests: [], outside: [], navigations: [], closedSockets: [], socketErrors: [] };
  const note = (url: string): void => {
    traffic.requests.push(url);
    if (isOutside(url, origin)) traffic.outside.push(url);
  };
  // context の request は、ページと Worker の両方の要求を拾う
  context.on("request", (request) => {
    note(request.url());
    if (request.isNavigationRequest() && request.frame() === page.mainFrame() && isOutside(request.url(), origin)) {
      traffic.navigations.push(request.url());
    }
  });
  // page の websocket は、Worker の中の WebSocket も拾う
  page.on("websocket", (socket) => {
    note(socket.url());
    socket.on("socketerror", (error) => {
      traffic.socketErrors.push(`${socket.url()} ${error}`);
    });
  });
  await context.route(
    (url) => isOutside(url.href, origin),
    (route) => route.abort(),
  );
  await context.routeWebSocket(
    (url) => isOutside(url.href, origin),
    (socket) => {
      if (!traffic.requests.includes(socket.url())) note(socket.url());
      traffic.closedSockets.push(socket.url());
      return socket.close();
    },
  );
  return traffic;
}

async function watchApis(context: BrowserContext): Promise<Watch> {
  const watch: Watch = { phase: "読み込み", calls: [] };
  await context.exposeBinding(GUARD_BINDING, (_source, api: string, detail: string) => {
    watch.calls.push({ api, detail, phase: watch.phase });
  });
  await context.addInitScript({ content: GUARD_SCRIPT });
  return watch;
}

// 配信のサーバーから直に取る。route.fetch は context の代理（閉じた口）を通るので使わない
async function fetchDirect(request: Request): Promise<{ status: number; headers: Record<string, string>; body: Buffer }> {
  return new Promise((resolve, reject) => {
    const outgoing = httpRequest(request.url(), { method: request.method(), headers: request.headers() }, (response) => {
      const chunks: Buffer[] = [];
      response.on("data", (chunk: Buffer) => chunks.push(chunk));
      response.on("end", () => {
        const headers = Object.entries(response.headers).filter(([name]) => name !== CSP_HEADER);
        resolve({ status: response.statusCode ?? 0, headers: Object.fromEntries(headers.map(([name, value]) => [name, String(value)])), body: Buffer.concat(chunks) });
      });
    });
    outgoing.on("error", reject);
    outgoing.end(request.postDataBuffer() ?? undefined);
  });
}

// CSP を外した回は、応答のヘッダーの CSP を取り除く（ヘッダーの CSP は bypassCSP では外れず、Worker の中で止めた試みが見えなくなる）
async function removeCspHeader(context: BrowserContext, origin: string): Promise<void> {
  await context.route(
    (url) => url.origin === origin,
    async (route) => {
      await route.fulfill(await fetchDirect(route.request()));
    },
  );
}

// 部品に番号の印を付け、その印で指す locator を返す。印を付けた後は、拾い直しの対象から外れる
async function markControl(page: Page, control: Locator, serial: number): Promise<{ marked: Locator; kind: string; name: string }> {
  const described = await control.evaluate(
    (element, { mark, value }) => {
      element.setAttribute(mark, value);
      const type = element.getAttribute("type") ?? "";
      const role = element.getAttribute("role") ?? "";
      const name = element.getAttribute("aria-label") ?? element.textContent;
      return { kind: [element.tagName.toLowerCase(), type, role].join(":"), name: name.trim() };
    },
    { mark: OPERATED, value: String(serial) },
  );
  return { marked: page.locator(`[${OPERATED}="${String(serial)}"]`), ...described };
}

async function operateControl(control: Locator, kind: string): Promise<string | undefined> {
  const [tag = "", type = "", role = ""] = kind.split(":");
  await expect(control).toBeEnabled({ timeout: SETTLE_TIMEOUT_MS });
  if (tag === "button" || role === "button") {
    await control.click();
    return "押す";
  }
  if ((tag === "input" && TEXT_INPUT_TYPES.has(type)) || tag === "textarea") {
    await control.fill(SAMPLE_TEXT);
    return "入れる";
  }
  if (tag === "input" && (type === "checkbox" || type === "radio")) {
    await control.check();
    return "選ぶ";
  }
  if (tag === "select") {
    await control.selectOption({ index: 0 });
    return "選ぶ";
  }
  return undefined;
}

// 印の無い部品を 1 つずつ拾って操作する。操作で現れた部品も、次の拾い直しで操作する
async function operateFreshControls(page: Page, watch: Watch, operations: string[]): Promise<number> {
  let count = 0;
  for (;;) {
    const control = page.locator(FRESH_CONTROLS).filter({ visible: true }).first();
    if ((await control.count()) === 0) return count;
    if (operations.length >= MAX_OPERATIONS) throw new Error(`操作が ${String(MAX_OPERATIONS)} 回を超えた。画面が部品を出し続けている`);
    const { marked, kind, name } = await markControl(page, control, operations.length);
    watch.phase = `操作「${name}」の間`;
    const verb = await operateControl(marked, kind);
    if (verb === undefined) throw new Error(`操作の仕方を知らない部品 ${kind}「${name}」がある。この試験に操作を足す`);
    operations.push(`${verb}: ${name}`);
    count += 1;
  }
}

async function operateCanvases(page: Page, operations: string[]): Promise<void> {
  for (const canvas of await page.locator("canvas").all()) {
    const box = await canvas.boundingBox();
    if (box === null) continue;
    const centerX = box.x + box.width / 2;
    const centerY = box.y + box.height / 2;
    await page.mouse.move(centerX, centerY);
    await page.mouse.down();
    await page.mouse.move(centerX + DRAG_DISTANCE_PX, centerY + DRAG_DISTANCE_PX);
    await page.mouse.up();
    await page.mouse.wheel(0, WHEEL_DELTA_PX);
    operations.push(`つかんで動かす・ホイールを回す: ${(await canvas.getAttribute("aria-label")) ?? "canvas"}`);
  }
}

// Tab でフォーカスを 1 つずつ移し、止まった所ごとに主なキーを押す
async function pressKeys(page: Page, watch: Watch, stops: number, operations: string[]): Promise<void> {
  watch.phase = "キーボードの操作の間";
  for (let stop = 0; stop <= stops; stop += 1) {
    await page.keyboard.press("Tab");
    for (const key of KEYS) await page.keyboard.press(key);
  }
  operations.push(`キー: Tab で ${String(stops + 1)} か所に止まり、${KEYS.join("・")} を押す`);
}

async function operateEverything(page: Page, watch: Watch): Promise<string[]> {
  const operations: string[] = [];
  for (let round = 0; round < MAX_ROUNDS; round += 1) {
    const fresh = await operateFreshControls(page, watch, operations);
    if (round === 0) {
      await operateCanvases(page, operations);
      await pressKeys(page, watch, operations.length, operations);
    }
    await expect(page.locator(":disabled")).toHaveCount(0, { timeout: SETTLE_TIMEOUT_MS });
    watch.phase = AFTER_OPERATIONS_PHASE;
    await page.clock.runFor(LONG_RUN);
    await page.waitForTimeout(QUIET_MS);
    if (round > 0 && fresh === 0) return operations;
  }
  throw new Error(`部品を ${String(MAX_ROUNDS)} 回拾い直しても、新しい部品が出続けた`);
}

function writeRecord(fileName: string, record: TrafficRecord): void {
  const dir = process.env[RECORD_DIR_VARIABLE];
  if (dir === undefined || dir === "") return;
  mkdirSync(dir, { recursive: true });
  writeFileSync(join(dir, fileName), JSON.stringify(record, null, 2));
}

async function runAllOperations(page: Page, context: BrowserContext, baseURL: string | undefined, mode: string): Promise<TrafficRecord> {
  const origin = new URL(baseURL ?? "").origin;
  const traffic = await recordTraffic(context, page, origin);
  const watch = await watchApis(context);
  const consoleErrors: string[] = [];
  const noteError = (text: string): void => {
    consoleErrors.push(text);
  };
  page.on("console", (message) => {
    if (message.type() === "error") noteError(message.text());
  });
  let workers = 0;
  page.on("worker", (worker) => {
    workers += 1;
    worker.on("console", (message) => {
      if (message.type() === "error") noteError(`Worker ${worker.url()}: ${message.text()}`);
    });
  });

  await page.clock.install();
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  const operations = await operateEverything(page, watch);
  const liveHtmlFindings = evaluateHtmlNavigation(await page.content(), loadDestinations());
  const { requests, outside, navigations } = traffic;
  return { mode, origin, operations, requests, outside, navigations, consoleErrors, guardedCalls: watch.calls, liveHtmlFindings, workers };
}

function expectNothingSent(record: TrafficRecord): void {
  expect(trafficFindings(record)).toEqual([]);
  expect(record.operations.length).toBeGreaterThan(0);
  expect(record.workers).toBeGreaterThan(0);
  expect(record.requests.some((url) => url.includes("/assets/sample-worker-"))).toBe(true);
}

test.describe("CSP を効かせた配る物", () => {
  test("全部の操作の間と、時計を 10 分進めた間、配信の外への要求が 0 回（Worker を含む）", async ({ page, context, baseURL }) => {
    const record = await runAllOperations(page, context, baseURL, "CSP あり");
    writeRecord("csp.json", record);
    expectNothingSent(record);
  });

  test("CSP が効いている（head の直下の meta、文書と Worker の応答のヘッダー、外への fetch が止まる）", async ({ page, context, baseURL }) => {
    const policy = buildCsp(loadDestinations());
    // 画面が WebRTC で送っても外へ出ないよう、この試験でも包みと網の記録を入れる（判定は上の試験が受け持つ）
    await recordTraffic(context, page, new URL(baseURL ?? "").origin);
    await watchApis(context);
    const workerResponse = page.waitForResponse((response) => response.url().includes("/assets/sample-worker-"));
    const response = await page.goto("/");
    expect(response?.headers()[CSP_HEADER]).toBe(policy);
    await expect(page.locator('head > meta[http-equiv="Content-Security-Policy" i]')).toHaveAttribute("content", policy);
    await page.getByRole("button", { name: "見本の計算を始める" }).click();
    expect((await workerResponse).headers()[CSP_HEADER]).toBe(policy);
    // 違反の知らせを待つ。fetch が終わってから QUIET_MS 待っても来なければ、CSP が効いていない
    const violated = await page.evaluate(
      async ({ url, waitMs }) =>
        new Promise<string>((resolve) => {
          document.addEventListener("securitypolicyviolation", (event) => {
            resolve(event.effectiveDirective);
          });
          const settle = (): void => {
            setTimeout(() => {
              resolve("違反の知らせが無い");
            }, waitMs);
          };
          void fetch(url).then(settle, settle);
        }),
      { url: "https://csp-probe.test/", waitMs: QUIET_MS },
    );
    expect(violated).toBe("connect-src");
  });
});

test.describe("CSP を外した物", () => {
  test.use({ bypassCSP: true });

  test("CSP が止める前の試みも数え、全部の操作の間と、時計を 10 分進めた間、配信の外への要求が 0 回（Worker を含む）", async ({
    page,
    context,
    baseURL,
  }) => {
    await removeCspHeader(context, new URL(baseURL ?? "").origin);
    const record = await runAllOperations(page, context, baseURL, "CSP を外す");
    writeRecord("no-csp.json", record);
    expectNothingSent(record);
  });
});

// 記録の網そのものの確かめ。住所は試験の中だけの作り物（.test は実在しない名前の予約）で、全部の応答を route で返す
const PROBE_ORIGIN = "http://worker-probe.test";
const PROBE_OUTSIDE = "https://outside.test/from-worker";
const PROBE_SOCKET = "wss://outside.test/from-worker-socket";
const PROBE_PAGE_SOCKET = "wss://outside.test/from-page-socket";
const PROBE_LATER = "https://outside.test/later-button";
const PROBE_DELAYED = "https://outside.test/after-3-minutes";

function probeFiles(main: string, worker = ""): Readonly<Record<string, { readonly contentType: string; readonly body: string }>> {
  return {
    "/": { contentType: "text/html; charset=utf-8", body: "<title>待つ</title><h1>網の確かめ</h1><script src='/main.js'></script>" },
    "/main.js": { contentType: "text/javascript; charset=utf-8", body: main },
    "/worker.js": { contentType: "text/javascript; charset=utf-8", body: worker },
  };
}

async function serveProbe(context: BrowserContext, files: ReturnType<typeof probeFiles>): Promise<void> {
  await context.route(`${PROBE_ORIGIN}/**`, (route) => {
    const file = files[new URL(route.request().url()).pathname];
    return file === undefined ? route.abort() : route.fulfill(file);
  });
}

test("記録の網は、Worker の中から外へ出る要求と WebSocket を拾い、どの WebSocket も外へつながらない", async ({ page, context }) => {
  const traffic = await recordTraffic(context, page, PROBE_ORIGIN);
  const main = [
    "const worker = new Worker('/worker.js', { type: 'module' }); worker.onmessage = (event) => { document.title = event.data; };",
    `const socket = new WebSocket('${PROBE_PAGE_SOCKET}'); socket.onerror = () => undefined;`,
  ].join("\n");
  const worker = [
    `const socket = new WebSocket('${PROBE_SOCKET}');`,
    "socket.onerror = () => undefined;",
    `fetch('${PROBE_OUTSIDE}').then(() => postMessage('届いた'), () => postMessage('止まった'));`,
  ].join("\n");
  await serveProbe(context, probeFiles(main, worker));

  await page.goto(`${PROBE_ORIGIN}/`);
  await expect(page).toHaveTitle("止まった");
  // ページの WebSocket は routeWebSocket がつながずに閉じ、Worker の中の WebSocket は閉じた口の代理で落ちる
  await expect.poll(() => traffic.closedSockets).toEqual([PROBE_PAGE_SOCKET]);
  await expect.poll(() => traffic.socketErrors).toEqual([expect.stringMatching(/^wss:\/\/outside\.test\/from-worker-socket .*ERR_PROXY_CONNECTION_FAILED/)]);
  expect([...traffic.outside].sort()).toEqual([PROBE_OUTSIDE, PROBE_PAGE_SOCKET, PROBE_SOCKET].sort());
});

test("操作で後から現れる部品も操作し、時計を進めて遅らせた送信と移動も拾い、WebRTC と遅れた Worker を記録する", async ({ page, context }) => {
  const traffic = await recordTraffic(context, page, PROBE_ORIGIN);
  const watch = await watchApis(context);
  const main = [
    "const first = document.createElement('button'); first.textContent = '最初'; document.body.append(first);",
    "first.addEventListener('click', () => {",
    "  if (document.getElementById('later') !== null) return;",
    "  const later = document.createElement('button'); later.id = 'later'; later.textContent = '後から'; document.body.append(later);",
    `  later.addEventListener('click', () => { fetch('${PROBE_LATER}').catch(() => undefined); });`,
    "});",
    `setTimeout(() => { fetch('${PROBE_DELAYED}').catch(() => undefined); }, 180000);`,
    "setTimeout(() => { new Worker('/worker.js', { type: 'module' }); }, 120000);",
    "setTimeout(() => { try { new RTCPeerConnection(); } catch { document.title = 'WebRTC を止めた'; } }, 60000);",
  ].join("\n");
  await serveProbe(context, probeFiles(main));

  await page.clock.install();
  await page.goto(`${PROBE_ORIGIN}/`);
  const operations = await operateEverything(page, watch);
  expect(operations.filter((operation) => operation.startsWith("押す"))).toEqual(["押す: 最初", "押す: 後から"]);
  expect([...new Set(traffic.outside)].sort()).toEqual([PROBE_DELAYED, PROBE_LATER]);
  expect(watch.calls.map((call) => `${call.api} ${call.phase}`)).toEqual([`WebRTC ${AFTER_OPERATIONS_PHASE}`, `Worker ${AFTER_OPERATIONS_PHASE}`]);
});

test("ページの読み込みの後に、主のフレームが外へ移ろうとしたことを、要求とは別に拾う", async ({ page, context }) => {
  const traffic = await recordTraffic(context, page, PROBE_ORIGIN);
  await serveProbe(context, probeFiles(`setTimeout(() => { location.href = '${PROBE_OUTSIDE}'; }, 5000);`));

  await page.clock.install();
  await page.goto(`${PROBE_ORIGIN}/`);
  await page.clock.runFor(LONG_RUN);
  await expect.poll(() => traffic.navigations).toEqual([PROBE_OUTSIDE]);
});
