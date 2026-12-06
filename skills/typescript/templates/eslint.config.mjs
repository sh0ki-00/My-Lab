// @ts-check
// eslint の設定の雛形。型の情報を使う厳しい設定 strictTypeChecked を入れる（決まり 14）。
// 型の情報は projectService が tsconfig.json から読む。src の外（この設定ファイルなど）は見ない。
import js from "@eslint/js";
import { defineConfig } from "eslint/config";
import tseslint from "typescript-eslint";

export default defineConfig({
  files: ["src/**/*.{js,mjs,cjs,jsx,ts,mts,cts,tsx}"],
  extends: [js.configs.recommended, tseslint.configs.strictTypeChecked, tseslint.configs.stylisticTypeChecked],
  languageOptions: {
    parserOptions: {
      projectService: true,
    },
  },
});
