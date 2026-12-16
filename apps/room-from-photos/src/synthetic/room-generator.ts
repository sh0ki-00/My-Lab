// 一覧の 1 行と種から、作り物の部屋の正解（寸法・開口部・カメラ・間取り図・写る点）を作る（Issue #58）。
// 値は種から引き、内訳の条件（写る辺の本数、奥の壁の角が写るか）を投影で確かめ、外れたら引き直す。
// 引き直しも同じ乱数の続きから引くので、同じ種なら何度作っても同じ部屋になる。
import {
  backWallCorners,
  cameraIntrinsics,
  isProjectedInFrame,
  listBackCornersInFrame,
  listVisibleSideEdges,
  openingEdgePoints,
  projectPoint,
} from "./camera-view.ts";
import { createSeededDraws, type SeededDraws } from "./seeded-draws.ts";
import type {
  CameraTruth,
  CatalogEntry,
  FloorPlan,
  ImagePoint,
  Opening,
  PlanErrorCm,
  RoomShape,
  RoomTruth,
  SideWall,
  Vec3,
} from "./room-types.ts";

// 引き直しの上限。超えたら、一覧の条件がこの寸法の幅では作れないということなので止める
const MAX_ATTEMPTS = 20_000;
const CM_PER_M = 100;

// 部屋とカメラの値の幅（m と度）。6 帖から 8 帖ほどの部屋を、立った目の高さから撮る形にした
const ROOM_WIDTH_RANGE_M = [2.4, 3.6] as const;
const SQUARE_ROOM_WIDTH_RANGE_M = [3.0, 3.8] as const;
const SQUARE_DEPTH_RATIO_RANGE = [0.96, 1.04] as const;
const ROOM_HEIGHT_RANGE_M = [2.3, 2.6] as const;
const NEAR_DISTANCE_RANGE_M = [2.4, 3.3] as const;
const FAR_DISTANCE_M = 4.5;
const OTHER_DISTANCE_RANGE_M = [2.4, 4.0] as const;
const SPACE_BEHIND_CAMERA_RANGE_M = [0.4, 1.4] as const;
const MIN_SPACE_BEHIND_CAMERA_M = 0.4;
const CAMERA_HEIGHT_RANGE_M = [1.15, 1.5] as const;
const MIN_CAMERA_TO_WALL_M = 0.7;
const FRONTAL_MAX_DEG = 2;
const OBLIQUE_YAW_RANGE_DEG = [5, 15] as const;
const TILT_DEG = 5;

// 開口部の値の幅（m）
const WINDOW_WIDTHS_M = [0.8, 1.6] as const;
const WINDOW_SILL_RANGE_M = [0.8, 1.0] as const;
const WINDOW_HEAD_RANGE_M = [1.9, 2.1] as const;
const WINDOW_START_RANGE_M = [0.2, 1.2] as const;
const TWO_EDGE_WINDOW_START_RANGE_M = [0.2, 0.8] as const;
const MIN_OPENING_TO_CORNER_M = 0.2;
const DOOR_WIDTH_M = 0.8;
const DOOR_HEIGHT_M = 2.0;
const DOOR_GAP_TO_FRONT_RANGE_M = [0.1, 0.5] as const;
// 斜めの写真でも、奥の壁の角の 4 つのうち 2 つは写す（奥の壁が写らない写真は、部屋の写真として扱わない）
const MIN_OBLIQUE_BACK_CORNERS = 2;
const ALL_BACK_CORNERS = 4;
const EDGES_PER_OPENING = 2;
const HALF = 0.5;

interface Scene {
  readonly room: RoomShape;
  readonly camera: CameraTruth;
}

const drawRange = (draws: SeededDraws, [min, max]: readonly [number, number]): number => draws.uniform(min, max);

const otherSide = (wall: SideWall): SideWall => (wall === "left" ? "right" : "left");

function drawDistanceToBackWall(entry: CatalogEntry, draws: SeededDraws): number {
  switch (entry.category) {
    case "frontal-two-edges":
      return entry.backWallDistance === "far" ? FAR_DISTANCE_M : drawRange(draws, NEAR_DISTANCE_RANGE_M);
    case "cropped-one-side":
      return drawRange(draws, NEAR_DISTANCE_RANGE_M);
    case "oblique":
    case "frontal-few-edges":
    case "near-square":
      return drawRange(draws, OTHER_DISTANCE_RANGE_M);
    default: {
      const unreachable: never = entry;
      throw new Error(`知らない内訳 ${JSON.stringify(unreachable)}`);
    }
  }
}

