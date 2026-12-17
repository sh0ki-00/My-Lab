// ベースラインの JPEG（SOF0 と SOF1 の 8bit、Huffman）の復号を自作する（Issue #59）。
// 機械をまたいで同じ画素にするため、計算は整数だけで決まった順に行う。浮動小数の数学の関数（sin・cos・pow）は使わない。
// 手順は libjpeg-turbo の既定（整数の IDCT の islow、なめらかな拡大、固定小数の YCbCr→RGB）と同じ式にした。
// 扱う物: 1 成分（グレースケール）と 3 成分、4:4:4・4:2:2・4:2:0・4:4:0、リスタートマーカー、成分ごとに分けたスキャン。
// 扱わない物（分かる誤りで止める）: プログレッシブ（SOF2）、算術符号、12bit、4 成分（CMYK）、DNL。

export interface DecodedImage {
  readonly widthPx: number;
  readonly heightPx: number;
  // 1 はグレースケール、3 は RGB。data は行ごとに左から、1 画素 channels バイト
  readonly channels: 1 | 3;
  readonly data: Uint8Array;
}

export class JpegError extends Error {
  override readonly name = "JpegError";
}

const BLOCK = 8;
const BLOCK_SIZE = 64;
const LOOKAHEAD_BITS = 9;
const MAX_CODE_LENGTH = 16;
const BYTE = 0xff;

// ジグザグの順の番号から、8×8 の並びの番号へ
const ZIGZAG_TO_NATURAL = Uint8Array.from([
  0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4, 5, 12, 19, 26, 33, 40, 48, 41, 34, 27, 20, 13, 6, 7, 14, 21, 28, 35, 42, 49, 56,
  57, 50, 43, 36, 29, 22, 15, 23, 30, 37, 44, 51, 58, 59, 52, 45, 38, 31, 39, 46, 53, 60, 61, 54, 47, 55, 62, 63,
]);

// マーカーの 2 バイト目
const SOI = 0xd8;
const EOI = 0xd9;
const SOS = 0xda;
const DQT = 0xdb;
const DNL = 0xdc;
const DRI = 0xdd;
const DHT = 0xc4;
const SOF0 = 0xc0;
const SOF1 = 0xc1;
const SOF2 = 0xc2;
const RST0 = 0xd0;
const RST7 = 0xd7;
const APP14 = 0xee;
const DAC = 0xcc;

interface HuffmanTable {
  // 先読み 9 bit の表。値は（符号の長さ << 8）| 記号。0 は表に無い（長い符号）
  readonly lookup: Uint16Array;
  readonly maxCode: Int32Array;
  readonly valueOffset: Int32Array;
  readonly values: Uint8Array;
}

interface Component {
  readonly id: number;
  readonly h: number;
  readonly v: number;
  readonly quantTable: number;
  // 縮めた後の幅と高さ（画素）。libjpeg の downsampled_width と downsampled_height
  readonly sampledWidth: number;
  readonly sampledHeight: number;
  // 復号した標本の面。幅はブロックの境まで広げてある
  readonly planeWidth: number;
  readonly plane: Uint8Array;
}

interface Frame {
  readonly width: number;
  readonly height: number;
  readonly components: readonly Component[];
  readonly hMax: number;
  readonly vMax: number;
  readonly mcusPerLine: number;
  readonly mcusPerColumn: number;
}

interface ScanComponent {
  readonly component: Component;
  readonly dc: HuffmanTable;
  readonly ac: HuffmanTable;
  readonly quant: Int32Array;
  predictor: number;
}

const fail = (message: string): never => {
  throw new JpegError(message);
};

function readU16(bytes: Uint8Array, at: number): number {
  const high = bytes[at];
  const low = bytes[at + 1];
  if (high === undefined || low === undefined) return fail(`JPEG が途中で切れている（${String(at)} バイト目）`);
  return (high << 8) | low;
}

function byteAt(bytes: Uint8Array, at: number): number {
  const value = bytes[at];
  if (value === undefined) return fail(`JPEG が途中で切れている（${String(at)} バイト目）`);
  return value;
}

