// Issue #84 の完了の条件 1 と仕様書 9 章の「AI なし」: 学習済みのモデルのファイルと、それを動かす部品を見つける。
// 違反を入れた偽の package-lock と偽の dist で落ち、本物の今の部品で通ることを確かめる。
import assert from "node:assert/strict";
import { mkdtempSync, mkdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, before, describe, it } from "node:test";
import { brotliCompressSync, gzipSync, zstdCompressSync } from "node:zlib";
import { readFileHeads } from "../../scripts/promises/file-heads.ts";
import { isAtLeast, listLinkedDirs, listLockedPackages, matchesPattern } from "../../scripts/promises/locked-packages.ts";
import { detectModelFormat } from "../../scripts/promises/model-signatures.ts";
import { evaluateNoAi, withoutCompressedSuffix } from "../../scripts/promises/no-ai.ts";
import { bytes, fileHead, POLICY, readAppJson, zipFile } from "./promise-helpers.ts";

const SAFETENSORS_JSON = '{"weight":{"dtype":"F32","shape":[2],"data_offsets":[0,8]}}';
const HDF5_MARK = [0x89, 0x48, 0x44, 0x46, 0x0d, 0x0a, 0x1a, 0x0a];
const PNG_MARK = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a];
const USER_BLOCK_BYTES = 512;
const ZIP_NAME_AT = 30;
const ZIP_NAME_LENGTH_AT = 26;
const GGUF = bytes("GGUF", [3, 0, 0, 0], new Array<number>(64).fill(7));
const PADDING = new Array<number>(4096).fill(0);

function safetensorsHead(): Uint8Array {
  const length = new Uint8Array(8);
  new DataView(length.buffer).setBigUint64(0, BigInt(SAFETENSORS_JSON.length), true);
  return bytes(length, SAFETENSORS_JSON, [0, 0, 0, 0, 0, 0, 0, 0]);
}

// 目次の無い、最初の項目の頭だけの zip
function zipHead(firstEntry: string): Uint8Array {
  const head = new Uint8Array(ZIP_NAME_AT + firstEntry.length);
  head.set(bytes("PK\x03\x04"));
  new DataView(head.buffer).setUint16(ZIP_NAME_LENGTH_AT, firstEntry.length, true);
  head.set(bytes(firstEntry), ZIP_NAME_AT);
  return head;
}

// 拡張子では見分けられない名前（.dat・.png ほか）で置いた、学習済みのモデルの形式の先頭
const DISGUISED_MODELS: readonly { readonly name: string; readonly head: Uint8Array; readonly format: string }[] = [
  { name: "a.dat", head: GGUF, format: "GGUF" },
  { name: "b.dat", head: bytes("tjgg", [1, 0, 0, 0]), format: "GGML" },
  { name: "c.dat", head: bytes([0x1c, 0, 0, 0], "TFL3", [0, 0]), format: "TFLite" },
  { name: "d.dat", head: bytes([0x10, 0, 0, 0], "ORTM", [0, 0]), format: "ORT" },
  { name: "e.dat", head: safetensorsHead(), format: "safetensors" },
  { name: "f.png", head: bytes(HDF5_MARK, [0, 0]), format: "HDF5" },
  { name: "g.dat", head: bytes(new Array<number>(USER_BLOCK_BYTES).fill(0), HDF5_MARK), format: "HDF5" },
  { name: "h.dat", head: bytes([0x80, 0x02, 0x8a, 0x0a, 0x6c, 0xfc, 0x9c, 0x46, 0xf9, 0x20, 0x6a, 0xa8, 0x50, 0x19]), format: "PyTorch（pickle）" },
  { name: "i.zip", head: zipHead("archive/data.pkl"), format: "zip に入ったモデル" },
  { name: "j.zip", head: zipHead("pose_landmarker.tflite"), format: "zip に入ったモデル" },
  { name: "k.zip", head: zipHead("model.onnx"), format: "zip に入ったモデル" },
  { name: "model.json", head: bytes('{"format":"graph-model","modelTopology":{"node":[]},"weightsManifest":[]}'), format: "TensorFlow.js" },
  { name: "model.dat", head: bytes(' \n{"modelTopology":{},"weightsManifest":[]}'), format: "TensorFlow.js" },
  { name: "weights.gguf.gz", head: gzipSync(bytes(GGUF, PADDING)), format: "GGUF（縮めた物の中）" },
  { name: "weights.dat.br", head: brotliCompressSync(bytes(GGUF, PADDING)), format: "GGUF（縮めた物の中）" },
  { name: "weights.dat", head: zstdCompressSync(bytes(safetensorsHead(), PADDING)), format: "safetensors（縮めた物の中）" },
];

// 先頭が似ているが、モデルではないファイル
const LOOKALIKES: readonly { readonly name: string; readonly head: Uint8Array }[] = [
  { name: "empty.dat", head: new Uint8Array(0) },
  { name: "short.dat", head: bytes("GG") },
  { name: "image.png", head: bytes(PNG_MARK) },
  { name: "package.json", head: bytes('{"name":"three","version":"0.187.0","license":"MIT"}') },
  { name: "docs.zip", head: zipHead("readme.txt") },
  { name: "brace.dat", head: bytes([5, 0, 0, 0, 0, 0, 0, 0], '{"a":1}') },
  { name: "text.gz", head: gzipSync(bytes("hello")) },
  { name: "broken.gz", head: bytes([0x1f, 0x8b], "not gzip") },
];

