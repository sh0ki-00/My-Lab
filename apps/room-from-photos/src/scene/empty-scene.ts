// 空の部屋の立体を、three.js の WebGL2 で 1 回だけ描く。仕様書 10.5 節の「言語と土台」。
// three.js は最初の描画の後に別の塊として読み、初期表示の JS に入れない（ADR-0002）。
// 動き続ける描画（requestAnimationFrame）はまだ無い。家具を置く機能の Issue で、止める手段と一緒に足す。
import type { SceneState } from "../state/app-state.ts";

export async function drawEmptyScene(canvas: HTMLCanvasElement): Promise<SceneState> {
  const three = await import("three");
  const context = canvas.getContext("webgl2");
  if (context === null) return "unavailable";
  const renderer = new three.WebGLRenderer({ canvas, context, alpha: true });
  renderer.render(new three.Scene(), new three.PerspectiveCamera());
  return "drawn";
}
