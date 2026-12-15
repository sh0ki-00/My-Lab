// 寸法・撮り方・向きの模擬計算（仕様書の付録 A）。カメラの位置は camera-check.mjs。実行: node tmp/flow/room-from-photos/geometry-check.mjs
// 写真は使わない。部屋とカメラを数で置き、角の位置に誤差を足して、解いた値のずれを見る。乱数は固定。
let seed = 12345;
const uniform = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return (seed + 0.5) / 4294967296; };
const gauss = () => Math.sqrt(-2 * Math.log(uniform())) * Math.cos(2 * Math.PI * uniform());
const quantile = (values, p) => [...values].sort((a, b) => a - b)[Math.floor(p * (values.length - 1))];
const percent = (x) => `${(100 * x).toFixed(1)}%`;
const TRIALS = 4000;
const DIAGONAL_35MM = 43.267;

// A: 壁 4 面の縦横比だけから、部屋の幅と奥行き（天井の高さを 1 とした比）を解く
const room = { width: 2.7, depth: 3.6, height: 2.4 };
for (const cornerPx of [2, 4, 8]) {
  const errors = [];
  for (let t = 0; t < TRIALS; t++) {
    const ratio = (w, h) => {
      const scale = 1000 / Math.max(w, h);
      const side = (length) => length * scale + cornerPx * Math.SQRT2 * gauss();
      return side(w) / side(h);
    };
    const mean = (w) => Math.sqrt(ratio(w, room.height) * ratio(w, room.height));
    errors.push(Math.max(...[room.width, room.depth].map((w) => Math.abs(mean(w) * room.height / w - 1))));
  }
  console.log(`A 壁 4 面 / 角の誤差 ${cornerPx}px: 寸法の誤差 p95 ${percent(quantile(errors, 0.95))}`);
}

// B: 壁・床・天井の全体を 1 枚（4:3）に収めるのに要る距離
const needed = (w, h, lens) => Math.min(Math.max(w / 0.8, h / 0.6), Math.max(w / 0.6, h / 0.8)) / DIAGONAL_35MM * lens;
for (const [name, w, d] of [['4.5 帖', 2.6, 2.8], ['6 帖', 2.7, 3.6], ['8 帖', 3.6, 3.6]]) for (const lens of [13, 24]) {
  console.log(`B ${name} / 換算 ${lens}mm: 短い壁 ${needed(w, 2.4, lens).toFixed(2)}m、長い壁 ${needed(d, 2.4, lens).toFixed(2)}m、床と天井 ${needed(w, d, lens).toFixed(2)}m（長い壁の前で下がれるのは ${(w - 0.3).toFixed(1)}m）`);
}

// C: 写真の奥の壁の縦横比から、間取り図のどちらの辺かを天井の高さ（2.1〜2.7m）だけで決められる割合
for (const [w, d] of [[2.7, 3.6], [2.5, 4.2], [2.6, 2.8], [3.0, 3.0]]) {
  let decided = 0;
  for (let t = 0; t < TRIALS; t++) {
    const ratio = (w / 2.4) * (1 + 0.02 * gauss());
    const fits = (side) => side / ratio >= 2.1 && side / ratio <= 2.7;
    if (fits(w) && !fits(d)) decided++;
  }
  console.log(`C ${w}m × ${d}m: 短い辺と長い辺を区別できる割合 ${percent(decided / TRIALS)}`);
}
