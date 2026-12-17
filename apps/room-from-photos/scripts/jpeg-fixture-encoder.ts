// 試験の fixture を作るためだけの、小さなベースラインの JPEG の書き出し（Issue #59）。
// Pillow では作れない形（4:4:0 の標本化、成分ごとに分けたスキャン）を作り、復号の試験に使う。
// 画質は問わない。Huffman の表は全部の記号に同じ長さの符号を割り当てる単純な形にする（DC は 4bit、AC は 8bit）。

export interface EncoderComponent {
  readonly id: number;
  readonly h: number;
  readonly v: number;
}

export interface EncodeOptions {
  readonly widthPx: number;
  readonly heightPx: number;
  // 1 成分ならグレースケールの値、3 成分なら RGB（1 画素 3 バイト）
  readonly pixels: Uint8Array;
  readonly components: readonly EncoderComponent[];
  readonly interleaved: boolean;
  readonly restartInterval: number;
  readonly quality: number;
}

const BLOCK = 8;
const ZIGZAG_TO_NATURAL = [
  0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4, 5, 12, 19, 26, 33, 40, 48, 41, 34, 27, 20, 13, 6, 7, 14, 21, 28, 35, 42, 49, 56,
  57, 50, 43, 36, 29, 22, 15, 23, 30, 37, 44, 51, 58, 59, 52, 45, 38, 31, 39, 46, 53, 60, 61, 54, 47, 55, 62, 63,
];
// 規格の付録 K の輝度の量子化表（ジグザグでなく 8×8 の並び）
const BASE_QUANT = [
  16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55, 14, 13, 16, 24, 40, 57, 69, 56, 14, 17, 22, 29, 51, 87, 80, 62, 18, 22,
  37, 56, 68, 109, 103, 77, 24, 35, 55, 64, 81, 104, 113, 92, 49, 64, 78, 87, 103, 121, 120, 101, 72, 92, 95, 98, 112, 100, 103, 99,
];
const DC_SYMBOLS = Array.from({ length: 12 }, (_, index) => index);
const AC_SYMBOLS = [0x00, 0xf0, ...Array.from({ length: 160 }, (_, index) => ((index / 10) << 4) | ((index % 10) + 1))];
const DC_LENGTH = 4;
const AC_LENGTH = 8;

class BitWriter {
  readonly bytes: number[] = [];
  private buffer = 0;
  private count = 0;

  write(value: number, length: number): void {
    for (let bit = length - 1; bit >= 0; bit -= 1) {
      this.buffer = (this.buffer << 1) | ((value >> bit) & 1);
      this.count += 1;
      if (this.count === BLOCK) this.flushByte();
    }
  }

  private flushByte(): void {
    this.bytes.push(this.buffer);
    if (this.buffer === 0xff) this.bytes.push(0);
    this.buffer = 0;
    this.count = 0;
  }

  // 残りの bit を 1 で埋めてバイトの境にそろえる
  align(): void {
    while (this.count !== 0) this.write(1, 1);
  }
}

function quantTable(quality: number): number[] {
  const scale = quality < 50 ? 5000 / quality : 200 - quality * 2;
  return BASE_QUANT.map((value) => Math.min(255, Math.max(1, Math.floor((value * scale + 50) / 100))));
}

function category(value: number): number {
  let magnitude = Math.abs(value);
  let bits = 0;
  while (magnitude > 0) {
    magnitude >>= 1;
    bits += 1;
  }
  return bits;
}

function writeValue(writer: BitWriter, value: number, bits: number): void {
  writer.write(value < 0 ? value + (1 << bits) - 1 : value, bits);
}

// 浮動小数の DCT（fixture を作るだけなので、機械をまたいだ一致は問わない。作った物は git に入れる）
function forwardDct(block: readonly number[]): number[] {
  const out = new Array<number>(64).fill(0);
  for (let v = 0; v < BLOCK; v += 1) {
    for (let u = 0; u < BLOCK; u += 1) out[v * BLOCK + u] = dctCoefficient(block, u, v);
  }
  return out;
}

