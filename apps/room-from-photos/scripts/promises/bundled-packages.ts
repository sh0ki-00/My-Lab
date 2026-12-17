// vite build が dist に束ねた部品を記録する plugin と、その記録の読み方。約束の検査（runtime-packages.ts）が、記録を許した一覧と照らす。
// 記録の置き場は dist/.vite/bundled-packages.json（manifest と同じ .vite の下）。Worker の塊も同じ記録に入れる。
import { isAbsolute, relative } from "node:path";
import type { Plugin } from "vite";
import { isFields } from "../../src/shared/narrow.ts";

export const BUNDLED_RECORD_FILE = ".vite/bundled-packages.json";

export interface BundledModules {
  // node_modules の下から束ねた部品の名前
  readonly packages: readonly string[];
  // src と node_modules の外から束ねたファイル（アプリの置き場からの道）。file: で入れた部品は、リンクの先の道でここに出る
  readonly outsideFiles: readonly string[];
}

const PACKAGE_DIR = "/node_modules/";
const VIRTUAL_PREFIX = "\0";
const OWN_DIRS = ["src/"];
const OWN_FILES = ["index.html"];
const JSON_INDENT = 2;

// 道から部品の名前を取る。入れ子の node_modules は、いちばん奥の部品の名前にする
export function packageNameOf(moduleId: string): string | undefined {
  const path = moduleId.replaceAll("\\", "/");
  const at = path.lastIndexOf(PACKAGE_DIR);
  if (at < 0) return undefined;
  const [first = "", second = ""] = path.slice(at + PACKAGE_DIR.length).split("/");
  return first.startsWith("@") ? `${first}/${second}` : first;
}

export function classifyModules(moduleIds: Iterable<string>, appDir: string): BundledModules {
  const packages = new Set<string>();
  const outsideFiles = new Set<string>();
  for (const rawId of moduleIds) {
    const moduleId = rawId.split("?")[0] ?? "";
    // vite が作る仮の部品（\0vite/preload-helper ほか）は、ファイルではない
    if (moduleId.startsWith(VIRTUAL_PREFIX) || !isAbsolute(moduleId)) continue;
    const name = packageNameOf(moduleId);
    if (name !== undefined) {
      packages.add(name);
      continue;
    }
    const path = relative(appDir, moduleId).replaceAll("\\", "/");
    if (!OWN_DIRS.some((dir) => path.startsWith(dir)) && !OWN_FILES.includes(path)) outsideFiles.add(path);
  }
  return { packages: [...packages].sort(), outsideFiles: [...outsideFiles].sort() };
}

export function parseBundledModules(value: unknown): BundledModules {
  const isList = (list: unknown): list is string[] => Array.isArray(list) && list.every((item) => typeof item === "string");
  if (!isFields(value) || !isList(value.packages) || !isList(value.outsideFiles)) {
    throw new TypeError("束ねた部品の記録は packages と outsideFiles の 2 つの文字列の配列で書く");
  }
  return { packages: value.packages, outsideFiles: value.outsideFiles };
}

// 主の build と Worker の build に 1 つずつ入れる plugin。Worker の塊は主の塊より先に作られるので、主の generateBundle で全部を書く
export function bundledPackagesPlugins(appDir: string): { readonly main: Plugin; readonly worker: () => Plugin } {
  const moduleIds = new Set<string>();
  const collect = (bundle: Readonly<Record<string, { readonly type: string; readonly moduleIds?: readonly string[] }>>): void => {
    for (const output of Object.values(bundle)) for (const id of output.moduleIds ?? []) moduleIds.add(id);
  };
  return {
    main: {
      name: "room-bundled-packages",
      apply: "build",
      generateBundle(_options, bundle) {
        collect(bundle);
        const source = JSON.stringify(classifyModules(moduleIds, appDir), null, JSON_INDENT);
        this.emitFile({ type: "asset", fileName: BUNDLED_RECORD_FILE, source });
      },
    },
    worker: () => ({
      name: "room-bundled-packages-worker",
      generateBundle(_options, bundle) {
        collect(bundle);
      },
    }),
  };
}
