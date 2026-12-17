// 独立した復号（python3 の Pillow。中身は libjpeg-turbo）を呼ぶ道具（Issue #59）。自作の復号と比べる相手にする。
// 試験からは呼ばない。fixture を作るときと、本物の模様を比べるときだけ使う。python3 は -I で回し、置き場の外のモジュールを読まない。
import { execFileSync } from "node:child_process";

const DECODE = [
  "import sys",
  "from PIL import Image",
  "im = Image.open(sys.argv[1])",
  "sys.stdout.write(im.mode + '\\n')",
  "sys.stdout.flush()",
  "sys.stdout.buffer.write(im.tobytes())",
].join("\n");

const SAVE = [
  "import json, sys",
  "from PIL import Image",
  "w, h, mode, path, options = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3], sys.argv[4], json.loads(sys.argv[5])",
  "im = Image.frombytes('RGB', (w, h), sys.stdin.buffer.read())",
  "im = im.convert('L') if mode == 'L' else im",
  "im.save(path, 'JPEG', **options)",
].join("\n");

const MAX_BUFFER = 1 << 28;
const NEWLINE = 0x0a;

export interface PilImage {
  readonly mode: string;
  readonly data: Uint8Array;
}

export function pilDecode(path: string): PilImage {
  const output = execFileSync("python3", ["-I", "-c", DECODE, path], { maxBuffer: MAX_BUFFER });
  const end = output.indexOf(NEWLINE);
  return { mode: output.subarray(0, end).toString("latin1"), data: output.subarray(end + 1) };
}

export function pilSave(rgb: Uint8Array, widthPx: number, heightPx: number, mode: "RGB" | "L", path: string, options: Readonly<Record<string, unknown>>): void {
  execFileSync("python3", ["-I", "-c", SAVE, String(widthPx), String(heightPx), mode, path, JSON.stringify(options)], { input: rgb });
}

export function pilVersion(): string {
  return execFileSync("python3", ["-I", "-c", "import PIL, PIL.features as f; print(PIL.__version__, 'libjpeg', f.version('jpg'), 'turbo', f.check_feature('libjpeg_turbo'))"], {
    encoding: "utf8",
  }).trim();
}

// 2 つの画素の並びの差。最大と平均（チャンネルごとの値の差の絶対値）
export function pixelDifference(first: Uint8Array, second: Uint8Array): { readonly max: number; readonly mean: number; readonly differing: number } {
  if (first.length !== second.length) throw new Error(`画素の数が違う（${String(first.length)} と ${String(second.length)}）`);
  let max = 0;
  let sum = 0;
  let differing = 0;
  for (let i = 0; i < first.length; i += 1) {
    const diff = Math.abs((first[i] ?? 0) - (second[i] ?? 0));
    if (diff > max) max = diff;
    if (diff !== 0) differing += 1;
    sum += diff;
  }
  return { max, mean: first.length === 0 ? 0 : sum / first.length, differing };
}
