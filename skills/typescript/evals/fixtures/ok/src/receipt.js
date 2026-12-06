// @ts-check
// 誤って落ちない例: コメントと文字列と名前の中の require と module.exports では落ちない。
// require("node:fs") と module.exports は書かない
export const note = "require('node:fs') と module.exports = {}";
export const requireLevel = "strict";

/**
 * 読み込みの役を持つ物から、カートを読む。
 * @param {{ require: (name: string) => unknown }} loader
 * @returns {unknown}
 */
export function viaLoader(loader) {
  return loader.require("cart");
}
