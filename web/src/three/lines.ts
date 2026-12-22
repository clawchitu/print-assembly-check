// 描边和切面轮廓：折边 + 光滑曲面的外轮廓（在顶点着色器里按视角判断），线宽按屏幕像素。
import * as THREE from 'three';

export interface Segments {
  start: Float32Array;
  end: Float32Array;
  /** 相邻两个面的法线 */
  n1: Float32Array;
  n2: Float32Array;
  /** 1 = 一直画；0 = 只在它是外轮廓时画 */
  kind: Float32Array;
  count: number;
}

// 位置相同的顶点先并掉，再建「边 → 相邻面」表。两面几乎共面的边丢掉。
export function buildEdges(pos: Float32Array, idx: Uint32Array, creaseDeg = 30): Segments {
  const nv = pos.length / 3;
  const remap = new Uint32Array(nv);
  const map = new Map<string, number>();
  for (let i = 0; i < nv; i++) {
    const k = Math.round(pos[i * 3] * 1e4) + ',' + Math.round(pos[i * 3 + 1] * 1e4) + ',' + Math.round(pos[i * 3 + 2] * 1e4);
    let id = map.get(k);
    if (id === undefined) { id = i; map.set(k, i); }
    remap[i] = id;
  }
  const nt = idx.length / 3;
  const fn = new Float32Array(nt * 3);
  const fa = new Float32Array(nt);
  for (let t = 0; t < nt; t++) {
    const a = remap[idx[t * 3]] * 3, b = remap[idx[t * 3 + 1]] * 3, c = remap[idx[t * 3 + 2]] * 3;
    const ux = pos[b] - pos[a], uy = pos[b + 1] - pos[a + 1], uz = pos[b + 2] - pos[a + 2];
    const vx = pos[c] - pos[a], vy = pos[c + 1] - pos[a + 1], vz = pos[c + 2] - pos[a + 2];
    let nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
    const l = Math.hypot(nx, ny, nz);
    fa[t] = l;
    if (l > 0) { nx /= l; ny /= l; nz /= l; }
    fn[t * 3] = nx; fn[t * 3 + 1] = ny; fn[t * 3 + 2] = nz;
  }
  const emap = new Map<number, [number, number, number, number, number]>(); // [a, b, f1, f2, count]
  for (let t = 0; t < nt; t++) {
    if (fa[t] < 1e-10) continue; // 退化三角形不参与
    for (let e = 0; e < 3; e++) {
      let a = remap[idx[t * 3 + e]], b = remap[idx[t * 3 + (e + 1) % 3]];
      if (a === b) continue;
      if (a > b) { const x = a; a = b; b = x; }
      const k = a * nv + b;
      const r = emap.get(k);
      if (r) { if (r[4] === 1) r[3] = t; r[4]++; } else emap.set(k, [a, b, t, -1, 1]);
    }
  }
  const cosC = Math.cos(creaseDeg * Math.PI / 180);
  const S: number[] = [], E: number[] = [], N1: number[] = [], N2: number[] = [], K: number[] = [];
  for (const [a, b, f1, f2, cnt] of emap.values()) {
    let kind = 1;
    const n1 = [fn[f1 * 3], fn[f1 * 3 + 1], fn[f1 * 3 + 2]];
    let n2 = n1;
    if (cnt === 2) {
      n2 = [fn[f2 * 3], fn[f2 * 3 + 1], fn[f2 * 3 + 2]];
      const d = n1[0] * n2[0] + n1[1] * n2[1] + n1[2] * n2[2];
      if (d > 0.99995) continue;   // 共面，不是边
      kind = d < cosC ? 1 : 0;
    }
    S.push(pos[a * 3], pos[a * 3 + 1], pos[a * 3 + 2]);
    E.push(pos[b * 3], pos[b * 3 + 1], pos[b * 3 + 2]);
    N1.push(...n1); N2.push(...n2); K.push(kind);
  }
  return { start: new Float32Array(S), end: new Float32Array(E), n1: new Float32Array(N1), n2: new Float32Array(N2), kind: new Float32Array(K), count: K.length };
}

// 平面 n·p + c = 0 和网格求交，得到切面外轮廓线段（零件本地坐标）
export function sliceMesh(pos: Float32Array, idx: Uint32Array, n: THREE.Vector3, c: number): Segments {
  const S: number[] = [], E: number[] = [];
  const d = (i: number) => { const v = n.x * pos[i * 3] + n.y * pos[i * 3 + 1] + n.z * pos[i * 3 + 2] + c; return v === 0 ? 1e-9 : v; };
  const lerp = (i: number, j: number, di: number, dj: number, out: number[]) => {
    const t = di / (di - dj);
    out.push(pos[i * 3] + (pos[j * 3] - pos[i * 3]) * t, pos[i * 3 + 1] + (pos[j * 3 + 1] - pos[i * 3 + 1]) * t, pos[i * 3 + 2] + (pos[j * 3 + 2] - pos[i * 3 + 2]) * t);
  };
  for (let t = 0; t < idx.length; t += 3) {
    const i0 = idx[t], i1 = idx[t + 1], i2 = idx[t + 2];
    const d0 = d(i0), d1 = d(i1), d2 = d(i2);
    const s0 = d0 > 0, s1 = d1 > 0, s2 = d2 > 0;
    if (s0 === s1 && s1 === s2) continue;
    const pts: number[] = [];
    if (s0 !== s1) lerp(i0, i1, d0, d1, pts);
    if (s1 !== s2) lerp(i1, i2, d1, d2, pts);
    if (s2 !== s0) lerp(i2, i0, d2, d0, pts);
    if (pts.length === 6) { S.push(pts[0], pts[1], pts[2]); E.push(pts[3], pts[4], pts[5]); }
  }
  const m = S.length / 3;
  return { start: new Float32Array(S), end: new Float32Array(E), n1: new Float32Array(m * 3), n2: new Float32Array(m * 3), kind: new Float32Array(m).fill(1), count: m };
}

