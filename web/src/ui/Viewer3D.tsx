import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import type { SceneSpec } from '../model/scene';
import type { Vec3 } from '../model/types';
import type { PartGeometry } from '../three/loader';
import { type Insets, type View, Viewer, basis } from '../three/viewer';
import { LabelLayer } from './LabelLayer';
import { SectionImage } from './SectionImage';
import './viewer.css';

export interface Viewer3DProps {
  scene: SceneSpec;
  /** 怎么拿到一个零件的网格，由外面给 */
  loadMesh: (file: string) => Promise<PartGeometry>;
  section: boolean;
  /** 切面沿法线挪多少毫米 */
  cutAt?: number;
  explode?: boolean;
  insets?: Insets;
  /** 播放：'play' 播这个动作的装入，'pause' 停在半路，null 是装好的样子 */
  playback?: 'play' | 'pause' | null;
  onPlayed?: () => void;
  /** 人动了 3D */
  onTouch?: () => void;
  /** 变了就把镜头转回标准角度（展开另一条问题、换动作时） */
  viewKey?: string;
  /** 窄的地方装不下全部零件，镜头对准标注点放大几倍 */
  closeUp?: number;
  /** 镜头由别的画面带着走，自己不取景 */
  still?: boolean;
  /** 3D 起不来时显示的剖面图 */
  fallback?: string;
  /** 对着读屏说这张图是什么 */
  label: string;
  onReady?: (v: Viewer) => void;
}

const AZ = -62;
const EL = 16;
const NONE: Insets = { top: 0, right: 0, bottom: 0, left: 0 };

/** 过轴线、最朝着相机的那个切面方向。先在坐标轴里挑，斜着的轴挑不到，就用视线去掉沿轴的那一份 */
export function cutNormal(dir: Vec3, az = AZ, el = EL): Vec3 {
  const eye = basis(az, el).z;
  const all: Vec3[] = [[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]];
  const score = (n: Vec3) => n[0] * eye.x + n[1] * eye.y + n[2] * eye.z;
  return all
    .filter((n) => Math.abs(n[0] * dir[0] + n[1] * dir[1] + n[2] * dir[2]) < 1e-3 * Math.hypot(...dir))
    .sort((a, b) => score(b) - score(a))[0] ?? across(dir, [eye.x, eye.y, eye.z]);
}
function across(dir: Vec3, eye: Vec3): Vec3 {
  const len = Math.hypot(...dir);
  const u = dir.map((x) => x / len);
  const strip = (v: Vec3) => {
    const along = v[0] * u[0] + v[1] * u[1] + v[2] * u[2];
    return v.map((x, i) => x - along * u[i]) as Vec3;
  };
  let n = strip(eye);
  // 正好顺着轴看过去，哪边都一样
  if (Math.hypot(...n) < 1e-3) n = strip([1, 0, 0]);
  const m = Math.hypot(...n);
  return n.map((x) => x / m) as Vec3;
}

