// 約束の検査（仕様書 9 章の「AI なし」「送らない」「費用」）が読む決まり。置き場は config/parts-policy.json の 1 か所で、
// check:parts と同じファイルを読む。禁じる名前の一覧には、1 行ずつ根拠（reason）を付けて書く。
import { isFields, type Fields } from "../../src/shared/narrow.ts";
import { parsePartsPolicy, type PartsPolicy } from "../parts-policy.ts";

export interface NameRule {
  readonly pattern: string;
  readonly reason: string;
  // この版から先だけを禁じる（例: mapbox-gl は 2.0.0 から有料の利用規約）
  readonly fromVersion?: string;
}

export interface PrefixRule {
  readonly prefix: string;
  readonly reason: string;
}

export interface MarkRule {
  readonly mark: string;
  readonly reason: string;
}

export interface ExtensionRule {
  readonly extension: string;
  readonly reason: string;
}

export interface PromisePolicy extends PartsPolicy {
  readonly modelRuntimePackages: readonly NameRule[];
  readonly modelRuntimeFilePrefixes: readonly PrefixRule[];
  // 名前の広い拡張子（.bin ほか）。node_modules では誤って当たるので、配る dist の中だけで見る
  readonly distModelFileExtensions: readonly ExtensionRule[];
  // モデルを動かす部品の本体（wasm ほか）が持つ文字列。dist の全部のファイルの中身から探す
  readonly modelRuntimeMarks: readonly MarkRule[];
  readonly deniedLicenseMarks: readonly MarkRule[];
  readonly paidServicePackages: readonly NameRule[];
}

function readRules(fields: Fields, key: string): readonly Fields[] {
  const list = fields[key];
  if (!Array.isArray(list) || !list.every(isFields)) {
    throw new TypeError(`部品の決まりの ${key} はオブジェクトの配列で書く`);
  }
  return list;
}

function readText(rule: Fields, key: string, listName: string): string {
  const value = rule[key];
  if (typeof value !== "string" || value.trim() === "") {
    throw new TypeError(`部品の決まりの ${listName} の各行に、空でない ${key} を書く`);
  }
  return value;
}

function readMarkRules(fields: Fields, key: string): readonly MarkRule[] {
  return readRules(fields, key).map((rule) => ({ mark: readText(rule, "mark", key), reason: readText(rule, "reason", key) }));
}

function readNameRules(fields: Fields, key: string): readonly NameRule[] {
  return readRules(fields, key).map((rule) => {
    const pattern = readText(rule, "pattern", key);
    const reason = readText(rule, "reason", key);
    return rule.fromVersion === undefined ? { pattern, reason } : { pattern, reason, fromVersion: readText(rule, "fromVersion", key) };
  });
}

export function parsePromisePolicy(value: unknown): PromisePolicy {
  if (!isFields(value)) throw new TypeError("部品の決まりは JSON のオブジェクトで書く");
  return {
    ...parsePartsPolicy(value),
    modelRuntimePackages: readNameRules(value, "modelRuntimePackages"),
    modelRuntimeFilePrefixes: readRules(value, "modelRuntimeFilePrefixes").map((rule) => ({
      prefix: readText(rule, "prefix", "modelRuntimeFilePrefixes"),
      reason: readText(rule, "reason", "modelRuntimeFilePrefixes"),
    })),
    distModelFileExtensions: readRules(value, "distModelFileExtensions").map((rule) => ({
      extension: readText(rule, "extension", "distModelFileExtensions"),
      reason: readText(rule, "reason", "distModelFileExtensions"),
    })),
    modelRuntimeMarks: readMarkRules(value, "modelRuntimeMarks"),
    deniedLicenseMarks: readMarkRules(value, "deniedLicenseMarks"),
    paidServicePackages: readNameRules(value, "paidServicePackages"),
  };
}