// 先読みの表で、符号 code（長さ length）で始まる 9 bit の値の全部に、長さと記号を書く
function fillLookup(lookup: Uint16Array, code: number, length: number, symbol: number): void {
  const shift = LOOKAHEAD_BITS - length;
  const first = code << shift;
  lookup.fill((length << 8) | symbol, first, first + (1 << shift));
}

// 規格の付録 C の手順で、符号の長さの数と記号の並びから表を作る
function buildHuffman(counts: Uint8Array, values: Uint8Array): HuffmanTable {
  const lookup = new Uint16Array(1 << LOOKAHEAD_BITS);
  const maxCode = new Int32Array(MAX_CODE_LENGTH + 2).fill(-1);
  const valueOffset = new Int32Array(MAX_CODE_LENGTH + 1);
  let code = 0;
  let index = 0;
  for (let length = 1; length <= MAX_CODE_LENGTH; length += 1) {
    const n = counts[length - 1] ?? 0;
    valueOffset[length] = index - code;
    for (let i = 0; i < n; i += 1) {
      if (length <= LOOKAHEAD_BITS) fillLookup(lookup, code, length, values[index] ?? 0);
      code += 1;
      index += 1;
    }
    if (n > 0) maxCode[length] = code - 1;
    if (code > 1 << length) fail("Huffman の表が壊れている（符号が長さに収まらない）");
    code <<= 1;
  }
  // 長さ 17 の番兵。どの 16 bit の値よりも大きい
  maxCode[MAX_CODE_LENGTH + 1] = 0x7fffffff;
  return { lookup, maxCode, valueOffset, values };
}

// 符号の列を読む。0xFF 0x00 は 0xFF に戻し、マーカーに当たったら先は 0 の bit を渡す（libjpeg と同じ）
class BitReader {
  private bits = 0;
  private count = 0;
  private markerHit = false;
  private readonly bytes: Uint8Array;
  public position: number;
  constructor(bytes: Uint8Array, position: number) {
    this.bytes = bytes;
    this.position = position;
  }

  // 次の 1 バイト。0xFF 0x00 は 0xFF に戻し、マーカーに当たった後と終わりの後は 0 を返す
  private nextByte(): number {
    if (this.markerHit || this.position >= this.bytes.length) return 0;
    const next = this.bytes[this.position] ?? 0;
    if (next !== BYTE) {
      this.position += 1;
      return next;
    }
    if (this.bytes[this.position + 1] === 0) {
      this.position += 2;
      return BYTE;
    }
    this.markerHit = true;
    return 0;
  }

  private fill(): void {
    while (this.count <= 24) {
      this.bits = (this.bits << 8) | this.nextByte();
      this.count += 8;
    }
  }

  readBits(length: number): number {
    if (length === 0) return 0;
    if (this.count < length) this.fill();
    this.count -= length;
    return (this.bits >>> this.count) & ((1 << length) - 1);
  }

  // 差分の値を読み、符号を戻す（規格の EXTEND）
  receiveExtend(length: number): number {
    if (length === 0) return 0;
    const value = this.readBits(length);
    return value < 1 << (length - 1) ? value - (1 << length) + 1 : value;
  }

  decode(table: HuffmanTable): number {
    if (this.count < MAX_CODE_LENGTH) this.fill();
    const look = (this.bits >>> (this.count - LOOKAHEAD_BITS)) & ((1 << LOOKAHEAD_BITS) - 1);
    const entry = table.lookup[look] ?? 0;
    if (entry !== 0) {
      this.count -= entry >> 8;
      return entry & BYTE;
    }
    const peek = (this.bits >>> (this.count - MAX_CODE_LENGTH)) & 0xffff;
    for (let length = LOOKAHEAD_BITS + 1; length <= MAX_CODE_LENGTH; length += 1) {
      const code = peek >>> (MAX_CODE_LENGTH - length);
      if (code <= (table.maxCode[length] ?? -1)) {
        this.count -= length;
        return table.values[code + (table.valueOffset[length] ?? 0)] ?? fail("Huffman の符号が表の外を指す");
      }
    }
    return fail("Huffman の符号が表に無い（データが壊れている）");
  }

