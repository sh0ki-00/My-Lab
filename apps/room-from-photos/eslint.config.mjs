// @ts-check
// ESLint の設定。型の情報を使う厳しい設定 strictTypeChecked を入れる（skills/typescript の決まり 14）。
// tsconfig が 4 つあるので、projectService ではなく project に並べ、ファイルごとに含む tsconfig で型を読む。
import js from "@eslint/js";
import { defineConfig } from "eslint/config";
import tseslint from "typescript-eslint";

export default defineConfig(
  { ignores: ["dist/**", "node_modules/**", "test-results/**", "playwright-report/**", "eslint.config.mjs"] },
  {
    files: ["**/*.ts"],
    extends: [js.configs.recommended, tseslint.configs.strictTypeChecked, tseslint.configs.stylisticTypeChecked],
    languageOptions: {
      parserOptions: {
        project: ["./tsconfig.json", "./tsconfig.worker.json", "./tsconfig.node.json"],
        tsconfigRootDir: import.meta.dirname,
      },
    },
  },
  {
    // node:test の describe と it は Promise を返すが、試験の道具が待つので、await しなくてよい（typescript-eslint の案内の形）
    files: ["tests/unit/**/*.ts"],
    rules: {
      "@typescript-eslint/no-floating-promises": [
        "error",
        { allowForKnownSafeCalls: [{ from: "package", name: ["describe", "it"], package: "node:test" }] },
      ],
    },
  },
);