describe("学習済みのモデルを動かす部品（AI なし）", () => {
  it("本物の package-lock.json の部品に、禁じた名前は 0 個", () => {
    const packages = listLockedPackages(readAppJson("package-lock.json"));
    assert.ok(packages.length > 0);
    assert.deepEqual(evaluateNoAi(packages, [], POLICY).findings, []);
  });

  it("偽の package-lock の 4 個（配る物・開発用・別名・入れ子）を落とし、ほかの部品は落とさない", () => {
    const packages = listLockedPackages(readAppJson("tests/fixtures/promises/violating-package-lock.json"));
    const result = evaluateNoAi(packages, [], POLICY);
    assert.equal(result.counts.packageFindings, 4);
    const paths = ["onnxruntime-web", "@tensorflow/tfjs-core", "node_modules/vision", "some-tool/node_modules/brain.js"];
    for (const path of paths) assert.ok(result.findings.some((finding) => finding.includes(path)), path);
    assert.match(result.findings.join("\n"), /node_modules\/vision@1\.4\.0 は禁じた名前 @mediapipe\/\* に当たる/);
  });

  const addedNames = ["tesseract.js", "@ricky0123/vad-web", "ai", "@ai-sdk/openai", "@langchain/openai", "@aws-sdk/client-rekognition", "@aws-sdk/client-bedrock-runtime"];
  for (const name of addedNames) {
    it(`禁じた名前に足した ${name} を落とす`, () => {
      const lock = { packages: { "": {}, [`node_modules/${name}`]: { version: "1.0.0", license: "MIT", dev: true } } };
      assert.equal(evaluateNoAi(listLockedPackages(lock), [], POLICY).counts.packageFindings, 1);
    });
  }

  it("file: で入れた部品（link: true）は、リンクの先の項目の本当の名前で落とし、リンクの先の置き場を返す", () => {
    const lock = {
      packages: {
        "": {},
        "node_modules/helper": { resolved: "vendor/onnxruntime-web", link: true },
        "vendor/onnxruntime-web": { name: "onnxruntime-web", version: "1.31.1", license: "MIT" },
      },
    };
    const [locked] = listLockedPackages(lock);
    assert.deepEqual(locked, { path: "node_modules/helper", names: ["helper", "onnxruntime-web"], version: "1.31.1", license: "MIT", dev: false });
    assert.match(evaluateNoAi(listLockedPackages(lock), [], POLICY).findings.join("\n"), /helper@1\.31\.1 は禁じた名前 onnxruntime\*/);
    assert.deepEqual(listLinkedDirs(lock), ["vendor/onnxruntime-web"]);
  });

});

describe("名前の照合と版の比べ方（AI なし）", () => {
  it("名前の照合は、* で終わる行だけを頭の一致にし、似た名前を落とさない", () => {
    assert.equal(matchesPattern("@tensorflow/*", "@tensorflow/tfjs"), true);
    assert.equal(matchesPattern("@tensorflow/*", "@tensorflowx/tfjs"), false);
    assert.equal(matchesPattern("ml5", "ml5-utils"), false);
    assert.equal(matchesPattern("ai", "aim"), false);
    assert.equal(matchesPattern("onnxruntime*", "onnxruntime-common"), true);
  });

  it("版の比べ方は大・中・小の順で、読めない版は新しい側に倒す", () => {
    assert.equal(isAtLeast("2.0.0", "2.0.0"), true);
    assert.equal(isAtLeast("1.13.3", "2.0.0"), false);
    assert.equal(isAtLeast("10.0.0", "2.0.0"), true);
    assert.equal(isAtLeast("", "2.0.0"), true);
  });
});

describe("学習済みのモデルのファイル（AI なし）", () => {
  for (const model of DISGUISED_MODELS) {
    it(`拡張子に頼らず、先頭の印で ${model.format} を見つける（${model.name}）`, () => {
      assert.equal(detectModelFormat(fileHead(`dist/assets/${model.name}`, model.head)), model.format);
    });
  }

  for (const lookalike of LOOKALIKES) {
    it(`モデルでない ${lookalike.name} は、先頭が似ていても落とさない`, () => {
      assert.equal(detectModelFormat(fileHead(`node_modules/x/${lookalike.name}`, lookalike.head)), undefined);
    });
  }

});

