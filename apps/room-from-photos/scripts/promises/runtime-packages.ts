// 配る部品を、許した一覧（parts-policy.json の runtimePackages）と照らす。禁じた名前の一覧に無い AI や有料の部品も、ここで落ちる。
// 見る物は 2 つ。lock の配る部品（dev でない項目）と、vite build が dist に束ねた部品（bundled-packages.ts の記録）。
// 後者が要るのは、開発用の部品でも import すれば vite が dist に束ねるからである。
import type { PartsPolicy } from "../parts-policy.ts";
import type { BundledModules } from "./bundled-packages.ts";
import type { LockedPackage } from "./locked-packages.ts";

export interface RuntimeListResult {
  readonly findings: readonly string[];
  readonly lockFindings: number;
  readonly bundledFindings: number;
}

export function evaluateRuntimeList(packages: readonly LockedPackage[], bundled: BundledModules, policy: PartsPolicy): RuntimeListResult {
  const allowed = new Set(policy.runtimePackages);
  const listed = policy.runtimePackages.join("、");
  const lockFindings = packages
    .filter((locked) => !locked.dev && !locked.names.some((name) => allowed.has(name)))
    .map((locked) => `配る部品 ${locked.path}@${locked.version} は許した一覧（${listed}）に無い`);
  const bundledFindings = [
    ...bundled.packages
      .filter((name) => !allowed.has(name))
      .map((name) => `dist に束ねた部品 ${name} は許した一覧（${listed}）に無い。開発用の部品でも、import すると dist に入る`),
    ...bundled.outsideFiles.map((path) => `dist に束ねたファイル ${path} は、src と node_modules の外にある（file: で入れた部品ほか）`),
  ];
  return {
    findings: [...lockFindings, ...bundledFindings],
    lockFindings: lockFindings.length,
    bundledFindings: bundledFindings.length,
  };
}