  // リスタートマーカーの前で、残りの bit を捨てて RSTn を読み飛ばす
  restart(): void {
    this.bits = 0;
    this.count = 0;
    this.markerHit = false;
    let at = this.position;
    while (at < this.bytes.length && !(this.bytes[at] === BYTE && (this.bytes[at + 1] ?? 0) >= RST0 && (this.bytes[at + 1] ?? 0) <= RST7)) at += 1;
    if (at >= this.bytes.length) fail("リスタートマーカー（RSTn）が見つからない");
    this.position = at + 2;
  }

  // スキャンの後の、次のマーカーの位置
  nextMarker(): number {
    let at = this.position;
    while (at + 1 < this.bytes.length) {
      const after = this.bytes[at + 1] ?? 0;
      if (this.bytes[at] === BYTE && after !== 0 && after !== BYTE && (after < RST0 || after > RST7)) return at;
      at += 1;
    }
    return this.bytes.length;
  }
}

// 整数の IDCT（libjpeg の jidctint.c の islow と同じ定数と丸め）。定数は 2^13 倍の固定小数
const CONST_BITS = 13;
const PASS1_BITS = 2;
const FIX_0_298631336 = 2446;
const FIX_0_390180644 = 3196;
const FIX_0_541196100 = 4433;
const FIX_0_765366865 = 6270;
const FIX_0_899976223 = 7373;
const FIX_1_175875602 = 9633;
const FIX_1_501321110 = 12299;
const FIX_1_847759065 = 15137;
const FIX_1_961570560 = 16069;
const FIX_2_053119869 = 16819;
const FIX_2_562915447 = 20995;
const FIX_3_072711026 = 25172;
const RANGE_MASK = 1023;

// 2 の冪で割って丸める。値は 2^53 未満の整数なので、割り算は誤差なく決まる
const descale = (value: number, bits: number): number => Math.floor((value + 2 ** (bits - 1)) / 2 ** bits);

// IDCT の後の値（0 が 128 の中心）を 0〜255 に詰める表。libjpeg の range_limit + CENTERJSAMPLE と同じ並び
const IDCT_RANGE = Uint8Array.from({ length: RANGE_MASK + 1 }, (_, index) => {
  if (index < 128) return index + 128;
  if (index < 512) return 255;
  if (index < 896) return 0;
  return index - 896;
});
const idctClamp = (value: number): number => IDCT_RANGE[value & RANGE_MASK] ?? 0;

// 1 次元の 8 点の IDCT。src の at から step おきの 8 個を周波数の順に読み、出力の 8 個を idctOut に書く（丸める前の値）
const idctOut = new Float64Array(BLOCK);
function idct1d(src: Float64Array, at: number, step: number): void {
  const i0 = src[at] ?? 0;
  const i1 = src[at + step] ?? 0;
  const i2 = src[at + 2 * step] ?? 0;
  const i3 = src[at + 3 * step] ?? 0;
  const i4 = src[at + 4 * step] ?? 0;
  const i5 = src[at + 5 * step] ?? 0;
  const i6 = src[at + 6 * step] ?? 0;
  const i7 = src[at + 7 * step] ?? 0;
  // 偶数の部分
  const z1 = (i2 + i6) * FIX_0_541196100;
  const tmp2 = z1 + i6 * -FIX_1_847759065;
  const tmp3 = z1 + i2 * FIX_0_765366865;
  const tmp0 = (i0 + i4) * 2 ** CONST_BITS;
  const tmp1 = (i0 - i4) * 2 ** CONST_BITS;
  const e0 = tmp0 + tmp3;
  const e1 = tmp1 + tmp2;
  const e2 = tmp1 - tmp2;
  const e3 = tmp0 - tmp3;
  // 奇数の部分
  const a1 = i7 + i1;
  const a2 = i5 + i3;
  const a3 = i7 + i3;
  const a4 = i5 + i1;
  const z5 = (a3 + a4) * FIX_1_175875602;
  const b1 = a1 * -FIX_0_899976223;
  const b2 = a2 * -FIX_2_562915447;
  const b3 = a3 * -FIX_1_961570560 + z5;
  const b4 = a4 * -FIX_0_390180644 + z5;
  const o0 = i7 * FIX_0_298631336 + b1 + b3;
  const o1 = i5 * FIX_2_053119869 + b2 + b4;
  const o2 = i3 * FIX_3_072711026 + b2 + b3;
  const o3 = i1 * FIX_1_501321110 + b1 + b4;
  idctOut[0] = e0 + o3;
  idctOut[7] = e0 - o3;
  idctOut[1] = e1 + o2;
  idctOut[6] = e1 - o2;
  idctOut[2] = e2 + o1;
  idctOut[5] = e2 - o1;
  idctOut[3] = e3 + o0;
  idctOut[4] = e3 - o0;
}

