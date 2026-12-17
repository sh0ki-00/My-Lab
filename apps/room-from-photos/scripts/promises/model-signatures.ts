// 学習済みのモデルの形式を、拡張子ではなくファイルの先頭の印で見分ける。拡張子を替えて置かれても見つけるため。
// gzip・brotli・zstd で縮めたファイルは、頭を展開してから印を見る。zip は目次（中央ディレクトリ）の全部の名前を見る。
// 印の無い形式（ONNX・TensorFlow の SavedModel・Core ML・Caffe は protobuf で、先頭が決まらない）は、ここでは見ない。
// それらは拡張子の一覧（parts-policy.json の modelFileExtensions）と、動かす部品の名前で見る。
import { brotliDecompressSync, constants, gunzipSync, zstdDecompressSync } from "node:zlib";

export const HEAD_BYTES = 4096;

export interface FileHead {
  readonly path: string;
  readonly size: number;
  // ファイルの先頭の HEAD_BYTES バイト（短いファイルは全部）
  readonly head: Uint8Array;
  // zip の目次にある全部の名前。zip でないか、目次が読めないときは無い
  readonly zipNames?: readonly string[];
  // ファイルの中身の全部。配る dist のファイルだけが持つ（埋め込んだ印を探すため）
  readonly content?: Uint8Array;
}

interface Signature {
  readonly format: string;
  readonly matches: (file: FileHead) => boolean;
}

const SAFETENSORS_HEADER_START = 8;
const OPEN_BRACE = 0x7b;
// JSON の空白（空白・タブ・改行・復帰）
const JSON_SPACES = new Set([0x20, 0x09, 0x0a, 0x0d]);
const ZIP_NAME_LENGTH_AT = 26;
const ZIP_NAME_AT = 30;
const FLATBUFFER_IDENTIFIER_AT = 4;
const IDENTIFIER_LENGTH = 4;
// HDF5 は、先頭に利用者の領域を置くと、印が 512・1024・2048 バイト目に移る（HDF5 の仕様の superblock の節）
const HDF5_OFFSETS = [0, 512, 1024, 2048];
const HDF5_MARK = "\x89HDF\r\n\x1a\n";
// PyTorch の古い形式（pickle）の先頭。pickle の版 2 と、torch.save が最初に書く魔法の数 0x1950a86a20f9469cfc6c
const TORCH_LEGACY_MARK = "\x80\x02\x8a\x0a\x6c\xfc\x9c\x46\xf9\x20\x6a\xa8\x50\x19";
const ZIP_MARK = "PK\x03\x04";
const ZIPPED_MODEL_NAMES = [".tflite", ".onnx", ".ort", "data.pkl", ".safetensors", ".gguf"];
const GZIP_MARK = "\x1f\x8b";
const ZSTD_MARK = "\x28\xb5\x2f\xfd";
const BROTLI_SUFFIX = ".br";
// 縮めた物の外側の拡張子。外した名前でも拡張子を見る
export const COMPRESSED_SUFFIXES = [".gz", BROTLI_SUFFIX, ".zst"];
// 先頭以外に埋めた形式の印（PNG の後ろに GGUF を付けた物ほか）。偶然に当たらないよう、8 バイト以上の並びだけを置く
const EMBEDDED_MARKS: readonly { readonly format: string; readonly mark: string }[] = [
  { format: "GGUF", mark: "GGUF\x01\x00\x00\x00" },
  { format: "GGUF", mark: "GGUF\x02\x00\x00\x00" },
  { format: "GGUF", mark: "GGUF\x03\x00\x00\x00" },
  { format: "HDF5", mark: HDF5_MARK },
  { format: "PyTorch（pickle）", mark: TORCH_LEGACY_MARK },
];

// バイトを 1 つずつ同じ番号の文字にする。TextDecoder の "latin1" は windows-1252 になり、0x80〜0x9f の番号が変わるので使わない
function bytesToText(bytes: Uint8Array): string {
  return String.fromCharCode(...bytes);
}

function textAt(head: Uint8Array, start: number, length: number): string {
  return bytesToText(head.subarray(start, start + length));
}

function isSafetensors(file: FileHead): boolean {
  if (file.head.length <= SAFETENSORS_HEADER_START) return false;
  const headerLength = new DataView(file.head.buffer, file.head.byteOffset, SAFETENSORS_HEADER_START).getBigUint64(0, true);
  if (headerLength < 2n || headerLength > BigInt(file.size - SAFETENSORS_HEADER_START)) return false;
  if (file.head[SAFETENSORS_HEADER_START] !== OPEN_BRACE) return false;
  const header = bytesToText(file.head.subarray(SAFETENSORS_HEADER_START));
  return header.includes('"dtype"') || header.includes('"__metadata__"');
}

// zip の最初の項目の名前。PyTorch の .pt は archive/data.pkl から、MediaPipe の .task は .tflite から始まる
function firstZipEntry(file: FileHead): string {
  if (textAt(file.head, 0, ZIP_MARK.length) !== ZIP_MARK || file.head.length < ZIP_NAME_AT) return "";
  const nameLength = new DataView(file.head.buffer, file.head.byteOffset).getUint16(ZIP_NAME_LENGTH_AT, true);
  return textAt(file.head, ZIP_NAME_AT, nameLength).toLowerCase();
}

