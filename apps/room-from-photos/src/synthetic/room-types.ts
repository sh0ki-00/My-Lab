// 作り物の部屋（Issue #58）の型。部屋の座標は模擬計算（docs/room-from-photos/camera-check.mjs）と同じにする。
// 奥の壁が Z = 0、手前が負、床が Y = 0、左の壁が X = 0、右の壁が X = 部屋の幅。長さの単位は m。

export type LensMm = 16 | 20 | 24;
export type PlanErrorCm = 2 | 5 | 10;
export type SideWall = "left" | "right";
export type Wall = SideWall | "back" | "front";
export type Surface = Wall | "floor" | "ceiling";

// 仕様書 8 章の内訳の表の 5 行
export type RoomCategory = "frontal-two-edges" | "oblique" | "frontal-few-edges" | "cropped-one-side" | "near-square";

interface CatalogBase {
  readonly id: string;
  readonly seed: number;
  readonly lensMm: LensMm;
  readonly planErrorCm: PlanErrorCm;
}

// 一覧の 1 行。内訳ごとに、仕様書の表が決める条件だけを持つ。ほかの値は種から決める
export type CatalogEntry =
  | (CatalogBase & {
      readonly category: "frontal-two-edges";
      readonly edgeSpacingM: 0.8 | 1.6;
      readonly backWallDistance: "near" | "far";
    })
  | (CatalogBase & { readonly category: "oblique"; readonly tilt: "level" | "down-5" | "up-5" })
  | (CatalogBase & { readonly category: "frontal-few-edges"; readonly visibleEdgeCount: 0 | 1 })
  | (CatalogBase & { readonly category: "cropped-one-side"; readonly cropSide: SideWall; readonly cropFraction: number })
  | (CatalogBase & { readonly category: "near-square" });

export interface Vec3 {
  readonly x: number;
  readonly y: number;
  readonly z: number;
}

// 開口部の位置。横の壁は奥の壁からの距離、奥と手前の壁は左の壁からの距離で、始まりと終わりを持つ
export interface Opening {
  readonly kind: "window" | "door";
  readonly wall: Wall;
  readonly startM: number;
  readonly endM: number;
  readonly sillM: number;
  readonly headM: number;
}

export interface RoomShape {
  readonly widthM: number;
  readonly depthM: number;
  readonly heightM: number;
  readonly openings: readonly Opening[];
}

export interface CropTruth {
  readonly side: SideWall;
  readonly fraction: number;
}

export interface CameraTruth {
  readonly position: Vec3;
  readonly distanceToBackWallM: number;
  readonly yawDeg: number;
  readonly pitchDeg: number;
  readonly lensMm: LensMm;
  readonly focalPx: number;
  readonly principalPointPx: { readonly x: number; readonly y: number };
  readonly imageWidthPx: number;
  readonly imageHeightPx: number;
  readonly crop: CropTruth | null;
}

export interface FloorPlanOpening {
  readonly kind: Opening["kind"];
  readonly wall: Wall;
  readonly startM: number;
  readonly endM: number;
}

// 間取り図。正解の長さに、誤差の大きさを標準偏差にした正規分布の誤差を足した値。高さは間取り図に無い
export interface FloorPlan {
  readonly planErrorCm: PlanErrorCm;
  readonly widthM: number;
  readonly depthM: number;
  readonly openings: readonly FloorPlanOpening[];
}

// 正解の点が写真のどこに写るか。isInFrame はカメラの前にあり、写真の枠に入ること
export interface ImagePoint {
  readonly label: string;
  readonly world: Vec3;
  readonly xPx: number;
  readonly yPx: number;
  readonly isInFrame: boolean;
}

export interface RoomTruth {
  readonly id: string;
  readonly seed: number;
  readonly category: RoomCategory;
  readonly room: RoomShape;
  readonly camera: CameraTruth;
  readonly floorPlan: FloorPlan;
  readonly imagePoints: readonly ImagePoint[];
}

// 写真。画素は左上から行ごとに、赤・緑・青の 3 バイトで並べる
export interface Photo {
  readonly widthPx: number;
  readonly heightPx: number;
  readonly rgb: Uint8Array;
}