const workspace = new Float64Array(BLOCK_SIZE);
const PASS1_SHIFT = CONST_BITS - PASS1_BITS;
const PASS2_SHIFT = CONST_BITS + PASS1_BITS + 3;

// 量子化を戻した係数（8×8 の並び）を、標本の面の (x, y) に書く。1 回目は列、2 回目は行
function idctBlock(coefficients: Float64Array, plane: Uint8Array, planeWidth: number, x: number, y: number): void {
  for (let column = 0; column < BLOCK; column += 1) {
    let acZero = true;
    for (let row = 1; row < BLOCK && acZero; row += 1) acZero = coefficients[row * BLOCK + column] === 0;
    if (acZero) {
      // 交流の係数が全部 0 の列は、計算しても同じ値になるので近道する（libjpeg と同じ）
      const dc = (coefficients[column] ?? 0) * 2 ** PASS1_BITS;
      for (let row = 0; row < BLOCK; row += 1) workspace[row * BLOCK + column] = dc;
      continue;
    }
    idct1d(coefficients, column, BLOCK);
    for (let row = 0; row < BLOCK; row += 1) workspace[row * BLOCK + column] = descale(idctOut[row] ?? 0, PASS1_SHIFT);
  }
  for (let row = 0; row < BLOCK; row += 1) {
    idct1d(workspace, row * BLOCK, 1);
    const out = (y + row) * planeWidth + x;
    for (let k = 0; k < BLOCK; k += 1) plane[out + k] = idctClamp(descale(idctOut[k] ?? 0, PASS2_SHIFT));
  }
}

const coefficients = new Float64Array(BLOCK_SIZE);

function decodeBlock(reader: BitReader, scan: ScanComponent, blockX: number, blockY: number): void {
  coefficients.fill(0);
  const dcLength = reader.decode(scan.dc);
  scan.predictor += reader.receiveExtend(dcLength);
  coefficients[0] = scan.predictor * (scan.quant[0] ?? 0);
  for (let k = 1; k < BLOCK_SIZE; ) {
    const symbol = reader.decode(scan.ac);
    const run = symbol >> 4;
    const length = symbol & 15;
    if (length === 0) {
      if (run !== 15) break;
      k += 16;
      continue;
    }
    k += run;
    if (k >= BLOCK_SIZE) fail("AC 係数が 8×8 の外に出た（データが壊れている）");
    coefficients[ZIGZAG_TO_NATURAL[k] ?? 0] = reader.receiveExtend(length) * (scan.quant[k] ?? 0);
    k += 1;
  }
  const { component } = scan;
  idctBlock(coefficients, component.plane, component.planeWidth, blockX * BLOCK, blockY * BLOCK);
}

interface ParseState {
  readonly quant: (Int32Array | undefined)[];
  readonly dc: (HuffmanTable | undefined)[];
  readonly ac: (HuffmanTable | undefined)[];
  frame: Frame | null;
  restartInterval: number;
  adobeTransform: number | null;
  sawJfif: boolean;
}

function readQuantTables(bytes: Uint8Array, start: number, end: number, state: ParseState): void {
  let at = start;
  while (at < end) {
    const tableSpec = byteAt(bytes, at);
    const precision = tableSpec >> 4;
    const id = tableSpec & 15;
    if (id > 3) fail(`量子化の表の番号 ${String(id)} は 0〜3 の外`);
    const table = new Int32Array(BLOCK_SIZE);
    at += 1;
    for (let k = 0; k < BLOCK_SIZE; k += 1) {
      table[k] = precision === 0 ? byteAt(bytes, at + k) : readU16(bytes, at + k * 2);
    }
    at += precision === 0 ? BLOCK_SIZE : BLOCK_SIZE * 2;
    state.quant[id] = table;
  }
}