describe("拡張子・ファイル名・zip の目次・埋めた印（AI なし）", () => {
  it("拡張子と、モデルを動かす部品のファイル名でも見つける", () => {
    const files = [fileHead("dist/assets/room.onnx", bytes("x")), fileHead("dist/assets/ort-wasm-simd-threaded-AbC.wasm", bytes("\0asm"))];
    const { counts, findings } = evaluateNoAi([], files, POLICY);
    assert.deepEqual(counts, { packageFindings: 0, extensionFindings: 1, fileNameFindings: 1, signatureFindings: 0, embeddedFindings: 0 });
    assert.match(findings.join("\n"), /ort-wasm-simd-threaded-AbC\.wasm はモデルを動かす部品のファイル ort-wasm/);
  });

  it("縮めた外側（.gz・.br・.zst）を外した名前で拡張子を見る", () => {
    assert.equal(withoutCompressedSuffix("weights.gguf.gz"), "weights.gguf");
    assert.equal(withoutCompressedSuffix("model.onnx.br.zst"), "model.onnx");
    const names = ["a.gguf.gz", "b.onnx.br", "c.safetensors.zst", "eng.traineddata", "m.onnx_data", "w.npz", "w.pkl", "w.joblib", "w.msgpack"];
    const { counts } = evaluateNoAi([], names.map((name) => fileHead(`node_modules/x/${name}`, bytes("x"))), POLICY);
    assert.equal(counts.extensionFindings, names.length);
  });

  it("名前の広い拡張子（.bin・.params）は、配る dist の中だけで落とす", () => {
    const files = ["dist/assets/group1-shard1of1.bin", "dist/assets/w.params", "node_modules/x/data.bin", "node_modules/x/w.params"];
    const { findings } = evaluateNoAi([], files.map((path) => fileHead(path, bytes("x"))), POLICY);
    assert.deepEqual(findings.map((finding) => finding.split(" ")[1]), ["dist/assets/group1-shard1of1.bin", "dist/assets/w.params"]);
  });

  it("zip の目次を読めたときは、2 つ目より後の項目の名前でも見つける", () => {
    const zip = zipFile([{ name: "README.txt", data: bytes("hello") }, { name: "model.onnx", data: bytes("x") }]);
    const file = { ...fileHead("dist/bundle.zip", zip), zipNames: ["README.txt", "model.onnx"] };
    assert.equal(detectModelFormat(file), "zip に入ったモデル");
    assert.match(evaluateNoAi([], [file], POLICY).findings.join("\n"), /bundle\.zip の zip の中に、学習済みのモデルの名前 model\.onnx がある/);
  });

  it("配る dist のファイルの途中に埋めた形式の印と、動かす部品の文字列を見つける", () => {
    const polyglot = bytes(PNG_MARK, new Array<number>(100).fill(0), GGUF);
    const renamedWasm = bytes("\0asm\x01\0\0\0", "...onnxruntime::InferenceSession...");
    const files = [fileHead("dist/image.png", polyglot.subarray(0, 8), polyglot), fileHead("dist/x.wasm", renamedWasm, renamedWasm)];
    const { counts, findings } = evaluateNoAi([], files, POLICY);
    assert.equal(counts.embeddedFindings, 2);
    assert.match(findings.join("\n"), /埋めた印 dist\/image\.png の途中に GGUF の形式がある/);
    assert.match(findings.join("\n"), /埋めた印 dist\/x\.wasm はモデルを動かす部品の文字列 onnxruntime を持つ/);
  });
});

describe("偽の dist を置き場から読んで調べる（AI なし）", () => {
  let appDir = "";

  before(() => {
    appDir = mkdtempSync(join(tmpdir(), "promise-no-ai-"));
    mkdirSync(join(appDir, "dist", "assets"), { recursive: true });
    mkdirSync(join(appDir, "vendor", "linked"), { recursive: true });
    writeFileSync(join(appDir, "dist", "index.html"), "<!doctype html>");
    for (const model of DISGUISED_MODELS) writeFileSync(join(appDir, "dist", "assets", model.name), model.head);
    writeFileSync(join(appDir, "dist", "assets", "bundle.zip"), zipFile([{ name: "README.txt", data: bytes("hi") }, { name: "model.onnx", data: bytes("x") }]));
    writeFileSync(join(appDir, "dist", "assets", "image.png"), bytes(PNG_MARK, new Array<number>(5000).fill(0), GGUF));
    writeFileSync(join(appDir, "vendor", "linked", "renamed.dat"), GGUF);
  });

  after(() => {
    rmSync(appDir, { recursive: true, force: true });
  });

  it("偽の dist のモデルを全部見つけ、index.html は落とさない", () => {
    const files = readFileHeads(appDir, ["dist", "node_modules"], ["dist"]);
    assert.equal(files.length, DISGUISED_MODELS.length + 3);
    const { counts } = evaluateNoAi([], files, POLICY);
    assert.equal(counts.signatureFindings, DISGUISED_MODELS.length + 1);
    assert.equal(counts.embeddedFindings, 1);
  });

  it("zip のファイルは目次の全部の名前を読む", () => {
    const zip = readFileHeads(appDir, ["dist"]).find((file) => file.path.endsWith("bundle.zip"));
    assert.deepEqual(zip?.zipNames, ["README.txt", "model.onnx"]);
  });

  it("リンクの先の置き場も、渡せば読む", () => {
    const files = readFileHeads(appDir, ["vendor/linked"]);
    assert.deepEqual(files.map((file) => detectModelFormat(file)), ["GGUF"]);
  });
});
