// 文言の表（ja.json）の {名前} を、書式化した値で置き換える。文は表の 1 つの鍵から作り、連結しない。

const PLACEHOLDER = /\{(\w+)\}/g;

export function formatMessage(template: string, values: Readonly<Record<string, string>>): string {
  return template.replace(PLACEHOLDER, (whole, name: string) => values[name] ?? whole);
}