function readHuffmanTables(bytes: Uint8Array, start: number, end: number, state: ParseState): void {
  let at = start;
  while (at < end) {
    const tableSpec = byteAt(bytes, at);
    const tableClass = tableSpec >> 4;
    const id = tableSpec & 15;
    if (id > 3 || tableClass > 1) fail(`Huffman の表の番号 ${String(tableSpec)} が範囲の外`);
    const counts = bytes.slice(at + 1, at + 1 + MAX_CODE_LENGTH);
    const total = counts.reduce((sum, n) => sum + n, 0);
    const values = bytes.slice(at + 1 + MAX_CODE_LENGTH, at + 1 + MAX_CODE_LENGTH + total);
    if (counts.length !== MAX_CODE_LENGTH || values.length !== total) fail("Huffman の表が途中で切れている");
    (tableClass === 0 ? state.dc : state.ac)[id] = buildHuffman(counts, values);
    at += 1 + MAX_CODE_LENGTH + total;
  }
}

function readFrame(bytes: Uint8Array, start: number): Frame {
  const precision = byteAt(bytes, start);
  if (precision !== 8) fail(`標本の精度 ${String(precision)}bit は扱わない（8bit だけ）`);
  const height = readU16(bytes, start + 1);
  const width = readU16(bytes, start + 3);
  if (height === 0) fail("高さ 0 の JPEG（DNL で後から決める形）は扱わない");
  if (width === 0) fail("幅 0 の JPEG は読めない");
  const count = byteAt(bytes, start + 5);
  if (count !== 1 && count !== 3) fail(`成分の数 ${String(count)} は扱わない（1 か 3 だけ。CMYK は扱わない）`);
  const raw = Array.from({ length: count }, (_, index) => {
    const at = start + 6 + index * 3;
    const sampling = byteAt(bytes, at + 1);
    const h = sampling >> 4;
    const v = sampling & 15;
    if (h < 1 || h > 4 || v < 1 || v > 4) fail(`標本化の比 ${String(h)}×${String(v)} が範囲の外`);
    return { id: byteAt(bytes, at), h, v, quantTable: byteAt(bytes, at + 2) };
  });
  const hMax = Math.max(...raw.map((c) => c.h));
  const vMax = Math.max(...raw.map((c) => c.v));
  const mcusPerLine = Math.ceil(width / (BLOCK * hMax));
  const mcusPerColumn = Math.ceil(height / (BLOCK * vMax));
  const components = raw.map((c): Component => {
    const planeWidth = mcusPerLine * c.h * BLOCK;
    return {
      ...c,
      sampledWidth: Math.ceil((width * c.h) / hMax),
      sampledHeight: Math.ceil((height * c.v) / vMax),
      planeWidth,
      plane: new Uint8Array(planeWidth * mcusPerColumn * c.v * BLOCK),
    };
  });
  return { width, height, components, hMax, vMax, mcusPerLine, mcusPerColumn };
}

function scanComponents(bytes: Uint8Array, start: number, state: ParseState, frame: Frame): ScanComponent[] {
  const count = byteAt(bytes, start);
  const list = Array.from({ length: count }, (_, index): ScanComponent => {
    const id = byteAt(bytes, start + 1 + index * 2);
    const tables = byteAt(bytes, start + 2 + index * 2);
    const component = frame.components.find((c) => c.id === id) ?? fail(`スキャンの成分 ${String(id)} がフレームに無い`);
    const dc = state.dc[tables >> 4] ?? fail(`DC の Huffman の表 ${String(tables >> 4)} が無い`);
    const ac = state.ac[tables & 15] ?? fail(`AC の Huffman の表 ${String(tables & 15)} が無い`);
    const quant = state.quant[component.quantTable] ?? fail(`量子化の表 ${String(component.quantTable)} が無い`);
    return { component, dc, ac, quant, predictor: 0 };
  });
  const after = start + 1 + count * 2;
  const spectralStart = byteAt(bytes, after);
  const spectralEnd = byteAt(bytes, after + 1);
  const approximation = byteAt(bytes, after + 2);
  if (spectralStart !== 0 || spectralEnd !== BLOCK_SIZE - 1 || approximation !== 0) {
    fail("ベースラインでないスキャン（係数の範囲か近似の bit）は扱わない");
  }
  return list;
}

