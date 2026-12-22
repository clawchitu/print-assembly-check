// 网格文件 → 几何 + 描边数据。按文件名缓存：两版共用的零件只下载、只算一次。
import * as THREE from 'three';
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { toCreasedNormals } from 'three/examples/jsm/utils/BufferGeometryUtils.js';
import { buildEdges, makeLineGeometry } from './lines';

export interface PartGeometry {
  /** 封闭的网格：数截面用 */
  geom: THREE.BufferGeometry;
  /** 上色用：折边两侧法线分开，曲面仍是平滑的 */
  shaded: THREE.BufferGeometry;
  pos: Float32Array;
  idx: Uint32Array;
  lines: THREE.InstancedBufferGeometry;
}

const cache = new Map<string, Promise<PartGeometry>>();

async function getMesh(url: string): Promise<ArrayBuffer> {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`模型取不到（${r.status}）`);
  return r.arrayBuffer();
}

/** get：不是直接下载的（要带口令）从哪里取 */
export function loadPart(url: string, get: (url: string) => Promise<ArrayBuffer> = getMesh): Promise<PartGeometry> {
  let p = cache.get(url);
  if (!p) {
    p = get(url).then(parsePart);
    cache.set(url, p);
    // 失败的不留在缓存里，下次还能重试
    p.catch(() => cache.delete(url));
  }
  return p;
}

export async function parsePart(data: ArrayBuffer): Promise<PartGeometry> {
  const gltf = await new GLTFLoader().setMeshoptDecoder(MeshoptDecoder).parseAsync(data, '');
  gltf.scene.updateMatrixWorld(true);
  const P: number[] = [];
  const I: number[] = [];
  gltf.scene.traverse((o) => {
    const m = o as THREE.Mesh;
    if (!m.isMesh) return;
    const at = m.geometry.getAttribute('position');
    const base = P.length / 3;
    const v = new THREE.Vector3();
    for (let i = 0; i < at.count; i++) {
      v.fromBufferAttribute(at, i).applyMatrix4(m.matrixWorld);
      P.push(v.x, v.y, v.z);
    }
    const index = m.geometry.index;
    const n = index ? index.count : at.count;
    for (let i = 0; i < n; i++) I.push(base + (index ? index.getX(i) : i));
  });
  if (!I.length) throw new Error('模型是空的');
  const pos = new Float32Array(P);
  const idx = new Uint32Array(I);
  outward(pos, idx);
  const geom = new THREE.BufferGeometry();
  geom.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  geom.setIndex(new THREE.BufferAttribute(idx, 1));
  geom.computeBoundingBox();
  geom.computeBoundingSphere();
  return { geom, shaded: toCreasedNormals(geom, Math.PI / 6), pos, idx, lines: makeLineGeometry(buildEdges(pos, idx)) };
}

/** 有符号体积小于 0 说明三角形朝里，翻过来 */
function outward(pos: Float32Array, idx: Uint32Array) {
  let vol = 0;
  for (let t = 0; t < idx.length; t += 3) {
    const [a, b, c] = [idx[t] * 3, idx[t + 1] * 3, idx[t + 2] * 3];
    vol +=
      pos[a] * (pos[b + 1] * pos[c + 2] - pos[b + 2] * pos[c + 1]) -
      pos[a + 1] * (pos[b] * pos[c + 2] - pos[b + 2] * pos[c]) +
      pos[a + 2] * (pos[b] * pos[c + 1] - pos[b + 1] * pos[c]);
  }
  if (vol >= 0) return;
  for (let t = 0; t < idx.length; t += 3) [idx[t + 1], idx[t + 2]] = [idx[t + 2], idx[t + 1]];
}

/** 开放边的条数。0 = 封闭，切开才能封口 */
export function openEdges(idx: Uint32Array): number {
  const n = new Map<string, number>();
  for (let t = 0; t < idx.length; t += 3) {
    for (let e = 0; e < 3; e++) {
      const [a, b] = [idx[t + e], idx[t + ((e + 1) % 3)]];
      const k = a < b ? `${a},${b}` : `${b},${a}`;
      n.set(k, (n.get(k) ?? 0) + 1);
    }
  }
  return [...n.values()].filter((c) => c % 2).length;
}
