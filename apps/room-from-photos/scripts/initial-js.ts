// 初期表示の JS の塊を、Vite の manifest から辿る。入口の塊と、そこから静かに（import 文で）読む塊だけを数える。
// 後から読む塊（dynamicImports。three.js と Worker）は、最初の描画のあとに読むので数えない（ADR-0002）。
import { isFields } from "../src/shared/narrow.ts";

interface ManifestChunk {
  readonly file: string;
  readonly imports: readonly string[];
}

function readChunk(manifest: Readonly<Record<string, unknown>>, key: string): ManifestChunk {
  const chunk = manifest[key];
  if (!isFields(chunk) || typeof chunk.file !== "string") throw new Error(`入口か塊 ${key} が manifest に無い`);
  const imports = Array.isArray(chunk.imports) ? chunk.imports.filter((item): item is string => typeof item === "string") : [];
  return { file: chunk.file, imports };
}

export function collectInitialFiles(manifest: unknown, entryKey: string): string[] {
  if (!isFields(manifest)) throw new TypeError("manifest は JSON のオブジェクト");
  const visited = new Set<string>();
  const files: string[] = [];
  const pending = [entryKey];
  while (pending.length > 0) {
    const key = pending.shift();
    if (key === undefined || visited.has(key)) continue;
    visited.add(key);
    const chunk = readChunk(manifest, key);
    files.push(chunk.file);
    pending.push(...chunk.imports);
  }
  return files;
}