// 1 つのスキャンを復号する。返すのはスキャンの後のマーカーの位置
function decodeScan(bytes: Uint8Array, entropyStart: number, scan: ScanComponent[], frame: Frame, restartInterval: number): number {
  const reader = new BitReader(bytes, entropyStart);
  const [single] = scan;
  const interleaved = scan.length > 1;
  const columns = interleaved || single === undefined ? frame.mcusPerLine : Math.ceil(single.component.sampledWidth / BLOCK);
  const rows = interleaved || single === undefined ? frame.mcusPerColumn : Math.ceil(single.component.sampledHeight / BLOCK);
  const total = columns * rows;
  for (let mcu = 0; mcu < total; mcu += 1) {
    if (restartInterval > 0 && mcu > 0 && mcu % restartInterval === 0) {
      reader.restart();
      for (const item of scan) item.predictor = 0;
    }
    const mcuX = mcu % columns;
    const mcuY = Math.floor(mcu / columns);
    if (!interleaved && single !== undefined) {
      decodeBlock(reader, single, mcuX, mcuY);
      continue;
    }
    decodeInterleavedMcu(reader, scan, mcuX, mcuY);
  }
  return reader.nextMarker();
}

// 成分を交ぜたスキャンの MCU を 1 つ読む。成分ごとに、横 h × 縦 v 個の 8×8 を左上から行の順に読む
function decodeInterleavedMcu(reader: BitReader, scan: ScanComponent[], mcuX: number, mcuY: number): void {
  for (const item of scan) {
    const { h, v } = item.component;
    for (let block = 0; block < h * v; block += 1) {
      decodeBlock(reader, item, mcuX * h + (block % h), mcuY * v + Math.floor(block / h));
    }
  }
}

// 横 2 倍・縦 1 倍の 1 行（libjpeg の h2v1_fancy_upsample）。at(列, 行) は端で止めた標本、row は書く先の 1 行
function upsampleRowH2V1(at: (x: number, y: number) => number, y: number, sampledWidth: number, row: Uint8Array): void {
  for (let x = 0; x < row.length; x += 1) {
    const i = x >> 1;
    const near = at(i, y) * 3;
    // 左右の端は、外の標本の代わりに端の標本を使う（libjpeg の端の特別な扱いと同じ値になる）
    row[x] = (x & 1) === 0 ? (i === 0 ? at(0, y) : (near + at(i - 1, y) + 1) >> 2) : i === sampledWidth - 1 ? at(i, y) : (near + at(i + 1, y) + 2) >> 2;
  }
}

// 横 2 倍・縦 2 倍の 1 行（libjpeg の h2v2_fancy_upsample）。sums は列ごとの「近い行の 3 倍 + 遠い行」
function upsampleRowH2V2(sums: Int32Array, sampledWidth: number, row: Uint8Array): void {
  for (let x = 0; x < row.length; x += 1) {
    const i = x >> 1;
    const here = sums[i] ?? 0;
    if ((x & 1) === 0) row[x] = i === 0 ? (here * 4 + 8) >> 4 : (here * 3 + (sums[i - 1] ?? 0) + 8) >> 4;
    else row[x] = i === sampledWidth - 1 ? (here * 4 + 7) >> 4 : (here * 3 + (sums[i + 1] ?? 0) + 7) >> 4;
  }
}

