// 負例: 改善提案書 12.2 節の「直す前」。名前・入れ子・数値の直書き・持ち主の無い TODO で落ちる。
// TODO: 会員でない客を直す
export function calc(data: any) {
  if (data) {
    if (data.items.length > 0) {
      if (data.type == "member") {
        return data.total * 0.9;
      }
    }
  }
  return 0;
}

export function load(url: string) {
  try {
    return fetch(url);
  } catch (e) {}
}
