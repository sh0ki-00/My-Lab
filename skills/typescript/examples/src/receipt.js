// @ts-check
// レシートの行を文字にする。型の無い .js でも、1 行目の @ts-check と JSDoc の型で、tsc に型を確かめさせる。

/**
 * レシートの 1 行。
 * @typedef {object} ReceiptLine
 * @property {string} label 品名か「合計」などの見出し
 * @property {number} amountYen 金額（円）
 */

/**
 * 金額を「270 円」の形にする。1 円未満は切り捨てる。
 * @param {number} amountYen
 * @returns {string}
 */
export function formatYen(amountYen) {
  return `${String(Math.floor(amountYen))} 円`;
}

/**
 * レシートの行を「見出し: 金額」の文字の並びにする。
 * @param {ReadonlyArray<ReceiptLine>} lines
 * @returns {ReadonlyArray<string>}
 */
export function receiptText(lines) {
  return lines.map((line) => `${line.label}: ${formatYen(line.amountYen)}`);
}