// 縮めた成分を元の大きさに戻す。libjpeg-turbo のなめらかな拡大（jdsample.c の fancy）と同じ式と丸め
function upsample(component: Component, frame: Frame): Uint8Array {
  const { width, height } = frame;
  const sx = frame.hMax / component.h;
  const sy = frame.vMax / component.v;
  const { plane, planeWidth, sampledWidth, sampledHeight } = component;
  const at = (x: number, y: number): number => plane[Math.min(y, sampledHeight - 1) * planeWidth + Math.min(Math.max(x, 0), sampledWidth - 1)] ?? 0;
  const rowAt = (y: number): number => Math.min(Math.max(y, 0), sampledHeight - 1);
  const out = new Uint8Array(width * height);
  if (sx === 1 && sy === 1) {
    for (let y = 0; y < height; y += 1) out.set(plane.subarray(y * planeWidth, y * planeWidth + width), y * width);
    return out;
  }
  const smooth = sampledWidth > 1 || sx === 1;
  if (sx === 2 && sy === 1 && smooth) {
    for (let y = 0; y < height; y += 1) upsampleRowH2V1(at, y, sampledWidth, out.subarray(y * width, (y + 1) * width));
    return out;
  }
  if (sx === 1 && sy === 2) {
    for (let y = 0; y < height; y += 1) {
      const j = y >> 1;
      const other = rowAt((y & 1) === 0 ? j - 1 : j + 1);
      const bias = (y & 1) === 0 ? 1 : 2;
      for (let x = 0; x < width; x += 1) out[y * width + x] = (at(x, j) * 3 + at(x, other) + bias) >> 2;
    }
    return out;
  }
  if (sx === 2 && sy === 2 && smooth) {
    const sums = new Int32Array(sampledWidth);
    for (let y = 0; y < height; y += 1) {
      const near = (y >> 1) * planeWidth;
      const far = rowAt((y & 1) === 0 ? (y >> 1) - 1 : (y >> 1) + 1) * planeWidth;
      // 列ごとに、近い行の 3 倍と遠い行の和を先に作る（libjpeg の thiscolsum）
      for (let i = 0; i < sampledWidth; i += 1) sums[i] = (plane[near + i] ?? 0) * 3 + (plane[far + i] ?? 0);
      upsampleRowH2V2(sums, sampledWidth, out.subarray(y * width, (y + 1) * width));
    }
    return out;
  }
  // ほかの整数の比は、同じ標本を並べる（libjpeg の int_upsample と同じ）
  if (!Number.isInteger(sx) || !Number.isInteger(sy)) fail(`標本化の比 ${String(sx)}×${String(sy)} が整数でない`);
  for (let y = 0; y < height; y += 1) {
    for (let x = 0; x < width; x += 1) out[y * width + x] = at(Math.floor(x / sx), Math.floor(y / sy));
  }
  return out;
}

// YCbCr→RGB の固定小数の表（libjpeg の jdcolor.c と同じ。2^16 倍、0.5 の丸め）
const SCALE_BITS = 16;
const ONE_HALF = 1 << (SCALE_BITS - 1);
const fix = (value: number): number => Math.floor(value * (1 << SCALE_BITS) + 0.5);
const CENTER = 128;
const CR_R = Int32Array.from({ length: 256 }, (_, i) => (fix(1.402) * (i - CENTER) + ONE_HALF) >> SCALE_BITS);
const CB_B = Int32Array.from({ length: 256 }, (_, i) => (fix(1.772) * (i - CENTER) + ONE_HALF) >> SCALE_BITS);
const CR_G = Int32Array.from({ length: 256 }, (_, i) => -fix(0.71414) * (i - CENTER));
const CB_G = Int32Array.from({ length: 256 }, (_, i) => -fix(0.34414) * (i - CENTER) + ONE_HALF);
const clamp255 = (value: number): number => (value < 0 ? 0 : value > 255 ? 255 : value);

// 3 成分が RGB のままか、YCbCr か。libjpeg の default_decompress_parms と同じ決め方
function isPlainRgb(frame: Frame, state: ParseState): boolean {
  if (state.sawJfif) return false;
  if (state.adobeTransform !== null) return state.adobeTransform === 0;
  const ids = frame.components.map((c) => c.id);
  return ids[0] === 0x52 && ids[1] === 0x47 && ids[2] === 0x42;
}

function toOutput(frame: Frame, state: ParseState): DecodedImage {
  const { width, height } = frame;
  const planes = frame.components.map((component) => upsample(component, frame));
  const [first, second, third] = planes;
  if (first === undefined) return fail("成分が無い");
  if (second === undefined || third === undefined) return { widthPx: width, heightPx: height, channels: 1, data: first };
  const pixels = new Uint8Array(width * height * 3);
  const plain = isPlainRgb(frame, state);
  for (let i = 0; i < width * height; i += 1) {
    const y = first[i] ?? 0;
    const cb = second[i] ?? 0;
    const cr = third[i] ?? 0;
    if (plain) {
      pixels[i * 3] = y;
      pixels[i * 3 + 1] = cb;
      pixels[i * 3 + 2] = cr;
      continue;
    }
    pixels[i * 3] = clamp255(y + (CR_R[cr] ?? 0));
    pixels[i * 3 + 1] = clamp255(y + (((CB_G[cb] ?? 0) + (CR_G[cr] ?? 0)) >> SCALE_BITS));
    pixels[i * 3 + 2] = clamp255(y + (CB_B[cb] ?? 0));
  }
  return { widthPx: width, heightPx: height, channels: 3, data: pixels };
}

