// 写真の要約値（SHA-256）。PNG ではなく、幅・高さ・画素の並びから取る。
// PNG の圧縮の結果は zlib の版で変わりうるが、画素は種と式だけで決まるため。
import { createHash } from "node:crypto";
import type { Photo } from "../src/synthetic/room-types.ts";

export function photoDigest(photo: Photo): string {
  return createHash("sha256").update(`${String(photo.widthPx)}x${String(photo.heightPx)}\n`).update(photo.rgb).digest("hex");
}
