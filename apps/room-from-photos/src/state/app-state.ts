// 画面の状態の、ただ 1 つの置き場。次の状態は reduceAppState だけが作り、前の状態は書き換えない（ADR-0002）。
// 画面は購読して読むだけにする。表示の文（結果の文、押した数の文）は状態に入れず、描くときに作る。
import type { SampleResult } from "../core/sample-computation.ts";

export type ComputationState =
  | { readonly kind: "idle" }
  | { readonly kind: "running" }
  | { readonly kind: "done"; readonly result: SampleResult; readonly elapsedMs: number }
  | { readonly kind: "failed" };

export type SceneState = "loading" | "drawn" | "unavailable";

export interface AppState {
  readonly computation: ComputationState;
  readonly pressCount: number;
  readonly scene: SceneState;
}

export type AppEvent =
  | { readonly type: "computation-started" }
  | { readonly type: "computation-finished"; readonly result: SampleResult; readonly elapsedMs: number }
  | { readonly type: "computation-failed" }
  | { readonly type: "pressed" }
  | { readonly type: "scene-drawn" }
  | { readonly type: "scene-unavailable" };

export const initialAppState: AppState = { computation: { kind: "idle" }, pressCount: 0, scene: "loading" };

export function reduceAppState(state: AppState, event: AppEvent): AppState {
  const isRunning = state.computation.kind === "running";
  switch (event.type) {
    case "computation-started":
      return isRunning ? state : { ...state, computation: { kind: "running" } };
    case "computation-finished":
      // 計算していないときに届いた知らせ（古い Worker の返事）は捨てる
      return isRunning ? { ...state, computation: { kind: "done", result: event.result, elapsedMs: event.elapsedMs } } : state;
    case "computation-failed":
      return isRunning ? { ...state, computation: { kind: "failed" } } : state;
    case "pressed":
      return { ...state, pressCount: state.pressCount + 1 };
    case "scene-drawn":
      return { ...state, scene: "drawn" };
    case "scene-unavailable":
      return { ...state, scene: "unavailable" };
    default: {
      const unhandled: never = event;
      return unhandled;
    }
  }
}

export interface Store<State, Event> {
  getState(): State;
  dispatch(event: Event): void;
  subscribe(listener: (state: State) => void): () => void;
}

export function createStore<State, Event>(initial: State, reduce: (state: State, event: Event) => State): Store<State, Event> {
  let current = initial;
  const listeners = new Set<(state: State) => void>();
  return {
    getState: () => current,
    dispatch: (event) => {
      const next = reduce(current, event);
      if (next === current) return;
      current = next;
      for (const listener of listeners) listener(current);
    },
    subscribe: (listener) => {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
  };
}
