// 家具の写真 1〜3 枚と外形寸法から、撮った位置と部品の寸法を一度に解く模擬計算（仕様書の付録 A）。
// 実行: node tmp/flow/room-from-photos/furniture-check.mjs
// 机（天板と脚 4 本）を数で置き、写った角に誤差を足して解き、部品の寸法のずれを見る。写真は使わない。乱数は固定。
let seed = 20261216;
const uniform = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return (seed + 0.5) / 4294967296; };
const gauss = () => Math.sqrt(-2 * Math.log(uniform())) * Math.cos(2 * Math.PI * uniform());
const quantile = (values, p) => [...values].sort((a, b) => a - b)[Math.floor(p * (values.length - 1))];
const TRIALS = 400;
const IMAGE_PX = 1000;

// 家具の座標: 床の中央が原点、X が幅、Y が高さ、Z が奥行き。カメラは家具の中心を見る
const project = ([x, y, z], [logF, yaw, pitch, u0, v0, distance], centerY) => {
  const px = x, py = y - centerY, pz = z;
  const right = Math.cos(yaw) * px - Math.sin(yaw) * pz;
  const away = Math.sin(yaw) * px + Math.cos(yaw) * pz;
  const up = Math.cos(pitch) * py + Math.sin(pitch) * away;
  const depth = distance + Math.cos(pitch) * away - Math.sin(pitch) * py;
  const f = Math.exp(logF);
  return [u0 + (f * right) / depth, v0 + (f * up) / depth];
};

// 部品の寸法: 幅・奥行き・高さ・天板の厚み・脚の太さ・脚の引っ込み
const cornersOf = ([w, d, h, top, leg, inset], yaw) => {
  const side = yaw >= 0 ? 1 : -1; // 手前に見える側
  const points = [];
  for (const sx of [-1, 1]) for (const sz of [-1, 1]) points.push([(sx * w) / 2, h, (sz * d) / 2]);
  points.push([-w / 2, h - top, -d / 2], [w / 2, h - top, -d / 2]);
  const x = w / 2 - inset, z = d / 2 - inset;
  for (const sx of [-1, 1]) points.push([sx * x, 0, -z], [sx * (x - leg), 0, -z]);
  if (Math.abs(yaw) > 0.05) points.push([-side * (w / 2), h - top, d / 2], [-side * x, 0, z], [-side * x, 0, z - leg]);
  return points;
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

const DESK = [1.2, 0.6, 0.72, 0.03, 0.05, 0.04];
const NAMES = ['幅', '奥行き', '高さ', '天板の厚み', '脚の太さ', '脚の引っ込み'];
// 大きく外れた点の重みを下げる（Cauchy）。5% の点は線の拾い違い、10% の点は見えないと置く
const soften = (z) => Math.sign(z) * 2 * Math.sqrt(Math.log(1 + (z / 2) ** 2));
const run = ({ yaws, distance, px, known, messy = false, robust = false }) => {
  const errors = DESK.map(() => []);
  for (let t = 0; t < TRIALS; t++) {
    const label = DESK.slice(0, 3).map((v) => v + 0.005 * gauss()); // 表示の許容差 ±1cm を 95% の幅と見る
    const views = yaws.map((deg) => {
      const yaw = (deg * Math.PI) / 180;
      const truth = [Math.log((0.75 * IMAGE_PX * distance) / 1.2), yaw, 0.26, 0, 0, distance];
      const seen = cornersOf(DESK, yaw).map((p) => {
        if (messy && uniform() < 0.1) return null;
        const wrong = messy && uniform() < 0.05 ? 30 : px;
        return project(p, truth, 0.36).map((v) => v + wrong * gauss());
      });
      return { yaw, seen, start: [Math.log(0.75 * IMAGE_PX * 2.5 / 1.2), yaw * 0.8, 0.2, 0, 0, 2.5] };
    });
    const residuals = (v) => {
      const size = v.slice(0, 6), out = [];
      views.forEach(({ yaw, seen }, i) => {
        const pose = v.slice(6 + 6 * i, 12 + 6 * i);
        cornersOf(size, yaw).forEach((p, k) => seen[k] && project(p, pose, 0.36).forEach((value, axis) => {
          const z = (value - seen[k][axis]) / px;
          out.push(robust ? soften(z) : z);
        }));
        out.push((pose[0] - views[i].start[0]) / 1.0); // レンズはほとんど分からないと置く
      });
      size.forEach((value, k) => { if (k < 3) { if (known || k === 0) out.push((value - label[k]) / 0.005); } else out.push((value - 0.05) / 0.1); });
      return out;
    };
    const { p } = fit(residuals, [label[0], known ? label[1] : 0.8, known ? label[2] : 0.8, 0.05, 0.05, 0.05, ...views.flatMap((view) => view.start)]);
    errors.forEach((list, k) => list.push(100 * Math.abs(p[k] - DESK[k])));
  }
  return errors.map((list, k) => `${NAMES[k]} ${quantile(list, 0.95).toFixed(1)}cm`).join('、');
};

for (const [name, yaws] of [['斜め 1 枚', [35]], ['正面 1 枚', [0]], ['正面と斜めの 2 枚', [0, 35]], ['左右の斜めと正面の 3 枚', [-35, 0, 35]]]) {
  for (const distance of [2.5, 6]) for (const known of [false, true]) {
    console.log(`${name} / 距離 ${distance}m / ${known ? '幅・奥行き・高さが分かる' : '幅だけ分かる'}: ${run({ yaws, distance, px: 2, known })}`);
  }
}
for (const px of [1, 4]) console.log(`斜め 1 枚 / 距離 2.5m / 写真の誤差 ${px}px / 幅・奥行き・高さが分かる: ${run({ yaws: [35], distance: 2.5, px, known: true })}`);
for (const [name, yaws] of [['斜め 1 枚', [35]], ['正面と斜めの 2 枚', [0, 35]], ['左右の斜めと正面の 3 枚', [-35, 0, 35]], ['正面 1 枚', [0]]]) for (const robust of [false, true]) {
  console.log(`${name} / 5% は拾い違い・10% は見えない / ${robust ? '外れた点の重みを下げる' : 'そのまま'}: ${run({ yaws, distance: 2.5, px: 2, known: true, messy: true, robust })}`);
}
