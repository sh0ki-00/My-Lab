// 宛先の一覧（destinations.json）を読む、ただ 1 つの入口。vite.config.ts と画面の試験が、ここから読む。
import { readFileSync } from "node:fs";
import { parseDestinations, type Destination } from "../src/security/csp.ts";

const DESTINATIONS_FILE = new URL("./destinations.json", import.meta.url);

export function loadDestinations(): readonly Destination[] {
  const parsed: unknown = JSON.parse(readFileSync(DESTINATIONS_FILE, "utf8"));
  return parseDestinations(parsed);
}
