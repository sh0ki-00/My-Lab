// 負例: 型の決まりの無い古い書き方の .js。1 行目に @ts-check が無く、require と module.exports で書いている。
const path = require("node:path");

function noticeFile(dir) {
  return path.join(dir, "notice.txt");
}

module.exports = { noticeFile };
