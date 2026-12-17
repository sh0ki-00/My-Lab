// 敷物の形（Issue #59）。Poly Haven に敷物の立体が無いので、形はこの式で作る厚み 8〜10mm の板にする。
// 表には Poly Haven の CC0 の布の模様（色・法線・粗さの 3 枚）を、実物の大きさ（目録の textureTileMm）で繰り返して貼る。
// 座標は家具の座標（床の中央が原点、Y が上、正面が +Z、単位 m）で、底が Y = 0。
import type { GltfImage, GltfMaterial, TextureRef, TextureSampler } from "./gltf.ts";
import type { Cc0Asset, Cc0FileRole } from "./manifest.ts";
import { boundsOf, type Cc0Model, type WorldPrimitive } from "./model.ts";

const MM_PER_M = 1000;
const LINEAR = 9729;
const LINEAR_MIPMAP_LINEAR = 9987;
const REPEAT = 10497;
const SAMPLER: TextureSampler = { magFilter: LINEAR, minFilter: LINEAR_MIPMAP_LINEAR, wrapS: REPEAT, wrapT: REPEAT };
// 布は金属でない。粗さの絵は灰色 1 枚なので、緑（粗さ）にも青（金属らしさ）にも同じ値が入るが、metallicFactor 0 で青を消す
const RUG_METALLIC = 0;

interface Face {
  readonly normal: readonly [number, number, number];
  readonly tangent: readonly [number, number, number];
  // 面の 4 隅（反時計回りに見える順）
  readonly corners: readonly (readonly [number, number, number])[];
}

function faces(w: number, d: number, t: number): Face[] {
  const x0 = -w / 2;
  const x1 = w / 2;
  const z0 = -d / 2;
  const z1 = d / 2;
  return [
    { normal: [0, 1, 0], tangent: [1, 0, 0], corners: [[x0, t, z1], [x1, t, z1], [x1, t, z0], [x0, t, z0]] },
    { normal: [0, -1, 0], tangent: [1, 0, 0], corners: [[x0, 0, z0], [x1, 0, z0], [x1, 0, z1], [x0, 0, z1]] },
    { normal: [0, 0, 1], tangent: [1, 0, 0], corners: [[x0, 0, z1], [x1, 0, z1], [x1, t, z1], [x0, t, z1]] },
    { normal: [0, 0, -1], tangent: [-1, 0, 0], corners: [[x1, 0, z0], [x0, 0, z0], [x0, t, z0], [x1, t, z0]] },
    { normal: [1, 0, 0], tangent: [0, 0, -1], corners: [[x1, 0, z1], [x1, 0, z0], [x1, t, z0], [x1, t, z1]] },
    { normal: [-1, 0, 0], tangent: [0, 0, 1], corners: [[x0, 0, z0], [x0, 0, z1], [x0, t, z1], [x0, t, z0]] },
  ];
}

function textureRef(image: number, path: string): TextureRef {
  return { texture: image, image, imageUri: path, texCoord: 0, sampler: SAMPLER, transform: null };
}

function pathOf(asset: Cc0Asset, role: Cc0FileRole): string {
  const file = asset.files.find((candidate) => candidate.role === role);
  if (file === undefined) throw new Error(`敷物 ${asset.id} の目録に ${role} の模様が無い`);
  return file.path;
}

// 目録の self-made-slab の 1 行から、板の形と材質を作る
export function buildRugSlab(asset: Cc0Asset): Cc0Model {
  if (asset.shape.kind !== "self-made-slab") throw new Error(`${asset.id} は敷物の板でない（形 ${asset.shape.kind}）`);
  const { widthMm, depthMm, thicknessMm, textureTileMm } = asset.shape;
  const w = widthMm / MM_PER_M;
  const d = depthMm / MM_PER_M;
  const t = thicknessMm / MM_PER_M;
  const tileU = textureTileMm[0] / MM_PER_M;
  const tileV = textureTileMm[1] / MM_PER_M;
  const list = faces(w, d, t);
  const positions = new Float32Array(list.length * 4 * 3);
  const normals = new Float32Array(list.length * 4 * 3);
  const tangents = new Float32Array(list.length * 4 * 4);
  const texcoords = new Float32Array(list.length * 4 * 2);
  const indices = new Uint32Array(list.length * 6);
  list.forEach((face, f) => {
    // 面の上の長さ（m）を模様 1 枚の大きさで割って UV にする。glTF の UV は v が下向き
    const bitangent = [
      face.normal[1] * face.tangent[2] - face.normal[2] * face.tangent[1],
      face.normal[2] * face.tangent[0] - face.normal[0] * face.tangent[2],
      face.normal[0] * face.tangent[1] - face.normal[1] * face.tangent[0],
    ];
    face.corners.forEach((corner, c) => {
      const v = f * 4 + c;
      positions.set(corner, v * 3);
      normals.set(face.normal, v * 3);
      tangents.set([...face.tangent, 1], v * 4);
      const along = corner[0] * face.tangent[0] + corner[1] * face.tangent[1] + corner[2] * face.tangent[2];
      const across = corner[0] * (bitangent[0] ?? 0) + corner[1] * (bitangent[1] ?? 0) + corner[2] * (bitangent[2] ?? 0);
      texcoords.set([along / tileU, -across / tileV], v * 2);
    });
    indices.set([f * 4, f * 4 + 1, f * 4 + 2, f * 4, f * 4 + 2, f * 4 + 3], f * 6);
  });
  const images: GltfImage[] = (["diffuse", "normal", "roughness"] as const).map((role) => {
    const path = pathOf(asset, role);
    return { name: path, uri: path, mimeType: "image/jpeg", bytes: null };
  });
  const [diffuse, normal, roughness] = images.map((image) => image.uri ?? "");
  const material: GltfMaterial = {
    name: `${asset.id}-rug`,
    baseColorFactor: [1, 1, 1, 1],
    baseColorTexture: textureRef(0, diffuse ?? ""),
    metallicFactor: RUG_METALLIC,
    roughnessFactor: 1,
    metallicRoughnessTexture: textureRef(2, roughness ?? ""),
    normalTexture: { ...textureRef(1, normal ?? ""), scale: 1 },
    occlusionTexture: null,
    emissiveFactor: [0, 0, 0],
    emissiveTexture: null,
    emissiveStrength: 1,
    alphaMode: "OPAQUE",
    alphaCutoff: 0.5,
    doubleSided: false,
  };
  const primitive: WorldPrimitive = {
    nodeName: asset.id,
    meshName: `${asset.id}-slab`,
    positions,
    normals,
    tangents,
    texcoords0: texcoords,
    texcoords1: null,
    indices,
    material: 0,
  };
  return { id: asset.id, kind: asset.kind, primitives: [primitive], materials: [material], images, bounds: boundsOf([primitive]), armOcclusion: false };
}