function drawYawPitchDeg(entry: CatalogEntry, draws: SeededDraws): { readonly yawDeg: number; readonly pitchDeg: number } {
  const frontal = (): number => draws.uniform(-FRONTAL_MAX_DEG, FRONTAL_MAX_DEG);
  if (entry.category !== "oblique") return { yawDeg: frontal(), pitchDeg: frontal() };
  const yawDeg = draws.sign() * drawRange(draws, OBLIQUE_YAW_RANGE_DEG);
  if (entry.tilt === "down-5") return { yawDeg, pitchDeg: -TILT_DEG };
  if (entry.tilt === "up-5") return { yawDeg, pitchDeg: TILT_DEG };
  return { yawDeg, pitchDeg: frontal() };
}

// 窓は 1 つ。辺が 0 本の部屋だけは奥の壁に置き、ほかは横の壁に置く。ドアは窓の反対の横の壁の、手前の端に置く
function drawOpenings(
  entry: CatalogEntry,
  draws: SeededDraws,
  room: { readonly widthM: number; readonly depthM: number; readonly distanceM: number },
): { readonly openings: readonly Opening[]; readonly windowWall: SideWall | "back" } {
  const isBackWindow = entry.category === "frontal-few-edges" && entry.visibleEdgeCount === 0;
  const sideWall = draws.pick<SideWall>(["left", "right"]);
  const widthM = entry.category === "frontal-two-edges" ? entry.edgeSpacingM : draws.pick(WINDOW_WIDTHS_M);
  const sillM = drawRange(draws, WINDOW_SILL_RANGE_M);
  const headM = drawRange(draws, WINDOW_HEAD_RANGE_M);
  let startM: number;
  if (isBackWindow) startM = draws.uniform(MIN_OPENING_TO_CORNER_M, room.widthM - widthM - MIN_OPENING_TO_CORNER_M);
  else if (entry.category === "frontal-two-edges") startM = drawRange(draws, TWO_EDGE_WINDOW_START_RANGE_M);
  else if (entry.category === "frontal-few-edges") startM = draws.uniform(MIN_OPENING_TO_CORNER_M, room.distanceM);
  else startM = drawRange(draws, WINDOW_START_RANGE_M);
  const windowWall = isBackWindow ? "back" : sideWall;
  const doorEndM = room.depthM - drawRange(draws, DOOR_GAP_TO_FRONT_RANGE_M);
  const window: Opening = { kind: "window", wall: windowWall, startM, endM: startM + widthM, sillM, headM };
  const door: Opening = {
    kind: "door",
    wall: otherSide(sideWall),
    startM: doorEndM - DOOR_WIDTH_M,
    endM: doorEndM,
    sillM: 0,
    headM: DOOR_HEIGHT_M,
  };
  return { openings: [window, door], windowWall };
}

function drawScene(entry: CatalogEntry, draws: SeededDraws): Scene {
  const isSquare = entry.category === "near-square";
  const widthM = drawRange(draws, isSquare ? SQUARE_ROOM_WIDTH_RANGE_M : ROOM_WIDTH_RANGE_M);
  const heightM = drawRange(draws, ROOM_HEIGHT_RANGE_M);
  const plannedDistanceM = drawDistanceToBackWall(entry, draws);
  const depthM = isSquare
    ? widthM * drawRange(draws, SQUARE_DEPTH_RATIO_RANGE)
    : plannedDistanceM + drawRange(draws, SPACE_BEHIND_CAMERA_RANGE_M);
  // 正方形に近い部屋は、奥行きが先に決まるので、距離を奥行きの内側で引き直す
  const distanceM = isSquare ? draws.uniform(NEAR_DISTANCE_RANGE_M[0], depthM - MIN_SPACE_BEHIND_CAMERA_M) : plannedDistanceM;
  const { openings, windowWall } = drawOpenings(entry, draws, { widthM, depthM, distanceM });
  const toWindowWallM = draws.uniform(MIN_CAMERA_TO_WALL_M, widthM * HALF);
  let cameraX: number;
  if (windowWall === "back") cameraX = draws.uniform(MIN_CAMERA_TO_WALL_M, widthM - MIN_CAMERA_TO_WALL_M);
  else cameraX = windowWall === "left" ? toWindowWallM : widthM - toWindowWallM;
  const cameraY = drawRange(draws, CAMERA_HEIGHT_RANGE_M);
  const { yawDeg, pitchDeg } = drawYawPitchDeg(entry, draws);
  const crop = entry.category === "cropped-one-side" ? { side: entry.cropSide, fraction: entry.cropFraction } : null;
  const camera: CameraTruth = {
    position: { x: cameraX, y: cameraY, z: -distanceM },
    distanceToBackWallM: distanceM,
    yawDeg,
    pitchDeg,
    lensMm: entry.lensMm,
    ...cameraIntrinsics(entry.lensMm, crop),
    crop,
  };
  return { room: { widthM, depthM, heightM, openings }, camera };
}

