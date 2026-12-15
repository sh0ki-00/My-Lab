// 賃貸の写真 1 枚から、カメラの位置を全部の手がかりで一度に解く模擬計算（仕様書の付録 A）。
// 実行: node tmp/flow/room-from-photos/camera-check.mjs
// 部屋とカメラを数で置き、写真の点・間取り図・天井の高さに誤差を足して解き、奥の壁までの距離のずれを見る。乱数は固定。
let seed = 20261215;
const uniform = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return (seed + 0.5) / 4294967296; };
const gauss = () => Math.sqrt(-2 * Math.log(uniform())) * Math.cos(2 * Math.PI * uniform());
const quantile = (values, p) => [...values].sort((a, b) => a - b)[Math.floor(p * (values.length - 1))];
const TRIALS = 600;
const PX_PER_MM = Math.hypot(1280, 960) / 43.267;
const LENS_GUESS_MM = 20;
const LENS_SPREAD = 0.3; // レンズの広さの思い込みの幅（対数）。35mm 換算で 11〜36mm に 95% が入る
const CEILING_GUESS = 2.4;
const CEILING_SPREAD = 0.1;
const PLAN_TRUST_CM = 10; // 解く側が信じる間取り図の誤差。本当の誤差は知らない前提で、いつも同じ値にする
const FRAME = { halfWidth: 630, halfHeight: 470 };

// 部屋の座標: 奥の壁が Z = 0、手前が負、床が Y = 0、左の壁が X = 0
const project = ([x, y, z], { logF, yaw, pitch, cx, cy, d }) => {
  const dx = x - cx, dy = y - cy, dz = z + d;
  const right = Math.cos(yaw) * dx - Math.sin(yaw) * dz;
  const ahead = Math.sin(yaw) * dx + Math.cos(yaw) * dz;
  const up = Math.cos(pitch) * dy - Math.sin(pitch) * ahead;
  const depth = Math.sin(pitch) * dy + Math.cos(pitch) * ahead;
  const f = Math.exp(logF);
  return [(f * right) / depth, (f * up) / depth, depth];
};

const solveLinear = (matrix, vector) => {
  const n = vector.length, m = matrix.map((row, i) => [...row, vector[i]]);
  for (let c = 0; c < n; c++) {
    let pivot = c;
    for (let r = c + 1; r < n; r++) if (Math.abs(m[r][c]) > Math.abs(m[pivot][c])) pivot = r;
    [m[c], m[pivot]] = [m[pivot], m[c]];
    for (let r = 0; r < n; r++) if (r !== c) {
      const k = m[r][c] / m[c][c];
      for (let j = c; j <= n; j++) m[r][j] -= k * m[c][j];
    }
  }
  return m.map((row, i) => row[n] / row[i]);
};

// ずれの二乗の合計が最小になる値を、少しずつ動かして探す（Levenberg-Marquardt）
const fit = (residuals, start) => {
  let p = [...start], r = residuals(p), cost = r.reduce((s, v) => s + v * v, 0), damping = 1e-3, normal;
  for (let iteration = 0; iteration < 40; iteration++) {
    const columns = p.map((v, j) => { const q = [...p]; q[j] = v + 1e-6; return residuals(q).map((x, i) => (x - r[i]) / 1e-6); });
    normal = columns.map((a) => columns.map((b) => a.reduce((s, v, i) => s + v * b[i], 0)));
    const gradient = columns.map((a) => -a.reduce((s, v, i) => s + v * r[i], 0));
    const step = solveLinear(normal.map((row, i) => row.map((v, j) => (i === j ? v * (1 + damping) : v))), gradient);
    const next = p.map((v, j) => v + step[j]), nextR = residuals(next), nextCost = nextR.reduce((s, v) => s + v * v, 0);
    if (nextCost < cost) {
      const done = cost - nextCost < 1e-9 * cost;
      p = next; r = nextR; cost = nextCost; damping /= 5;
      if (done) break;
    } else damping *= 5;
    if (damping > 1e9) break;
  }
  return { p, normal };
};

