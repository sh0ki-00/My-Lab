// Issue #59: 取った本物の模様 64 枚を全部、自作の復号で戻し、記録した SHA-256 と比べる（機械をまたいで同じ画素か）。
// 記録は scripts/cc0-furniture-report.ts --write-digests が書いた。そのとき Pillow（libjpeg-turbo）と比べた差は 64 枚とも 0。
// 置き場（.cache/cc0-furniture）が要る。無ければ skip にせず、npm run fetch:furniture を先に回すよう書いた誤りで落とす。
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { before, describe, it } from "node:test";
import { assertCc0CacheReady, readCc0Image, readCc0Manifest } from "../../scripts/cc0-furniture-cache.ts";
import { isFields } from "../../src/shared/narrow.ts";

const DIGESTS = new URL("../fixtures/cc0-texture-digests.json", import.meta.url);
const TEXTURE_COUNT = 64;

const manifest = readCc0Manifest();

function readDigests(): Readonly<Record<string, unknown>> {
  const parsed: unknown = JSON.parse(readFileSync(DIGESTS, "utf8"));
  assert.ok(isFields(parsed) && isFields(parsed.textures));
  return parsed.textures;
}

describe("取った本物の模様を復号する", () => {
  before(() => {
    assertCc0CacheReady(manifest);
  });

  it(`JPEG ${String(TEXTURE_COUNT)} 枚を全部復号し、大きさと画素の SHA-256 が記録と合う`, () => {
    const digests = readDigests();
    const jpegs = manifest.assets.flatMap((asset) => asset.files.filter((file) => file.path.endsWith(".jpg")).map((file) => ({ asset, file })));
    assert.equal(jpegs.length, TEXTURE_COUNT);
    assert.deepEqual(Object.keys(digests).sort(), jpegs.map(({ asset, file }) => `${asset.id}/${file.path}`).sort());
    for (const { asset, file } of jpegs) {
      const key = `${asset.id}/${file.path}`;
      const image = readCc0Image(asset, file.path);
      const recorded = digests[key];
      assert.ok(isFields(recorded), key);
      assert.deepEqual(
        { widthPx: image.widthPx, heightPx: image.heightPx, channels: image.channels, sha256: createHash("sha256").update(image.data).digest("hex") },
        recorded,
        key,
      );
    }
  });
});