// 8×8 の 1 つの周波数 (u, v) の係数
function dctCoefficient(block: readonly number[], u: number, v: number): number {
  let sum = 0;
  for (let y = 0; y < BLOCK; y += 1) {
    for (let x = 0; x < BLOCK; x += 1) {
      sum += (block[y * BLOCK + x] ?? 0) * Math.cos(((2 * x + 1) * u * Math.PI) / 16) * Math.cos(((2 * y + 1) * v * Math.PI) / 16);
    }
  }
  const cu = u === 0 ? Math.SQRT1_2 : 1;
  const cv = v === 0 ? Math.SQRT1_2 : 1;
  return (cu * cv * sum) / 4;
}

interface Plane {
  readonly width: number;
  readonly height: number;
  readonly values: Float64Array;
}

function componentPlanes(options: EncodeOptions): Plane[] {
  const { widthPx: w, heightPx: h, pixels, components } = options;
  const full: Float64Array[] =
    components.length === 1
      ? [Float64Array.from(pixels)]
      : [0, 1, 2].map((channel) =>
          Float64Array.from({ length: w * h }, (_, i) => {
            const r = pixels[i * 3] ?? 0;
            const g = pixels[i * 3 + 1] ?? 0;
            const b = pixels[i * 3 + 2] ?? 0;
            if (channel === 0) return 0.299 * r + 0.587 * g + 0.114 * b;
            if (channel === 1) return -0.168736 * r - 0.331264 * g + 0.5 * b + 128;
            return 0.5 * r - 0.418688 * g - 0.081312 * b + 128;
          }),
        );
  const hMax = Math.max(...components.map((c) => c.h));
  const vMax = Math.max(...components.map((c) => c.v));
  return components.map((component, index) => {
    const sx = hMax / component.h;
    const sy = vMax / component.v;
    const width = Math.ceil(w / sx);
    const height = Math.ceil(h / sy);
    const source = full[index] ?? new Float64Array(w * h);
    // 縮めるときは、範囲の中の画素の平均にする
    const values = Float64Array.from({ length: width * height }, (_, at) => {
      const x0 = (at % width) * sx;
      const y0 = Math.floor(at / width) * sy;
      let sum = 0;
      let n = 0;
      for (let y = y0; y < Math.min(y0 + sy, h); y += 1) {
        for (let x = x0; x < Math.min(x0 + sx, w); x += 1) {
          sum += source[y * w + x] ?? 0;
          n += 1;
        }
      }
      return sum / n;
    });
    return { width, height, values };
  });
}

function blockOf(plane: Plane, blockX: number, blockY: number): number[] {
  const block = new Array<number>(64);
  for (let y = 0; y < BLOCK; y += 1) {
    for (let x = 0; x < BLOCK; x += 1) {
      const px = Math.min(blockX * BLOCK + x, plane.width - 1);
      const py = Math.min(blockY * BLOCK + y, plane.height - 1);
      block[y * BLOCK + x] = (plane.values[py * plane.width + px] ?? 0) - 128;
    }
  }
  return block;
}

function encodeBlock(writer: BitWriter, block: readonly number[], quant: readonly number[], previousDc: number): number {
  const coefficients = forwardDct(block);
  const zigzag = ZIGZAG_TO_NATURAL.map((natural) => Math.round((coefficients[natural] ?? 0) / (quant[natural] ?? 1)));
  const dc = zigzag[0] ?? 0;
  const diff = dc - previousDc;
  const dcBits = category(diff);
  writer.write(DC_SYMBOLS.indexOf(dcBits), DC_LENGTH);
  writeValue(writer, diff, dcBits);
  let run = 0;
  for (let k = 1; k < 64; k += 1) {
    const value = zigzag[k] ?? 0;
    if (value === 0) {
      run += 1;
      continue;
    }
    while (run > 15) {
      writer.write(AC_SYMBOLS.indexOf(0xf0), AC_LENGTH);
      run -= 16;
    }
    const bits = category(value);
    writer.write(AC_SYMBOLS.indexOf((run << 4) | bits), AC_LENGTH);
    writeValue(writer, value, bits);
    run = 0;
  }
  if (run > 0) writer.write(AC_SYMBOLS.indexOf(0x00), AC_LENGTH);
  return dc;
}