const run = ({ lens, yawDeg, pitchDeg = 0, d, edges, planCm, px, mode, trustCm = PLAN_TRUST_CM, widthOnly = false, cropPx = 0 }) => {
  const errors = [], predicted = [];
  let exceeded = 0;
  for (let t = 0; t < TRIALS; t++) {
    const W = 2.7, H = CEILING_GUESS + CEILING_SPREAD * gauss();
    const truth = { logF: Math.log(lens * PX_PER_MM), yaw: (yawDeg * Math.PI) / 180, pitch: (pitchDeg * Math.PI) / 180, cx: W - 1.05, cy: 1.3, d };
    const planError = planCm / 100, planSigma = trustCm / 100;
    const planW = W + planError * gauss();
    const shift = widthOnly ? 10 : planSigma; // 幅だけが分かるときは、位置の情報を使わない
    const planEdges = edges.map((a) => a + planError * gauss());
    const visible = (a) => [0, H].every((y) => { const [u, v] = project([W, y, -a], truth); return Math.abs(u) < FRAME.halfWidth && Math.abs(v) < FRAME.halfHeight; });
    let nearest = 0.2;
    while (visible(nearest + 0.05) && nearest < d - 0.5) nearest += 0.05;
    const sideDepths = [nearest / 2, nearest];
    const observe = (point) => { const [u, v] = project(point, truth); return [u + cropPx + px * gauss(), v + px * gauss()]; };
    const corners = [[0, 0], [W, 0], [0, H], [W, H]].map(([x, y]) => observe([x, y, 0]));
    const openings = edges.map((a) => [observe([W, 0.9, -a]), observe([W, 2.0, -a])]);
    const borders = sideDepths.map((a) => [observe([W, 0, -a]), observe([W, H, -a])]);
    const residuals = (v) => {
      const pose = { logF: mode === 'fixed' ? Math.log(LENS_GUESS_MM * PX_PER_MM) : v[0], yaw: v[1], pitch: v[2], cx: v[3], cy: v[4], d: v[5] };
      const [w, h, sill, head] = v.slice(6, 10);
      const depths = v.slice(10, 10 + edges.length), free = v.slice(10 + edges.length);
      const out = [];
      const add = (point, seen) => { const [a, b] = project(point, pose); out.push((a - seen[0]) / px, (b - seen[1]) / px); };
      [[0, 0], [w, 0], [0, h], [w, h]].forEach(([x, y], i) => add([x, y, 0], corners[i]));
      sideDepths.forEach((_, i) => { add([w, 0, -free[2 * i]], borders[i][0]); add([w, h, -free[2 * i + 1]], borders[i][1]); });
      out.push((v[0] - Math.log(LENS_GUESS_MM * PX_PER_MM)) / LENS_SPREAD, (w - planW) / planSigma, (h - CEILING_GUESS) / CEILING_SPREAD, (sill - 0.9) / 0.5, (head - 2.0) / 0.3);
      depths.forEach((a, i) => {
        if (mode === 'openings') { add([w, sill, -a], openings[i][0]); add([w, head, -a], openings[i][1]); }
        out.push((a - planEdges[i]) / shift);
      });
      if (widthOnly) out.push((depths[1] - depths[0] - (planEdges[1] - planEdges[0])) / planSigma);
      return out;
    };
    const start = [Math.log(LENS_GUESS_MM * PX_PER_MM), 0, 0, 1.35, 1.4, 3, planW, CEILING_GUESS, 0.9, 2.0, ...planEdges, ...sideDepths.flatMap((a) => [a, a])];
    const { p, normal } = fit(residuals, start);
    errors.push(Math.abs(p[5] - d));
    if (mode !== 'fixed') {
      const expected = 1.96 * Math.sqrt(solveLinear(normal, normal.map((_, i) => (i === 5 ? 1 : 0)))[5]);
      predicted.push(expected);
      if (errors.at(-1) > expected) exceeded++;
    }
  }
  const over = errors.filter((e) => e > 0.5).length / TRIALS;
  const expectation = predicted.length ? `、画面に出す見込み ${(100 * quantile(predicted, 0.5)).toFixed(0)}cm、見込みを超えた割合 ${((100 * exceeded) / TRIALS).toFixed(1)}%` : '';
  return `p95 ${(100 * quantile(errors, 0.95)).toFixed(0)}cm、50cm 超 ${(100 * over).toFixed(1)}%${expectation}`;
};

const base = { lens: 20, yawDeg: 0, d: 3.3, edges: [0.4, 1.2], planCm: 5, px: 4, mode: 'openings' };
console.log('1. 手がかりごとの比較（換算 20mm、間取り図の誤差 5cm、写真の誤差 4px、開口部の辺 0.4m と 1.2m）');
for (const yawDeg of [0, 2, 5, 10, 20]) for (const [name, mode] of [['消失点だけ', 'lines'], ['開口部合わせ', 'openings']]) console.log(`  向き ${yawDeg} 度 ${name}: ${run({ ...base, yawDeg, mode })}`);
for (const lens of [16, 24]) for (const [name, mode] of [['20mm と決め打ち', 'fixed'], ['消失点だけ', 'lines'], ['開口部合わせ', 'openings']]) console.log(`  正面・実際は ${lens}mm ${name}: ${run({ ...base, lens, mode })}`);
console.log('2. 開口部の辺の置き方と間取り図の誤差（正面。解く側はいつも 10cm と信じる）');
for (const d of [3.3, 4.5]) for (const edges of [[0.4, 2.0], [0.4, 1.2], [0.4]]) for (const planCm of [2, 5, 10, 15]) console.log(`  距離 ${d}m 辺 ${edges.join('・')}m 間取り図 ${planCm}cm: ${run({ ...base, d, edges, planCm })}`);
console.log('3. 開口部の幅だけを使うとき（正面。部屋の幅の誤差は幅の誤差と同じ）');
for (const planCm of [2, 5]) for (const edges of [[0.4, 1.2], [0.4, 2.0]]) console.log(`  辺 ${edges.join('・')}m 幅の誤差 ${planCm}cm: ${run({ ...base, edges, planCm, trustCm: planCm, widthOnly: true })}`);
console.log('4. 傾きと、左側だけの切り落とし（正面）');
for (const edges of [[0.4, 2.0], [0.4, 1.2]]) for (const [name, extra] of [['上下に 5 度', { pitchDeg: -5 }], ['中心が幅の 5% ずれる', { cropPx: -64 }], ['中心が幅の 10% ずれる', { cropPx: -128 }]]) console.log(`  辺 ${edges.join('・')}m ${name}: ${run({ ...base, edges, ...extra })}`);
