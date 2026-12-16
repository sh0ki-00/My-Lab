// 空の画面。要素は最初に 1 回だけ作り、render が状態から文と押せるかどうかを直す。
// 文は全部 textContent で入れ、HTML として解釈させない。文言は ja.json の表から取る。
import { formatMessage } from "../i18n/format.ts";
import type messages from "../i18n/ja.json";
import type { AppState, ComputationState } from "../state/app-state.ts";

export type Messages = typeof messages;

export interface AppActions {
  readonly onStart: () => void;
  readonly onPress: () => void;
}

export interface AppView {
  readonly sceneCanvas: HTMLCanvasElement;
  readonly render: (state: AppState) => void;
}

const MS_PER_SECOND = 1000;
const LOCALE = "ja-JP";
const ESTIMATE_FRACTION_DIGITS = 4;
const SECONDS_FRACTION_DIGITS = 1;
const seedFormat = new Intl.NumberFormat(LOCALE, { useGrouping: false });
const countFormat = new Intl.NumberFormat(LOCALE);
const estimateFormat = new Intl.NumberFormat(LOCALE, {
  minimumFractionDigits: ESTIMATE_FRACTION_DIGITS,
  maximumFractionDigits: ESTIMATE_FRACTION_DIGITS,
});
const secondsFormat = new Intl.NumberFormat(LOCALE, {
  minimumFractionDigits: SECONDS_FRACTION_DIGITS,
  maximumFractionDigits: SECONDS_FRACTION_DIGITS,
});

function createElement<Tag extends keyof HTMLElementTagNameMap>(tag: Tag, text = ""): HTMLElementTagNameMap[Tag] {
  const element = document.createElement(tag);
  element.textContent = text;
  return element;
}

function statusText(computation: ComputationState, text: Messages): string {
  switch (computation.kind) {
    case "idle":
      return text.statusIdle;
    case "running":
      return text.statusRunning;
    case "done":
      return formatMessage(text.statusDone, {
        estimate: estimateFormat.format(computation.result.estimate),
        seed: seedFormat.format(computation.result.seed),
        sampleCount: countFormat.format(computation.result.sampleCount),
        seconds: secondsFormat.format(computation.elapsedMs / MS_PER_SECOND),
      });
    case "failed":
      return text.statusFailed;
    default: {
      const unhandled: never = computation;
      return unhandled;
    }
  }
}

export function createAppView(root: HTMLElement, text: Messages, actions: AppActions): AppView {
  document.title = text.title;
  const main = createElement("main");
  const heading = createElement("h1", text.title);
  const emptyRoom = createElement("p", text.emptyRoom);

  const sceneCanvas = createElement("canvas");
  sceneCanvas.setAttribute("role", "img");
  sceneCanvas.setAttribute("aria-label", text.sceneLabel);
  const sceneNotice = createElement("p", text.sceneUnavailable);

  const sample = createElement("section");
  const sampleHeading = createElement("h2", text.sampleHeading);
  sampleHeading.id = "sample-heading";
  sample.setAttribute("aria-labelledby", sampleHeading.id);
  const sampleLead = createElement("p", text.sampleLead);
  const startButton = createElement("button", text.startButton);
  startButton.type = "button";
  startButton.addEventListener("click", actions.onStart);
  const status = createElement("p");
  status.setAttribute("role", "status");
  const pressButton = createElement("button", text.pressButton);
  pressButton.type = "button";
  pressButton.addEventListener("click", actions.onPress);
  const pressCount = createElement("p");

  sample.append(sampleHeading, sampleLead, startButton, status, pressButton, pressCount);
  main.append(heading, emptyRoom, sceneCanvas, sceneNotice, sample);
  root.replaceChildren(main);

  const render = (state: AppState): void => {
    sceneCanvas.dataset.scene = state.scene;
    sceneNotice.hidden = state.scene !== "unavailable";
    startButton.disabled = state.computation.kind === "running";
    status.textContent = statusText(state.computation, text);
    pressCount.textContent = formatMessage(text.pressCount, { count: countFormat.format(state.pressCount) });
  };
  return { sceneCanvas, render };
}