function areOpeningsInsideWalls(room: RoomShape): boolean {
  return room.openings.every((opening) => {
    const wallLengthM = opening.wall === "left" || opening.wall === "right" ? room.depthM : room.widthM;
    return opening.startM >= MIN_OPENING_TO_CORNER_M && opening.endM <= wallLengthM - MIN_OPENING_TO_CORNER_M;
  });
}

// 内訳の条件を、投影して確かめる
function meetsCategory(entry: CatalogEntry, scene: Scene): boolean {
  if (!areOpeningsInsideWalls(scene.room)) return false;
  const cornersInFrame = listBackCornersInFrame(scene).length;
  const visibleEdges = listVisibleSideEdges(scene);
  switch (entry.category) {
    case "oblique":
      return cornersInFrame >= MIN_OBLIQUE_BACK_CORNERS;
    case "frontal-two-edges":
    case "cropped-one-side":
      return cornersInFrame === ALL_BACK_CORNERS && visibleEdges.filter((edge) => edge.opening.kind === "window").length === EDGES_PER_OPENING;
    case "frontal-few-edges":
      return cornersInFrame === ALL_BACK_CORNERS && visibleEdges.length === entry.visibleEdgeCount;
    case "near-square":
      return cornersInFrame === ALL_BACK_CORNERS;
    default: {
      const unreachable: never = entry;
      throw new Error(`知らない内訳 ${JSON.stringify(unreachable)}`);
    }
  }
}

// 間取り図は、正解の長さのそれぞれに、誤差の大きさを標準偏差にした正規分布の値を足す（模擬計算と同じ置き方）
export function drawFloorPlan(room: RoomShape, planErrorCm: PlanErrorCm, draws: SeededDraws): FloorPlan {
  const sigmaM = planErrorCm / CM_PER_M;
  const withError = (lengthM: number): number => lengthM + sigmaM * draws.gauss();
  return {
    planErrorCm,
    widthM: withError(room.widthM),
    depthM: withError(room.depthM),
    openings: room.openings.map((opening) => ({
      kind: opening.kind,
      wall: opening.wall,
      startM: withError(opening.startM),
      endM: withError(opening.endM),
    })),
  };
}

const BACK_CORNER_LABELS = ["back-floor-left", "back-floor-right", "back-ceiling-left", "back-ceiling-right"] as const;

// 写真の上の正解の点。奥の壁の角 4 つと、開口部の縦の辺の下端と上端
export function listImagePoints(room: RoomShape, camera: CameraTruth): ImagePoint[] {
  const toImagePoint = (label: string, world: Vec3): ImagePoint => {
    const projected = projectPoint(camera, world);
    return { label, world, xPx: projected.xPx, yPx: projected.yPx, isInFrame: isProjectedInFrame(camera, projected) };
  };
  const corners = backWallCorners(room).map((corner, index) => toImagePoint(BACK_CORNER_LABELS[index] ?? `back-${String(index)}`, corner));
  const edges = room.openings.flatMap((opening, index) =>
    (["start", "end"] as const).flatMap((end) => {
      const [sill, head] = openingEdgePoints(room, opening, end);
      const prefix = `opening-${String(index)}-${end}`;
      return [toImagePoint(`${prefix}-sill`, sill), toImagePoint(`${prefix}-head`, head)];
    }),
  );
  return [...corners, ...edges];
}

export function buildRoomTruth(entry: CatalogEntry): RoomTruth {
  const draws = createSeededDraws(entry.seed);
  for (let attempt = 0; attempt < MAX_ATTEMPTS; attempt += 1) {
    const scene = drawScene(entry, draws);
    if (!meetsCategory(entry, scene)) continue;
    return {
      id: entry.id,
      seed: entry.seed,
      category: entry.category,
      room: scene.room,
      camera: scene.camera,
      floorPlan: drawFloorPlan(scene.room, entry.planErrorCm, draws),
      imagePoints: listImagePoints(scene.room, scene.camera),
    };
  }
  throw new Error(`${entry.id} は ${String(MAX_ATTEMPTS)} 回引いても内訳の条件を満たさなかった`);
}