const u16 = (value: number): number[] => [value >> 8, value & 0xff];
const segment = (marker: number, body: readonly number[]): number[] => [0xff, marker, ...u16(body.length + 2), ...body];

function huffmanSegment(): number[] {
  const table = (tableSpec: number, length: number, symbols: readonly number[]): number[] => {
    const counts = new Array<number>(16).fill(0);
    counts[length - 1] = symbols.length;
    return [tableSpec, ...counts, ...symbols];
  };
  return segment(0xc4, [...table(0x00, DC_LENGTH, DC_SYMBOLS), ...table(0x10, AC_LENGTH, AC_SYMBOLS)]);
}

interface ScanBlock {
  readonly component: number;
  readonly blockX: number;
  readonly blockY: number;
}

function scanOrder(options: EncodeOptions, planes: readonly Plane[], only: number | null): ScanBlock[][] {
  const { components } = options;
  if (only !== null) {
    const plane = planes[only];
    if (plane === undefined) return [];
    const columns = Math.ceil(plane.width / BLOCK);
    const rows = Math.ceil(plane.height / BLOCK);
    return Array.from({ length: columns * rows }, (_, at) => [{ component: only, blockX: at % columns, blockY: Math.floor(at / columns) }]);
  }
  const hMax = Math.max(...components.map((c) => c.h));
  const vMax = Math.max(...components.map((c) => c.v));
  const columns = Math.ceil(options.widthPx / (BLOCK * hMax));
  const rows = Math.ceil(options.heightPx / (BLOCK * vMax));
  return Array.from({ length: columns * rows }, (_, at) =>
    components.flatMap((component, index) =>
      Array.from({ length: component.h * component.v }, (_, k) => ({
        component: index,
        blockX: (at % columns) * component.h + (k % component.h),
        blockY: Math.floor(at / columns) * component.v + Math.floor(k / component.h),
      })),
    ),
  );
}

function encodeScan(options: EncodeOptions, planes: readonly Plane[], quant: readonly number[], only: number | null): number[] {
  const { components, restartInterval } = options;
  const scanComponents = only === null ? components : components.filter((_, index) => index === only);
  const header = segment(0xda, [scanComponents.length, ...scanComponents.flatMap((c) => [c.id, 0x00]), 0, 63, 0]);
  const writer = new BitWriter();
  const previous = components.map(() => 0);
  scanOrder(options, planes, only).forEach((mcu, index) => {
    if (restartInterval > 0 && index > 0 && index % restartInterval === 0) {
      writer.align();
      writer.bytes.push(0xff, 0xd0 + ((index / restartInterval - 1) % 8));
      previous.fill(0);
    }
    for (const item of mcu) {
      const plane = planes[item.component];
      if (plane === undefined) continue;
      previous[item.component] = encodeBlock(writer, blockOf(plane, item.blockX, item.blockY), quant, previous[item.component] ?? 0);
    }
  });
  writer.align();
  return [...header, ...writer.bytes];
}

export function encodeBaselineJpeg(options: EncodeOptions): Uint8Array {
  const { widthPx, heightPx, components } = options;
  const quant = quantTable(options.quality);
  const planes = componentPlanes(options);
  const jfif = segment(0xe0, [0x4a, 0x46, 0x49, 0x46, 0, 1, 1, 0, 0, 1, 0, 1, 0, 0]);
  const dqt = segment(0xdb, [0x00, ...ZIGZAG_TO_NATURAL.map((natural) => quant[natural] ?? 1)]);
  const sof = segment(0xc0, [8, ...u16(heightPx), ...u16(widthPx), components.length, ...components.flatMap((c) => [c.id, (c.h << 4) | c.v, 0])]);
  const dri = options.restartInterval > 0 ? segment(0xdd, u16(options.restartInterval)) : [];
  const scans = options.interleaved ? [encodeScan(options, planes, quant, null)] : components.map((_, index) => encodeScan(options, planes, quant, index));
  return Uint8Array.from([0xff, 0xd8, ...jfif, ...dqt, ...sof, ...huffmanSegment(), ...dri, ...scans.flat(), 0xff, 0xd9]);
}
