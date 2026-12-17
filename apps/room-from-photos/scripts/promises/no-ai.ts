// 約束「AI なし」の判定（仕様書 9 章）。学習済みのモデルのファイルと、それを動かす部品が 0 個であることを見る。
// 見る物は 5 つ。部品の名前（禁じた一覧）、ファイルの拡張子（縮めた物の外側を外した名前と、zip の中の名前も）、
// 動かす部品が配るファイルの名前、ファイルの先頭の印、配る dist のファイルに埋めた印と動かす部品の文字列。
// 一覧の外の配る部品と、dist に束ねた部品の照合は runtime-packages.ts が受け持つ。
import { findNamedPackages, type LockedPackage } from "./locked-packages.ts";
import { COMPRESSED_SUFFIXES, detectModelFormat, findEmbeddedFormat, zipEntryNames, type FileHead } from "./model-signatures.ts";
import type { PromisePolicy } from "./promise-policy.ts";

export interface NoAiCounts {
  readonly packageFindings: number;
  readonly extensionFindings: number;
  readonly fileNameFindings: number;
  readonly signatureFindings: number;
  readonly embeddedFindings: number;
}

export interface NoAiResult {
  readonly findings: readonly string[];
  readonly counts: NoAiCounts;
}

const DIST_DIR = "dist/";

function baseName(path: string): string {
  return path.slice(path.lastIndexOf("/") + 1).toLowerCase();
}

// weights.gguf.gz を weights.gguf として見る。縮めた外側が 2 重でも外す
export function withoutCompressedSuffix(name: string): string {
  const suffix = COMPRESSED_SUFFIXES.find((candidate) => name.endsWith(candidate));
  return suffix === undefined ? name : withoutCompressedSuffix(name.slice(0, -suffix.length));
}

function extensionFinding(file: FileHead, policy: PromisePolicy): string | undefined {
  const name = withoutCompressedSuffix(baseName(file.path));
  const extension = policy.modelFileExtensions.find((candidate) => name.endsWith(candidate));
  if (extension !== undefined) return `拡張子 ${file.path} は学習済みのモデルの拡張子 ${extension}`;
  const distRule = file.path.startsWith(DIST_DIR) ? policy.distModelFileExtensions.find((rule) => name.endsWith(rule.extension)) : undefined;
  if (distRule !== undefined) return `拡張子 ${file.path} は配る dist で禁じた拡張子 ${distRule.extension}（${distRule.reason}）`;
  const zipped = zipEntryNames(file).find((entry) => policy.modelFileExtensions.some((candidate) => entry.endsWith(candidate)));
  return zipped === undefined ? undefined : `拡張子 ${file.path} の zip の中に、学習済みのモデルの名前 ${zipped} がある`;
}

// 先頭の印で分からなかった dist のファイルだけ、中身の全部から埋めた印と動かす部品の文字列を探す
function embeddedFinding(file: FileHead, policy: PromisePolicy): string | undefined {
  if (file.content === undefined) return undefined;
  const format = findEmbeddedFormat(file.content);
  if (format !== undefined) return `埋めた印 ${file.path} の途中に ${format} の形式がある`;
  const text = Buffer.from(file.content.buffer, file.content.byteOffset, file.content.byteLength).toString("latin1");
  const mark = policy.modelRuntimeMarks.find((rule) => text.includes(rule.mark));
  return mark === undefined ? undefined : `埋めた印 ${file.path} はモデルを動かす部品の文字列 ${mark.mark} を持つ（${mark.reason}）`;
}

export function evaluateNoAi(packages: readonly LockedPackage[], files: readonly FileHead[], policy: PromisePolicy): NoAiResult {
  const packageFindings = findNamedPackages(packages, policy.modelRuntimePackages, "部品");
  const extensionFindings: string[] = [];
  const fileNameFindings: string[] = [];
  const signatureFindings: string[] = [];
  const embeddedFindings: string[] = [];
  for (const file of files) {
    const extension = extensionFinding(file, policy);
    if (extension !== undefined) extensionFindings.push(extension);
    const prefix = policy.modelRuntimeFilePrefixes.find((rule) => baseName(file.path).startsWith(rule.prefix));
    if (prefix !== undefined) {
      fileNameFindings.push(`ファイル名 ${file.path} はモデルを動かす部品のファイル ${prefix.prefix}（${prefix.reason}）`);
    }
    const format = detectModelFormat(file);
    if (format !== undefined) signatureFindings.push(`先頭の印 ${file.path} は ${format} の形式`);
    const embedded = format === undefined ? embeddedFinding(file, policy) : undefined;
    if (embedded !== undefined) embeddedFindings.push(embedded);
  }
  return {
    findings: [...packageFindings, ...extensionFindings, ...fileNameFindings, ...signatureFindings, ...embeddedFindings],
    counts: {
      packageFindings: packageFindings.length,
      extensionFindings: extensionFindings.length,
      fileNameFindings: fileNameFindings.length,
      signatureFindings: signatureFindings.length,
      embeddedFindings: embeddedFindings.length,
    },
  };
}