const LINE_VS = /* glsl */`
attribute vec3 iStart;
attribute vec3 iEnd;
attribute vec3 iN1;
attribute vec3 iN2;
attribute float iKind;
uniform vec2 resolution;   // 绘图缓冲区像素
uniform float linewidth;   // 设备像素
uniform float depthBias;   // NDC 里往相机挪一点，免得被自己的面挡住
#include <common>
#include <clipping_planes_pars_vertex>
void main() {
  vec4 s = modelViewMatrix * vec4(iStart, 1.0);
  vec4 e = modelViewMatrix * vec4(iEnd, 1.0);
  bool show = iKind > 0.5;
  if (!show) {
    // 正交相机看向 -Z：法线 z>0 朝相机。两面一朝一背 → 是轮廓线
    float a = (normalMatrix * iN1).z;
    float b = (normalMatrix * iN2).z;
    show = (a > 0.0) != (b > 0.0);
  }
  if (!show) { gl_Position = vec4(2.0, 2.0, 2.0, 1.0); return; }
  vec4 cs = projectionMatrix * s;
  vec4 ce = projectionMatrix * e;
  vec2 dir = (ce.xy / ce.w - cs.xy / cs.w) * resolution;
  float L = length(dir);
  dir = L > 1e-6 ? dir / L : vec2(1.0, 0.0);
  vec2 nrm = vec2(-dir.y, dir.x);
  vec4 c = mix(cs, ce, position.x);
  vec2 off = nrm * position.y * linewidth * 0.5 + dir * (position.x * 2.0 - 1.0) * linewidth * 0.2;
  c.xy += off / resolution * 2.0 * c.w;
  c.z -= depthBias * c.w;
  gl_Position = c;
  vec4 mvPosition = mix(s, e, position.x);
  #include <clipping_planes_vertex>
}`;
const LINE_FS = /* glsl */`
uniform vec3 color;
uniform float opacity;
uniform float dash;        // 虚线一段多长，设备像素；0 是实线
#include <clipping_planes_pars_fragment>
void main() {
  #include <clipping_planes_fragment>
  // 曲线的边是一小段一小段的，按屏幕位置断开，不按每段的长度
  if (dash > 0.0 && mod(gl_FragCoord.x + gl_FragCoord.y, dash * 2.0) > dash * 1.2) discard;
  gl_FragColor = vec4(color, opacity);
  #include <colorspace_fragment>
}`;

// 切面封口材质：实色 + 屏幕空间 45° 剖面线
export const CAP_VS = /* glsl */`
void main() { gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`;
export const CAP_FS = /* glsl */`
uniform vec3 color;
uniform vec3 hatchColor;
uniform float spacing;   // 设备像素
uniform float hatchOn;
uniform float lineW;     // 设备像素
void main() {
  vec3 col = color;
  if (hatchOn > 0.5) {
    float u = mod(gl_FragCoord.x + gl_FragCoord.y, spacing);
    float k = 1.0 - smoothstep(lineW * 0.5, lineW * 0.5 + 1.0, abs(u - spacing * 0.5));
    col = mix(color, hatchColor, k);
  }
  gl_FragColor = vec4(col, 1.0);
  #include <colorspace_fragment>
}`;

// 每份几何自己带一份四边形。共用的话，释放其中一份会把别人正在用的显存也删掉
const QUAD = [0, -1, 0, 1, -1, 0, 0, 1, 0, 1, 1, 0];

export function makeLineGeometry(ed: Segments) {
  const g = new THREE.InstancedBufferGeometry();
  g.setIndex([0, 1, 2, 2, 1, 3]);
  g.setAttribute('position', new THREE.BufferAttribute(new Float32Array(QUAD), 3));
  g.setAttribute('iStart', new THREE.InstancedBufferAttribute(ed.start, 3));
  g.setAttribute('iEnd', new THREE.InstancedBufferAttribute(ed.end, 3));
  g.setAttribute('iN1', new THREE.InstancedBufferAttribute(ed.n1, 3));
  g.setAttribute('iN2', new THREE.InstancedBufferAttribute(ed.n2, 3));
  g.setAttribute('iKind', new THREE.InstancedBufferAttribute(ed.kind, 1));
  g.instanceCount = ed.count;
  return g;
}

export function makeLineMaterial(color: THREE.ColorRepresentation, opacity: number) {
  return new THREE.ShaderMaterial({
    vertexShader: LINE_VS, fragmentShader: LINE_FS,
    uniforms: {
      color: { value: new THREE.Color(color) }, opacity: { value: opacity },
      resolution: { value: new THREE.Vector2(1, 1) }, linewidth: { value: 1 }, dash: { value: 0 }, depthBias: { value: 0 },
    },
    transparent: true, depthWrite: false, clipping: true,
  });
}

