// 3D 视图：说明书线稿的样子，正交相机，剖面封口。只管画，不认识报告。
// 按需渲染：没有动画、没人动的时候一帧都不画。
import * as THREE from 'three';
import type { ScenePart } from '../model/scene';
import type { Pose, Vec3 } from '../model/types';
import { attachControls } from './controls';
import { CAP_FS, CAP_VS, makeLineGeometry, makeLineMaterial, sliceMesh } from './lines';
import type { PartGeometry } from './loader';
import { ABOUT, EDGE, FINISH, GHOST, ROLE, SECTION } from './palette';

export interface Insets {
  top: number;
  right: number;
  bottom: number;
  left: number;
}
export interface View {
  /** 相机在 az 方向（从 +X 往 +Y 转）、仰角 el 处往目标看，单位度 */
  az: number;
  el: number;
  target: THREE.Vector3;
  /** 一个 CSS 像素是多少毫米 */
  mmPerPx: number;
}
export interface Projected {
  x: number;
  y: number;
  /** 在画面里，而且没在被切掉的那半边 */
  visible: boolean;
}

interface Node {
  part: ScenePart;
  g: PartGeometry;
  group: THREE.Group;
  solid: THREE.Mesh<THREE.BufferGeometry, THREE.MeshLambertMaterial>;
  line: THREE.Mesh<THREE.InstancedBufferGeometry, THREE.ShaderMaterial>;
  stencil: THREE.Mesh<THREE.BufferGeometry, THREE.MeshBasicMaterial>;
  cap: THREE.Mesh<THREE.BufferGeometry, THREE.ShaderMaterial>;
  slice: THREE.Mesh<THREE.InstancedBufferGeometry, THREE.ShaderMaterial> | null;
  sliceKey: string;
  /** 被切掉的那半，淡淡地垫在最底下 */
  ghost: { group: THREE.Group; fill: THREE.Mesh<THREE.BufferGeometry, THREE.MeshBasicMaterial>; line: THREE.Mesh<THREE.InstancedBufferGeometry, THREE.ShaderMaterial> };
  edgeWidth: number;
  edgeOpacity: number;
}

const CLOSEST = 40;
const UP = new THREE.Vector3(0, 0, 1);
const rad = (d: number) => (d * Math.PI) / 180;
const ease = (t: number) => 1 - (1 - t) ** 3;
export const reducedMotion = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false;

export function basis(az: number, el: number) {
  const z = new THREE.Vector3(Math.cos(rad(el)) * Math.cos(rad(az)), Math.cos(rad(el)) * Math.sin(rad(az)), Math.sin(rad(el)));
  const x = new THREE.Vector3(-Math.sin(rad(az)), Math.cos(rad(az)), 0);
  return { x, y: new THREE.Vector3().crossVectors(z, x), z };
}

export class Viewer {
  readonly canvas: HTMLCanvasElement;
  view: View = { az: -62, el: 16, target: new THREE.Vector3(), mmPerPx: 0.1 };
  /** 画了多少帧；测「没人动就不画」用 */
  frames = 0;
  onUserInput: () => void = () => {};
  onLost: () => void = () => {};
  onRestored: () => void = () => {};
  /** 画布大小变了 */
  onResize: () => void = () => {};

