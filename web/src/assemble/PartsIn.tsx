// 放零件进来的地方：开头一整块，拼的时候在零件清单底下一行。
import { type ReactNode, useEffect, useRef, useState } from 'react';
import { saveAs } from '../ui/saveAs';
import { StatusMark } from '../ui/StatusMark';
import { Busy } from './CheckCard';
import { setupPath } from '../route';
import { benchFile, clearBench, savable } from './saved';
import { ServiceError, keyNow, portMoved } from './service';
import { type Coming, type Parts, filesOf } from './useParts';

const SAY: Record<Exclude<Coming['at'], 'bad'>, string> = { sending: '正在传', queued: '排着队', running: '正在读', ready: '读好了，等别的' };

function Pick({ up, className, children }: { up: Parts; className: string; children: ReactNode }) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <>
      <button className={className} onClick={() => input.current!.click()}>{children}</button>
      <input ref={input} type="file" multiple accept=".step,.stp,.json,.zip" hidden aria-label="选 STEP 文件" onChange={(e) => { up.add([...e.target.files!]); e.target.value = ''; }} />
    </>
  );
}

/** 传到哪了、哪几个用不了、为什么 */
function ComingList({ up }: { up: Parts }) {
  const { swap } = up;
  return <>
    {swap && <div role="group" aria-label="换掉台上的"><p className="small">打开「{swap.name}」会换掉台上现在的</p><p className="as-row"><button className="btn" onClick={swap.yes}>换掉</button><button className="btn" onClick={swap.no}>不换</button></p></div>}
    {up.coming.length > 0 && <ul className="as-coming small">
      {up.coming.map((c) => (
        <li key={c.key}>
          {c.at === 'bad' ? <StatusMark mark={c.left ? 'unchecked' : 'fail'} size={14} /> : <Busy size={14} />}
          <span><b>{c.name}</b>　{c.at === 'bad' ? (c.left ? c.why : `用不了：${c.why}`) : SAY[c.at]}</span>
          {c.at === 'bad' && <button className="link" onClick={() => up.dismiss(c.key)}>知道了</button>}
        </li>
      ))}
    </ul>}
  </>;
}

/** 平常的端口被占了，这次换了一个 */
function useMoved(): boolean {
  const [moved, set] = useState(false);
  useEffect(() => { if (keyNow() !== null) void portMoved().then(set); }, []);
  return moved;
}
/** 台面连同零件存成一个文件，换台电脑也打得开 */
function SaveBench() {
  const [at, set] = useState<'' | 'busy' | 'gone' | 'bad'>('');
  const moved = useMoved();
  const save = async () => {
    set('busy');
    try {
      saveAs(await benchFile(), '台面.zip');
      set('');
    } catch (e) {
      set(e instanceof ServiceError && e.kind !== 'refused' ? 'gone' : 'bad');
    }
  };
  return <>
    <button className="link small" disabled={at === 'busy'} onClick={() => void save()}>存成文件</button>
    {moved && <span className="small">这次换了端口，下次打开找不到这张台面，走以前先存</span>}
    {(at === 'gone' || at === 'bad') && <span className="small bad-text" role="alert">没存成：{at === 'gone' ? '连不上这台电脑上的检查程序' : '有零件文件找不到了，要重新放进来'}</span>}
  </>;
}

/** 整页都能接：拖到哪都算，不会让浏览器把文件打开 */
export function useDrop(up: Pick<Parts, 'add' | 'none'> | null): boolean {
  const [over, setOver] = useState(false);
  const now = useRef(up);
  now.current = up;
  const on = up !== null;
  useEffect(() => {
    if (!on) return;
    const files = (e: DragEvent) => !!e.dataTransfer?.types.includes('Files');
    const hover = (e: DragEvent) => {
      if (!files(e)) return;
      e.preventDefault();
      setOver(true);
    };
    const leave = (e: DragEvent) => !e.relatedTarget && setOver(false);
    const drop = (e: DragEvent) => {
      if (!files(e)) return;
      e.preventDefault();
      setOver(false);
      void filesOf(e.dataTransfer!).then((f) => (f.length ? now.current?.add(f) : now.current?.none()), () => now.current?.none());
    };
    addEventListener('dragover', hover);
    addEventListener('dragleave', leave);
    addEventListener('drop', drop);
    return () => {
      removeEventListener('dragover', hover);
      removeEventListener('dragleave', leave);
      removeEventListener('drop', drop);
    };
  }, [on]);
  return over;
}

export function Start({ up, over, say = '把要装在一起的零件放进来', note = '先放一两步要用的几个就行，拼的时候还能再加。', other }: { up: Parts; over: boolean; say?: string; note?: string; other?: ReactNode }) {
  const moved = useMoved();
  return (
    <main className="as-start">
      <h1>{say}</h1>
      <div className={over ? 'as-drop over' : 'as-drop'}>
        <p>{over ? '松手就放进来' : '把 STEP 文件或文件夹拖到这一页'}</p>
        <Pick up={up} className="btn solid">选文件</Pick>
        <p className="small muted">文件只留在这台电脑上。{note}</p>
      </div>
      {moved && <p className="small" role="status">平常的端口被占了，这次换了一个：上次的台面不在这里，要从存的文件打开。把占着它的关掉，重开检查程序就回来了。</p>}
      <ComingList up={up} />
      {/* 正在读的时候不给换成样例：读好了要混在一起 */}
      {!up.coming.some((c) => c.at !== 'bad') && (other ?? <p className="muted">手边没有零件？<button className="link" onClick={up.addSamples}>用样例零件试试</button></p>)}
      {up.failed && <p role="alert">样例零件取不到，再点一次试试。</p>}
    </main>
  );
}

/** 网站上，零件清单底下：自己的零件放不进来，直说要装什么。asked：人已经拖了文件进来 */
export function OwnNeeds({ up, asked, onLibrary }: { up: Parts; asked: boolean; onLibrary: () => void }) {
  return (
    <div className="as-more">
      <ComingList up={up} />
      <button className="btn" onClick={onLibrary}>标准件…</button>
      <p className="small" role={asked ? 'alert' : undefined}>{asked && <b>没有放进来。</b>}拼自己的零件，要先在自己电脑上装检查程序。零件不用上传，只留在你的电脑上。</p>
      <a className="btn" href={setupPath()} target="_blank" rel="noreferrer">怎么装</a>
    </div>
  );
}

/** 零件清单底下 */
export function AddMore({ up, onLibrary }: { up: Parts; onLibrary?: () => void }) {
  const [asked, ask] = useState(false);
  return (
    <div className="as-more">
      <ComingList up={up} />
      <Pick up={up} className="btn">再加零件…</Pick>
      {onLibrary && <button className="btn" onClick={onLibrary}>标准件…</button>}
      {asked ? (
        <div role="group" aria-label="清空台面"><p className="small">台上的零件、步骤和关节都不要了？</p><p className="as-row"><button className="btn" onClick={clearBench}>清空</button><button className="btn" onClick={() => ask(false)}>算了</button></p></div>
      ) : <p className="as-row">{savable() && <SaveBench />}<button className="link small" onClick={() => ask(true)}>清空台面</button></p>}
    </div>
  );
}