export function Viewer3D(props: Viewer3DProps) {
  const { scene, loadMesh, section, cutAt = 0, explode = false, insets = NONE, playback = null, viewKey = '', closeUp = 1, still = false } = props;
  const host = useRef<HTMLDivElement>(null);
  const [viewer, setViewer] = useState<Viewer | null>(null);
  const [state, setState] = useState<'loading' | 'ready' | 'failed'>('loading');
  // 显存被系统收走后，没还回来之前换动作也不能把空画布放出来
  const [lost, setLost] = useState(false);
  const cb = useRef(props);
  cb.current = props;

  // 画布多大；人转过镜头以后，大小变了也不抢回来
  const [size, setSize] = useState('');
  const touched = useRef(false);

  useEffect(() => {
    let v: Viewer;
    try {
      v = new Viewer(host.current!);
    } catch {
      setState('failed');
      return;
    }
    v.onUserInput = () => {
      touched.current = true;
      cb.current.onTouch?.();
    };
    v.onLost = () => setLost(true);
    v.onRestored = () => setLost(false);
    v.onResize = () => setSize(`${v.size.w}x${v.size.h}`);
    setSize(`${v.size.w}x${v.size.h}`);
    setViewer(v);
    cb.current.onReady?.(v);
    return () => {
      setViewer(null);
      v.dispose();
    };
  }, []);

  useLayoutEffect(() => {
    viewer?.canvas.setAttribute('aria-label', props.label);
  }, [viewer, props.label]);

  useEffect(() => viewer?.setInsets(insets), [viewer, insets.top, insets.right, insets.bottom, insets.left]);

  // 换动作、换版本：零件对象留着，只改显隐、位置、颜色
  const parts = scene.parts;
  const [shown, setShown] = useState<typeof parts | null>(null);
  // 新零件还在下载时，画面上仍是旧的：标注、切面、镜头都等它到了再换，不拿新的标注指着旧的零件
  const loaded = shown === parts;
  useEffect(() => {
    if (!viewer || !parts.length) return;
    let live = true;
    Promise.all(parts.map(async (part) => ({ part, g: await loadMesh(part.mesh) })))
      .then((list) => {
        if (!live) return;
        viewer.setParts(list);
        setShown(parts);
        setState('ready');
      })
      .catch(() => live && setState('failed'));
    return () => {
      live = false;
    };
  }, [viewer, parts, loadMesh]);

  const axis = scene.axis;
  useEffect(() => {
    if (!viewer || !loaded) return;
    if (!section || !axis) return viewer.setSection(null);
    const normal = cutNormal(axis.dir);
    viewer.setSection({ point: axis.point.map((p, i) => p + normal[i] * cutAt) as Vec3, normal });
  }, [viewer, loaded, section, cutAt, axis]);

  useEffect(() => viewer?.setExplode(explode ? 1 : 0), [viewer, explode]);

  // 镜头：第一次直接就位，之后转过去
  const playing = playback !== null;
  const flown = useRef<unknown[] | null>(null);
  const sizeAt = useRef('');
  const insetKey = `${insets.top},${insets.right},${insets.bottom},${insets.left}`;
  useEffect(() => {
    if (!viewer || !loaded || still) return;
    // 只换零件（同一个角度切换两版）时镜头不动
    const key = [viewer, viewKey, explode, insetKey, closeUp, playing && parts];
    const was = flown.current;
    const moved = !was || was.length !== key.length || key.some((x, i) => x !== was[i]);
    if (!moved && (sizeAt.current === size || touched.current)) return;
    const go = (ms: number) => {
      const l = scene.labels[0];
      const focus = closeUp > 1 && l ? { at: l.to ? (l.at.map((p, i) => (p + l.to![i]) / 2) as Vec3) : l.at, zoom: closeUp } : undefined;
      const view: View = viewer.fitView(AZ, EL, { focus, route: playing });
      viewer.flyTo(view, ms);
    };
    go(moved && was?.[0] === viewer ? 420 : 0);
    flown.current = key;
    sizeAt.current = size;
    touched.current = false;
  }, [viewer, loaded, size, viewKey, explode, insetKey, closeUp, still, playing && parts]);

  useEffect(() => {
    // 换了动作、新零件还没到：旧的停住，不能把旧动作播完当成新动作播完
    if (viewer && !loaded) return viewer.pause();
    if (!viewer) return;
    if (playback === 'play') viewer.play(scene.parts.some((p) => p.isNew && p.from) ? 1800 : 700, () => cb.current.onPlayed?.());
    else if (playback === 'pause') viewer.pause();
    else viewer.settle();
  }, [viewer, playback, loaded, shown]);

  const [noImage, setNoImage] = useState<string | undefined>();
  const image = props.fallback === noImage ? undefined : props.fallback;
  const noModel = !parts.length;
  const bad = lost || state === 'failed';
  return (
    <div className="viewer">
      <div className="viewer-host" ref={host} hidden={bad || noModel} />
      {viewer && loaded && !bad && !explode && !noModel && playback === null && <LabelLayer viewer={viewer} labels={scene.labels} />}
      {(bad || !loaded || noModel) && (
        <div className={!bad && state === 'ready' ? 'viewer-note late' : 'viewer-note'} style={{ top: insets.top, right: insets.right, bottom: insets.bottom, left: insets.left }}>
          {noModel ? null : !bad ? (
            <p className="muted">正在取模型…</p>
          ) : (
            <figure>
              {image && <SectionImage src={image} alt={`${props.label}（剖面图）`} onHide={() => setNoImage(image)} />}
              <figcaption className="muted">3D 没能显示，{image ? '先看引擎画的剖面图。' : '文字结论不受影响。'}</figcaption>
            </figure>
          )}
        </div>
      )}
    </div>
  );
}