  private renderer: THREE.WebGLRenderer;
  private scene = new THREE.Scene();
  private camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 1000);
  private root = new THREE.Group();
  /** 被切掉的那半单独一层，先画；它在前在后都压不住切面和零件 */
  private under = new THREE.Scene();
  private nodes = new Map<string, Node>();
  private plane: THREE.Plane | null = null;
  private W = 1;
  private H = 1;
  private insets: Insets = { top: 0, right: 0, bottom: 0, left: 0 };
  private raf = 0;
  private listeners = new Set<() => void>();
  private ro: ResizeObserver;
  private detach: () => void;
  private flight: { from: View; to: View; t0: number; ms: number } | null = null;
  private entry: { t: number; ms: number; last: number; playing: boolean; done: () => void } | null = null;
  private explode = 0;
  private bounds = new THREE.Box3();
  private dead = false;

  constructor(private host: HTMLElement) {
    // 建不出 WebGL 会抛错，由外面退回剖面图
    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, stencil: true, powerPreference: 'low-power' });
    this.renderer.setClearColor(0x000000, 0);
    this.renderer.localClippingEnabled = true;
    this.canvas = this.renderer.domElement;
    this.canvas.tabIndex = 0;
    this.canvas.setAttribute('role', 'img');
    host.appendChild(this.canvas);

    const hemi = new THREE.HemisphereLight('#FFFFFF', '#D8D2C6', 1.55);
    hemi.position.set(0, 0, 1);
    const key = new THREE.DirectionalLight('#FFFFFF', 1.35);
    key.position.set(-0.6, 1, 1.2);
    key.target.position.set(0, 0, -1);
    this.camera.add(key, key.target);
    this.scene.add(hemi, this.camera, this.root);

    this.detach = attachControls(this.canvas, {
      onStart: () => {
        this.flight = null;
        this.onUserInput();
      },
      rotate: (dx, dy) => {
        this.view.az -= dx * 0.4;
        this.view.el = Math.max(-89, Math.min(89, this.view.el + dy * 0.4));
        this.changed();
      },
      pan: (dx, dy) => {
        const b = basis(this.view.az, this.view.el);
        this.view.target.addScaledVector(b.x, -dx * this.view.mmPerPx).addScaledVector(b.y, dy * this.view.mmPerPx);
        this.changed();
      },
      zoom: (f, x, y) => {
        const { cx, cy } = this.center();
        const b = basis(this.view.az, this.view.el);
        const next = Math.max(0.004, Math.min(2, this.view.mmPerPx / f));
        const k = this.view.mmPerPx - next;
        this.view.target.addScaledVector(b.x, (x - cx) * k).addScaledVector(b.y, -(y - cy) * k);
        this.view.mmPerPx = next;
        this.changed();
      },
    });
    this.canvas.addEventListener('webglcontextlost', (e) => {
      e.preventDefault();
      if (!this.dead) this.onLost();
    });
    this.canvas.addEventListener('webglcontextrestored', () => {
      if (this.dead) return;
      this.onRestored();
      this.render();
    });
    this.ro = new ResizeObserver(() => this.resize());
    this.ro.observe(host);
    this.resize();
  }

  // ───────── 场景 ─────────

  /** 换零件、位置、颜色。同名同模型的零件留着不重建。 */
  setParts(list: { part: ScenePart; g: PartGeometry }[]) {
    const keep = new Set(list.map((x) => `${x.part.name}|${x.part.mesh}`));
    for (const [k, n] of this.nodes) {
      if (keep.has(k)) continue;
      this.dropNode(n);
      this.nodes.delete(k);
    }
    // 这个动作的件最后画：紧配合是零间隙，两个封口贴在一起时要让它在上面
    const order = [...list].sort((a, b) => Number(a.part.isNew) - Number(b.part.isNew));
    this.bounds.makeEmpty();
    order.forEach(({ part, g }, i) => {
      const k = `${part.name}|${part.mesh}`;
      let n = this.nodes.get(k);
      if (!n) {
        n = this.makeNode(part, g);
        this.nodes.set(k, n);
      }
      n.part = part;
      this.paint(n, i);
      this.bounds.union(g.geom.boundingBox!.clone().applyMatrix4(poseMatrix(part.pose)));
    });
    this.entry = null;
    this.place();
    this.render();
  }

  private makeNode(part: ScenePart, g: PartGeometry): Node {
    const group = new THREE.Group();
    const solid = new THREE.Mesh(g.shaded, new THREE.MeshLambertMaterial({ polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 }));
    const line = new THREE.Mesh(g.lines, makeLineMaterial(EDGE.color, EDGE.opacity));
    line.frustumCulled = false;
    // 封口：正反面都画进模板并取反，被切开的截面处计数为奇，再在切平面上只给奇数处上色
    const invert = THREE.InvertStencilOp;
    const stencil = new THREE.Mesh(
      g.geom,
      new THREE.MeshBasicMaterial({
        colorWrite: false, depthWrite: false, depthTest: false, side: THREE.DoubleSide,
        stencilWrite: true, stencilFunc: THREE.AlwaysStencilFunc, stencilFail: invert, stencilZFail: invert, stencilZPass: invert,
      }),
    );
    const zero = THREE.ReplaceStencilOp;
    const cap = new THREE.Mesh(
      new THREE.PlaneGeometry(1, 1),
      new THREE.ShaderMaterial({
        vertexShader: CAP_VS, fragmentShader: CAP_FS, side: THREE.DoubleSide,
        uniforms: { color: { value: new THREE.Color() }, hatchColor: { value: new THREE.Color() }, spacing: { value: 10 }, hatchOn: { value: 1 }, lineW: { value: 1 } },
        stencilWrite: true, stencilRef: 0, stencilFunc: THREE.NotEqualStencilFunc, stencilFail: zero, stencilZFail: zero, stencilZPass: zero,
      }),
    );
    cap.frustumCulled = false;
    group.add(solid, line, stencil, cap);
    this.root.add(group);
    const fill = new THREE.Mesh(g.geom, new THREE.MeshBasicMaterial({ side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 }));
    const outline = new THREE.Mesh(g.lines, makeLineMaterial(EDGE.color, GHOST.edgeOpacity));
    outline.frustumCulled = false;
    const ghost = { group: new THREE.Group(), fill, line: outline };
    ghost.group.add(fill, outline);
    this.under.add(ghost.group);
    return { part, g, group, solid, line, stencil, cap, ghost, slice: null, sliceKey: '', edgeWidth: 1, edgeOpacity: 1 };
  }

  private dropNode(n: Node) {
    this.root.remove(n.group);
    this.under.remove(n.ghost.group);
    for (const m of [n.solid, n.line, n.stencil, n.cap, n.ghost.fill, n.ghost.line]) m.material.dispose();
    n.cap.geometry.dispose();
    this.dropSlice(n);
    // 几何留在加载缓存里，切回来不用重算；只把显存还掉
    n.g.shaded.dispose();
    n.g.geom.dispose();
    n.g.lines.dispose();
  }

  private dropSlice(n: Node) {
    if (!n.slice) return;
    n.group.remove(n.slice);
    n.slice.geometry.dispose();
    n.slice.material.dispose();
    n.slice = null;
    n.sliceKey = '';
  }

  private paint(n: Node, order: number) {
    const r = ROLE[n.part.role];
    const color = new THREE.Color(FINISH[n.part.finish]);
    if (r.tint) color.lerp(new THREE.Color(r.tint), r.amount ?? 0.5);
    if (r.lighten) color.lerp(new THREE.Color('#FFFFFF'), r.lighten);
    n.solid.material.color.copy(color);
    n.line.material.uniforms.color.value.set(r.edge ?? EDGE.color);
    n.edgeOpacity = r.edgeOpacity ?? EDGE.opacity;
    n.edgeWidth = r.edgeWidth ?? EDGE.width;
    // 说的件落在切掉的那半里时，影子也描虚线
    n.ghost.line.material.uniforms.color.value.set(n.part.about ? ABOUT.edge : EDGE.color);
    if (n.part.about) {
      n.line.material.uniforms.color.value.set(ABOUT.edge);
      n.edgeOpacity = ABOUT.edgeOpacity;
      n.edgeWidth = ABOUT.edgeWidth;
    }
    const cap = color.clone().lerp(new THREE.Color('#000000'), SECTION.darken);
    n.cap.material.uniforms.color.value.copy(cap);
    n.cap.material.uniforms.hatchColor.value.copy(cap.clone().lerp(new THREE.Color('#000000'), SECTION.hatchStrength));
    n.ghost.fill.material.color.copy(color).lerp(new THREE.Color(GHOST.paper), GHOST.fade);
    n.line.renderOrder = 2;
    n.stencil.renderOrder = 10 + order * 2;
    n.cap.renderOrder = 11 + order * 2;
  }

  /** 位置、透明度、封口：播放时每帧都走这里 */
  private place() {
    const away = this.plane ? [this.plane.clone().negate()] : [];
    const run = this.entry ? this.entry.t / this.entry.ms : 1;
    // 系统设了减少动态效果：只给起点和装好两个样子，中间不移动
    const p = reducedMotion() ? (run < 0.5 ? 0 : 1) : run;
    for (const n of this.nodes.values()) {
      const planes = this.plane && !n.part.whole ? [this.plane] : [];
      const { offset, from, isNew, explode } = n.part;
      const pos = new THREE.Vector3(...offset).addScaledVector(new THREE.Vector3(...explode), this.explode);
      let alpha = ROLE[n.part.role].alpha ?? 1;
      if (isNew && p < 1) {
        // 有装入方向就沿着它走；没有就原地淡入，不编路线
        if (from) pos.lerp(new THREE.Vector3(...from), 1 - Math.max(0, p));
        else alpha = p;
      }
      const m = poseMatrix(n.part.pose);
      pos.add(new THREE.Vector3().setFromMatrixPosition(m));
      n.group.quaternion.setFromRotationMatrix(m);
      n.ghost.group.quaternion.copy(n.group.quaternion);
      n.group.position.copy(pos);
      n.group.updateMatrix();
      const see = alpha < 0.999;
      const mat = n.solid.material;
      if (mat.transparent !== see) mat.needsUpdate = true;
      mat.transparent = see;
      mat.opacity = alpha;
      mat.depthWrite = !see;
      n.group.visible = alpha > 0.01;
      n.line.userData.alpha = alpha;
      for (const m of [mat, n.line.material, n.stencil.material]) {
        if ((m.clippingPlanes?.length ?? 0) !== planes.length) m.needsUpdate = true;
        m.clippingPlanes = planes;
      }
      // 切面没穿过的件只画一半：全在留下的那边不画影子，全被切掉的只剩影子，封口两种都不用算
      const side = this.sideOf(n);
      n.solid.visible = n.line.visible = side !== 'gone';
      n.ghost.group.position.copy(pos);
      n.ghost.group.visible = !!this.plane && !see && side !== 'kept';
      n.ghost.fill.material.clippingPlanes = n.ghost.line.material.clippingPlanes = away;
      const capped = side === 'cut' && !see && n.part.closed;
      n.stencil.visible = n.cap.visible = capped;
      if (!capped) this.dropSlice(n);
      else this.section(n);
    }
  }

  /** 切面穿过它，还是整个在留下的、切掉的那边 */
  private sideOf(n: Node): 'cut' | 'kept' | 'gone' {
    if (!this.plane || n.part.whole) return 'kept';
    const box = boxOf(n);
    if (this.plane.intersectsBox(box)) return 'cut';
    return this.plane.distanceToPoint(box.getCenter(new THREE.Vector3())) > 0 ? 'kept' : 'gone';
  }

  private section(n: Node) {
    // 在件自己的坐标里切
    const plane = this.plane!.clone().applyMatrix4(n.group.matrix.clone().invert());
    const { normal, constant: local } = plane;
    // 封口的底板只要盖住这个件的截面，不用每个件都铺满全屏
    const ball = n.g.geom.boundingSphere!;
    const size = ball.radius * 2.2 + 1;
    n.cap.position.copy(plane.projectPoint(ball.center, new THREE.Vector3()));
    n.cap.quaternion.setFromUnitVectors(UP, normal);
    n.cap.scale.set(size, size, 1);
    const key = `${normal.x},${normal.y},${normal.z},${local.toFixed(5)}`;
    if (n.sliceKey === key) return;
    this.dropSlice(n);
    n.sliceKey = key;
    const s = sliceMesh(n.g.pos, n.g.idx, normal, local);
    if (!s.count) return;
    const m = new THREE.Mesh(makeLineGeometry(s), makeLineMaterial(SECTION.edgeColor, SECTION.edgeOpacity));
    m.frustumCulled = false;
    m.renderOrder = 3;
    n.slice = m;
    n.group.add(m);
  }

  /** 切面：过 point，normal 那一侧切掉。null 关掉 */
  setSection(cut: { point: Vec3; normal: Vec3 } | null) {
    if (cut) {
      const n = new THREE.Vector3(...cut.normal).normalize();
      // 往保留的一侧挪 0.001 mm，免得正好落在平面上的面闪
      const pt = new THREE.Vector3(...cut.point).addScaledVector(n, -1e-3);
      this.plane = new THREE.Plane().setFromNormalAndCoplanarPoint(n.negate(), pt);
    } else this.plane = null;
    this.place();
    this.render();
  }

  setExplode(k: number) {
    this.explode = k;
    this.place();
    this.render();
  }

  // ───────── 播放 ─────────

  /** 从头播这个动作的装入；已经在播就接着播 */
  play(ms: number, done: () => void) {
    if (!this.entry) this.entry = { t: 0, ms, last: 0, playing: true, done };
    else Object.assign(this.entry, { playing: true, last: 0, done });
    this.place();
    this.render();
  }
  pause() {
    if (this.entry) this.entry.playing = false;
  }
  /** 直接到装好的样子 */
  settle() {
    this.entry = null;
    this.place();
    this.render();
  }

  // ───────── 相机 ─────────

  setInsets(i: Insets) {
    this.insets = i;
    this.render();
  }
  private center() {
    const { top, right, bottom, left } = this.insets;
    return { cx: (left + this.W - right) / 2, cy: (top + this.H - bottom) / 2 };
  }
  private free() {
    const { top, right, bottom, left } = this.insets;
    return { w: Math.max(60, this.W - left - right), h: Math.max(60, this.H - top - bottom) };
  }

  /** 让全部零件刚好装进没被面板盖住的那块。focus：镜头对准这个点，再放大几倍。route：把装入的起点也算进去。only：只装这几个件，空的就是全部 */
  fitView(az: number, el: number, { padding = 0.05, focus, route = false, only = [], poses }: { padding?: number; focus?: { at: Vec3; zoom: number }; route?: boolean; only?: string[]; /** 会动的：这几种样子都装得下 */ poses?: ((name: string) => Pose)[] } = {}): View {
    const b = basis(az, el);
    const lo = [Infinity, Infinity];
    const hi = [-Infinity, -Infinity];
    const all = [...this.nodes.values()];
    const some = all.filter((n) => only.includes(n.part.name));
    const seen = some.length ? some : all;
    const box = new THREE.Box3();
    for (const [n, pose] of seen.flatMap((n) => (poses?.map((at) => at(n.part.name)) ?? [n.part.pose]).map((x) => [n, x] as const))) {
      const { pos } = n.g;
      const m = poseMatrix(pose);
      box.union(n.g.geom.boundingBox!.clone().applyMatrix4(m));
      // 画面的横竖两个方向，换到件自己的坐标里量
      const [bx, by] = [b.x, b.y].map((v) => v.clone().transformDirection(m.clone().invert()));
      const o = new THREE.Vector3(...n.part.offset).addScaledVector(new THREE.Vector3(...n.part.explode), this.explode);
      o.add(new THREE.Vector3().setFromMatrixPosition(m));
      const stops = route && n.part.from ? [o, new THREE.Vector3(...n.part.from).add(new THREE.Vector3().setFromMatrixPosition(m))] : [o];
      const [xs, ys] = [stops.map((p) => p.dot(b.x)), stops.map((p) => p.dot(b.y))];
      for (let i = 0; i < pos.length; i += 3) {
        const x = pos[i] * bx.x + pos[i + 1] * bx.y + pos[i + 2] * bx.z;
        const y = pos[i] * by.x + pos[i + 1] * by.y + pos[i + 2] * by.z;
        for (let k = 0; k < stops.length; k++) {
          lo[0] = Math.min(lo[0], x + xs[k]);
          hi[0] = Math.max(hi[0], x + xs[k]);
          lo[1] = Math.min(lo[1], y + ys[k]);
          hi[1] = Math.max(hi[1], y + ys[k]);
        }
      }
    }
    const depth = box.isEmpty() ? 0 : box.getCenter(new THREE.Vector3()).dot(b.z);
    if (!Number.isFinite(lo[0])) return { ...this.view, az, el, target: this.view.target.clone() };
    const { w, h } = this.free();
    // 只有一颗小螺丝时也不贴到脸上：至少看得见周围 CLOSEST 毫米
    const span = (k: 0 | 1) => (some.length ? Math.max(CLOSEST, hi[k] - lo[k]) : hi[k] - lo[k]);
    const mmPerPx = Math.max(span(0) / w, span(1) / h) * (1 + 2 * padding);
    const target = new THREE.Vector3().addScaledVector(b.x, (lo[0] + hi[0]) / 2).addScaledVector(b.y, (lo[1] + hi[1]) / 2).addScaledVector(b.z, depth);
    if (focus) return { az, el, target: new THREE.Vector3(...focus.at), mmPerPx: mmPerPx / focus.zoom };
    return { az, el, target, mmPerPx };
  }

  flyTo(to: View, ms = 420) {
    if (reducedMotion() || ms <= 0) {
      this.flight = null;
      this.view = { ...to, target: to.target.clone() };
      this.changed();
      return;
    }
    // 走近的那一边
    const az = this.view.az + ((((to.az - this.view.az + 180) % 360) + 360) % 360) - 180;
    this.flight = { from: { ...this.view, target: this.view.target.clone() }, to: { ...to, az }, t0: performance.now(), ms };
    this.render();
  }

  private viewListeners = new Set<(v: View) => void>();
  /** 相机变了（人转的或镜头自己飞的） */
  onView(fn: (v: View) => void) {
    this.viewListeners.add(fn);
    return () => this.viewListeners.delete(fn);
  }
  /** 跟着另一个视图走，不再往回通知 */
  follow(v: View) {
    this.flight = null;
    this.view = { ...v, target: v.target.clone() };
    this.render();
  }
  private changed() {
    for (const fn of this.viewListeners) fn(this.view);
    this.render();
  }

  // ───────── 画 ─────────

  onRender(fn: () => void) {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }
  render() {
    if (!this.raf && !this.dead) this.raf = requestAnimationFrame((t) => this.frame(t));
  }

  private frame(now: number) {
    this.raf = 0;
    if (this.flight) {
      const { from, to, t0, ms } = this.flight;
      const k = Math.min(1, Math.max(0, (now - t0) / ms));
      const e = ease(k);
      this.view = {
        az: from.az + (to.az - from.az) * e,
        el: from.el + (to.el - from.el) * e,
        target: from.target.clone().lerp(to.target, e),
        mmPerPx: from.mmPerPx * (to.mmPerPx / from.mmPerPx) ** e,
      };
      if (k >= 1) this.flight = null;
      this.changed();
    }
    const run = this.entry;
    if (run?.playing) {
      // 切走再回来时这一帧的间隔会很长，别一下跳到头
      run.t = Math.min(run.ms, run.t + (run.last ? Math.min(100, now - run.last) : 0));
      run.last = now;
      if (run.t >= run.ms) this.entry = null;
      this.place();
      this.render();
      if (!this.entry) run.done();
    }
    this.draw();
  }

  private draw() {
    const { W, H, view, camera } = this;
    const { cx, cy } = this.center();
    const s = view.mmPerPx;
    const reach = this.bounds.isEmpty() ? 200 : this.bounds.getSize(new THREE.Vector3()).length() + 160;
    const { x, y, z } = basis(view.az, view.el);
    camera.position.copy(view.target).addScaledVector(z, reach * 2);
    camera.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(x, y, z));
    // 目标点落在没被面板盖住的那块的正中
    camera.left = -cx * s;
    camera.right = (W - cx) * s;
    camera.top = cy * s;
    camera.bottom = -(H - cy) * s;
    camera.near = 0.1;
    camera.far = reach * 4;
    camera.updateProjectionMatrix();
    camera.updateMatrixWorld();

    const dpr = this.renderer.getPixelRatio();
    const buf = this.renderer.getDrawingBufferSize(new THREE.Vector2());
    const bias = (2 * Math.max(0.12, s * 0.8)) / (camera.far - camera.near);
    const set = (m: THREE.ShaderMaterial, width: number, opacity: number) => {
      m.uniforms.resolution.value.copy(buf);
      m.uniforms.linewidth.value = width * dpr;
      m.uniforms.depthBias.value = bias;
      m.uniforms.opacity.value = opacity;
    };
    for (const n of this.nodes.values()) {
      // 拉远以后小件的线会挤成一团，按它在屏幕上的大小淡掉
      const px = (n.g.geom.boundingSphere!.radius * 2) / s;
      const fade = n.part.about ? 1 : Math.max(0.12, Math.min(1, (px - 8) / 40));
      n.line.material.uniforms.dash.value = n.part.about ? ABOUT.dash * dpr : 0;
      set(n.line.material, n.edgeWidth, n.edgeOpacity * fade * (n.line.userData.alpha ?? 1));
      n.ghost.line.material.uniforms.dash.value = n.line.material.uniforms.dash.value;
      if (this.plane) set(n.ghost.line.material, GHOST.edgeWidth, (n.part.about ? GHOST.aboutOpacity : GHOST.edgeOpacity) * fade);
      if (n.slice) set(n.slice.material, SECTION.edgeWidth, SECTION.edgeOpacity * fade);
      n.cap.material.uniforms.spacing.value = SECTION.hatchSpacing * dpr;
      n.cap.material.uniforms.lineW.value = Math.max(1, 0.9 * dpr);
    }
    if (this.plane) {
      this.renderer.render(this.under, camera);
      this.renderer.clearDepth();
      this.renderer.autoClear = false;
    }
    this.renderer.render(this.scene, camera);
    this.renderer.autoClear = true;
    this.frames++;
    for (const fn of this.listeners) fn();
  }

  private resize() {
    const r = this.host.getBoundingClientRect();
    this.W = Math.max(1, Math.round(r.width));
    this.H = Math.max(1, Math.round(r.height));
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.setSize(this.W, this.H, false);
    this.onResize();
    this.render();
  }

  // ───────── 给标注用 ─────────

  project(p: Vec3): Projected {
    const v = new THREE.Vector3(...p);
    v.project(this.camera);
    const x = ((v.x + 1) / 2) * this.W;
    const y = ((1 - v.y) / 2) * this.H;
    return { x, y, visible: x >= 0 && x <= this.W && y >= 0 && y <= this.H };
  }

  /** 画面上这一点（画布里的 CSS 像素）最前面的是哪个件、在哪；没点到就是 null */
  pick(x: number, y: number): { name: string; at: Vec3 } | null {
    const { z } = basis(this.view.az, this.view.el);
    const o = new THREE.Vector3((x / this.W) * 2 - 1, 1 - (y / this.H) * 2, -1).unproject(this.camera);
    const ray = new THREE.Raycaster(o, z.negate(), 0, 1e5);
    let best: { name: string; at: Vec3 } | null = null;
    let near = Infinity;
    for (const n of this.nodes.values()) {
      if (!n.group.visible || !ray.ray.intersectsBox(boxOf(n))) continue;
      const probe = new THREE.Mesh(n.g.geom, DOUBLE);
      probe.matrixWorld.copy(n.group.matrix);
      const hit = ray.intersectObject(probe, false).find((h) => !this.plane || n.part.whole || this.plane.distanceToPoint(h.point) > 0);
      if (hit && hit.distance < near) [near, best] = [hit.distance, { name: n.part.name, at: hit.point.toArray() }];
    }
    return best;
  }
  /** 画面上挪这么多像素，在朝着相机的平面里是多少毫米 */
  span(dx: number, dy: number): Vec3 {
    const { x, y } = basis(this.view.az, this.view.el);
    return x.multiplyScalar(dx * this.view.mmPerPx).addScaledVector(y, -dy * this.view.mmPerPx).toArray();
  }
  /** 只挪一个件，别的不动：拖的时候每一帧都走这里 */
  setPose(name: string, pose: Pose) {
    for (const n of this.nodes.values()) {
      if (n.part.name !== name) continue;
      n.part = { ...n.part, pose };
      // 挪远了，相机看得到的深浅也要跟着放大
      this.bounds.union(n.g.geom.boundingBox!.clone().applyMatrix4(poseMatrix(pose)));
    }
    this.place();
    this.render();
  }

  /** 一起挪：播放时每一帧都走这里 */
  setPoses(at: (name: string) => Pose) {
    for (const n of this.nodes.values()) {
      const pose = at(n.part.name);
      if (n.part.pose === pose) continue;
      n.part = { ...n.part, pose };
      this.bounds.union(n.g.geom.boundingBox!.clone().applyMatrix4(poseMatrix(pose)));
    }
    this.place();
    this.render();
  }

  /** 从相机看过去，这个点前面有没有别的东西。on：点在哪个件上，剖面不切的件没有「切掉的那半」。落在被切掉、只剩淡影子的那半里也算：牌子照样在，引线画成虚线 */
  occluded(p: Vec3, on?: string): boolean {
    const whole = !!on && [...this.nodes.values()].some((n) => n.part.name === on && n.part.whole);
    if (this.plane && !whole && this.plane.distanceToPoint(new THREE.Vector3(...p)) < -0.05) return true;
    const { z } = basis(this.view.az, this.view.el);
    const o = new THREE.Vector3(...p).addScaledVector(z, 0.3);
    const ray = new THREE.Raycaster(o, z, 0, 1e4);
    for (const n of this.nodes.values()) {
      if (!n.group.visible) continue;
      n.group.updateMatrixWorld();
      const box = boxOf(n);
      if (!ray.ray.intersectsBox(box) && !box.containsPoint(o)) continue;
      const probe = new THREE.Mesh(n.g.geom, DOUBLE);
      probe.matrixWorld.copy(n.group.matrixWorld);
      if (ray.intersectObject(probe, false).some((h) => !this.plane || n.part.whole || this.plane.distanceToPoint(h.point) > 0.01)) return true;
    }
    return false;
  }

  /** 零件在画面上占的左右边界，标注牌排在它外面 */
  extent(): { left: number; right: number } {
    let left = Infinity;
    let right = -Infinity;
    const c = new THREE.Vector3();
    for (const n of this.nodes.values()) {
      const b = n.g.geom.boundingBox!;
      for (let i = 0; i < 8; i++) {
        c.set(i & 1 ? b.max.x : b.min.x, i & 2 ? b.max.y : b.min.y, i & 4 ? b.max.z : b.min.z).applyMatrix4(n.group.matrix);
        if (this.plane && !n.part.whole) this.plane.distanceToPoint(c) < 0 && this.plane.projectPoint(c.clone(), c);
        const x = ((c.project(this.camera).x + 1) / 2) * this.W;
        left = Math.min(left, x);
        right = Math.max(right, x);
      }
    }
    return { left, right };
  }

  get size() {
    return { w: this.W, h: this.H };
  }
  get region() {
    return this.insets;
  }

  dispose() {
    this.dead = true;
    cancelAnimationFrame(this.raf);
    this.ro.disconnect();
    this.detach();
    for (const n of this.nodes.values()) this.dropNode(n);
    this.nodes.clear();
    this.renderer.dispose();
    this.renderer.forceContextLoss();
    this.canvas.remove();
  }
}
const poseMatrix = (p?: Pose) => (p ? new THREE.Matrix4().set(...p, 0, 0, 0, 1) : new THREE.Matrix4());
const boxOf = (n: Node) => n.g.geom.boundingBox!.clone().applyMatrix4(n.group.matrix);
const DOUBLE = new THREE.MeshBasicMaterial({ side: THREE.DoubleSide });