function unsupportedFrame(marker: number): string {
  if (marker === SOF2) return "プログレッシブの JPEG（SOF2）は扱わない。ベースラインで書き出した物を使う";
  if (marker >= 0xc9) return `算術符号の JPEG（SOF${String(marker - SOF0)}）は扱わない`;
  return `ベースラインでない JPEG（SOF${String(marker - SOF0)}）は扱わない`;
}

function readApp(bytes: Uint8Array, marker: number, start: number, end: number, state: ParseState): void {
  const tag = String.fromCharCode(...bytes.subarray(start, Math.min(start + 5, end)));
  if (marker === 0xe0 && tag === "JFIF\u0000") state.sawJfif = true;
  if (marker === APP14 && tag === "Adobe" && end - start >= 12) state.adobeTransform = byteAt(bytes, start + 11);
}

// 1 つのマーカーの区間を読む。返すのは次のマーカーの位置
function readSegment(bytes: Uint8Array, marker: number, at: number, state: ParseState): number {
  const length = readU16(bytes, at);
  const start = at + 2;
  const end = at + length;
  if (end > bytes.length) fail("マーカーの区間が JPEG の外まで続く");
  if (marker === DQT) readQuantTables(bytes, start, end, state);
  else if (marker === DHT) readHuffmanTables(bytes, start, end, state);
  else if (marker === SOF0 || marker === SOF1) state.frame = readFrame(bytes, start);
  else if (marker === DRI) state.restartInterval = readU16(bytes, start);
  else if (marker === DNL) fail("DNL のマーカーは扱わない");
  else if (marker === DAC) fail("算術符号の表（DAC）は扱わない");
  else if (marker >= 0xc0 && marker <= 0xcf && marker !== DHT) fail(unsupportedFrame(marker));
  else if (marker >= 0xe0 && marker <= 0xef) readApp(bytes, marker, start, end, state);
  else if (marker === SOS) {
    const frame = state.frame ?? fail("フレーム（SOF）より前にスキャンがある");
    return decodeScan(bytes, end, scanComponents(bytes, start, state, frame), frame, state.restartInterval);
  }
  return end;
}

export function decodeJpeg(bytes: Uint8Array): DecodedImage {
  if (bytes[0] !== BYTE || bytes[1] !== SOI) fail("JPEG の始まり（SOI）が無い");
  const state: ParseState = { quant: [], dc: [], ac: [], frame: null, restartInterval: 0, adobeTransform: null, sawJfif: false };
  let at = 2;
  let ended = false;
  let scans = 0;
  while (at < bytes.length && !ended) {
    if (bytes[at] !== BYTE) fail(`マーカーのあるべき ${String(at)} バイト目に 0xFF が無い`);
    while (bytes[at] === BYTE) at += 1;
    const marker = byteAt(bytes, at);
    at += 1;
    if (marker === EOI) ended = true;
    else if (marker === SOI || (marker >= RST0 && marker <= RST7)) continue;
    else {
      if (marker === SOS) scans += 1;
      at = readSegment(bytes, marker, at, state);
    }
  }
  const frame = state.frame ?? fail("フレーム（SOF0）が無い");
  if (scans === 0) fail("スキャン（SOS）が無い");
  return toOutput(frame, state);
}

// 1 画素を RGB の 3 バイトで返す。グレースケールは 3 つに同じ値を入れる
export function toRgb(image: DecodedImage): Uint8Array {
  if (image.channels === 3) return image.data;
  const rgb = new Uint8Array(image.data.length * 3);
  image.data.forEach((value, index) => {
    rgb[index * 3] = value;
    rgb[index * 3 + 1] = value;
    rgb[index * 3 + 2] = value;
  });
  return rgb;
}