// 目次が読めたら目次の全部の名前、読めなければ最初の項目の名前で見る
export function zipEntryNames(file: FileHead): readonly string[] {
  const names = file.zipNames ?? [firstZipEntry(file)];
  return names.map((name) => name.toLowerCase()).filter((name) => name !== "");
}

// TensorFlow.js の model.json。拡張子は問わず、JSON の中身に重みの目録か網の形があるかで見る
function isTfjsModelJson(file: FileHead): boolean {
  // 先頭の空白を飛ばした 1 字が { の物だけを文字に直す（全部のファイルを文字に直すと遅い）
  const first = file.head.findIndex((byte) => !JSON_SPACES.has(byte));
  if (first < 0 || file.head[first] !== OPEN_BRACE) return false;
  const text = bytesToText(file.head);
  return text.includes('"weightsManifest"') || text.includes('"modelTopology"');
}

const SIGNATURES: readonly Signature[] = [
  // llama.cpp の GGUF。先頭 4 バイトが "GGUF"（ggml の docs/gguf.md）
  { format: "GGUF", matches: (file) => textAt(file.head, 0, IDENTIFIER_LENGTH) === "GGUF" },
  // GGUF より前の ggml・ggmf・ggjt。魔法の数を小さい桁から書くので、文字の並びが逆になる
  { format: "GGML", matches: (file) => ["lmgg", "fmgg", "tjgg"].includes(textAt(file.head, 0, IDENTIFIER_LENGTH)) },
  // TensorFlow Lite。FlatBuffers の識別子 "TFL3" が 4 バイト目から入る（schema.fbs の file_identifier）
  { format: "TFLite", matches: (file) => textAt(file.head, FLATBUFFER_IDENTIFIER_AT, IDENTIFIER_LENGTH) === "TFL3" },
  // ONNX Runtime の ORT 形式。onnxruntime-web 1.31.1 の inference-session.ts が識別子 "ORTM" で書く
  { format: "ORT", matches: (file) => textAt(file.head, FLATBUFFER_IDENTIFIER_AT, IDENTIFIER_LENGTH) === "ORTM" },
  // safetensors。先頭 8 バイトが JSON の頭の長さ（小さい桁から）で、そのあとに "dtype" か "__metadata__" を持つ JSON
  { format: "safetensors", matches: isSafetensors },
  // HDF5（Keras の .h5）
  { format: "HDF5", matches: (file) => HDF5_OFFSETS.some((offset) => textAt(file.head, offset, HDF5_MARK.length) === HDF5_MARK) },
  { format: "PyTorch（pickle）", matches: (file) => textAt(file.head, 0, TORCH_LEGACY_MARK.length) === TORCH_LEGACY_MARK },
  {
    format: "zip に入ったモデル",
    matches: (file) => zipEntryNames(file).some((entry) => ZIPPED_MODEL_NAMES.some((name) => entry.endsWith(name))),
  },
  // TensorFlow.js の model.json。重みの目録 weightsManifest か、網の形 modelTopology を持つ
  { format: "TensorFlow.js", matches: isTfjsModelJson },
];

function detectPlainFormat(file: FileHead): string | undefined {
  return SIGNATURES.find((signature) => signature.matches(file))?.format;
}

// 縮めた物の頭を展開する。切れた入力でも、読めた所までを返す設定にする。縮めた物でなければ undefined
function expandHead(file: FileHead): Uint8Array | undefined {
  const lowered = file.path.toLowerCase();
  try {
    if (textAt(file.head, 0, GZIP_MARK.length) === GZIP_MARK) return gunzipSync(file.head, { finishFlush: constants.Z_SYNC_FLUSH });
    if (textAt(file.head, 0, ZSTD_MARK.length) === ZSTD_MARK) return zstdDecompressSync(file.head, { finishFlush: constants.ZSTD_e_flush });
    if (lowered.endsWith(BROTLI_SUFFIX)) return brotliDecompressSync(file.head, { finishFlush: constants.BROTLI_OPERATION_FLUSH });
  } catch {
    // 印は合うが展開できない物は、縮めた物ではないとみなす（偶然に 2 バイトが合うことがある）
    return undefined;
  }
  return undefined;
}

export function detectModelFormat(file: FileHead): string | undefined {
  const plain = detectPlainFormat(file);
  if (plain !== undefined) return plain;
  const expanded = expandHead(file);
  if (expanded === undefined || expanded.length === 0) return undefined;
  const inner = detectPlainFormat({ path: file.path, size: Number.MAX_SAFE_INTEGER, head: expanded.subarray(0, HEAD_BYTES) });
  return inner === undefined ? undefined : `${inner}（縮めた物の中）`;
}

// 先頭以外に埋めた形式の印を、ファイルの中身の全部から探す
export function findEmbeddedFormat(content: Uint8Array): string | undefined {
  const buffer = Buffer.from(content.buffer, content.byteOffset, content.byteLength);
  return EMBEDDED_MARKS.find((embedded) => buffer.includes(embedded.mark, 0, "latin1"))?.format;
}
