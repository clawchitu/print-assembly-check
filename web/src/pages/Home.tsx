import { type FormEvent, useEffect, useMemo, useState } from 'react';
import { type Model, buildModel, firstIssue } from '../model/model';
import { hasOverview } from '../model/overview';
import { buildScene, wholeScene } from '../model/scene';
import { headline, tally } from '../model/verdict';
import { assemblePath, comparePath, go, movePath, parseRoute, reportPath } from '../route';
import { Coverage, Fixing, OtherSteps, Tallies, Whole } from '../ui/Verdict';
import { Icon } from '../ui/icons';
import { type Recent, dropRecent, readRecent } from './recent';
import { Stage3D } from './Stage3D';
import { type Sample, loadBundle } from './source';
import { useWide } from './useLayout';
import { FAIL_TEXT } from './useModel';
import './home.css';

/**
 * 引擎认编号的写法：r- 可以不写，也可以只写前 8 位以上。
 * 网站上有哪些报告没有总表（只能按编号打开的不该被列出来），所以短的只在样例和最近打开过的里找，正好一份才算。
 */
function wholeId(id: string, known: string[]): string | null {
  const part = /^(?:r-)?([0-9a-f]{8,16})$/i.exec(id)?.[1].toLowerCase();
  if (part?.length === 16) return `r-${part}`;
  const hits = part ? [...new Set(known)].filter((k) => k.startsWith(`r-${part}`)) : [];
  return hits.length === 1 ? hits[0] : null;
}

/** 粘进来的可以是编号，也可以是整条链接。known：这里知道的编号 */
export function idFrom(text: string, known: string[] = []): string | null {
  const t = text.trim();
  const at = t.lastIndexOf('/r/');
  const r = parseRoute(`${import.meta.env.BASE_URL}r/${(at < 0 ? t : t.slice(at + 3)).split(/[?#]/)[0]}`);
  if (r.page === 'report') {
    const id = wholeId(r.id, known);
    return id && reportPath(id);
  }
  if (r.page !== 'compare') return null;
  const [left, right] = [wholeId(r.left, known), wholeId(r.right, known)];
  return left && right && comparePath(left, right);
}

export function Home({ samples, offline }: { samples: Sample[]; offline: boolean }) {
  const models = useModels(samples);
  const [picked, setPicked] = useState<string[]>([]);
  const [look, setLook] = useState<string | null>(null);
  const [text, setText] = useState('');
  const [wrong, setWrong] = useState(false);
  const [recent, setRecent] = useState<Recent[]>(readRecent);
  const wide = useWide();

  const open = (e: FormEvent) => {
    e.preventDefault();
    const path = idFrom(text, [...samples, ...recent].map((x) => x.id));
    if (path) go(path);
    else setWrong(true);
  };
  // 第三个勾上时，换掉最早勾的
  const pick = (id: string) => setPicked((o) => (o.includes(id) ? o.filter((x) => x !== id) : [...o, id].slice(-2)));
  const order = samples.filter((s) => picked.includes(s.id));
  // 整条手臂和单独一步不是同一套东西，对比出来全是「另一版没有这一条」
  const subjects = order.map((s) => models.get(s.id)?.bundle.report.package.name);
  const apart = !!subjects[0] && !!subjects[1] && subjects[0] !== subjects[1];
  const others = recent.filter((r) => !samples.some((s) => s.id === r.id));
  const shown = models.get(look ?? samples[0]?.id ?? '');

  return (
    <main className="home-page">
      <div className="home-main">
        <h1>装配台</h1>
        <p className="muted">看一套零件装不装得上，哪里会卡住。</p>

        <section className="card to-assemble">
          <div>
            <h2>拼一遍样例</h2>
            <p className="muted">把一个夹爪的零件一步一步拼起来，看每一步装不装得上。</p>
            {!wide && <p className="small">拼装要在电脑上打开这个网页。</p>}
          </div>
          {wide && <a className="btn accent" href={assemblePath()} onClick={(e) => { if (e.metaKey || e.ctrlKey) return; e.preventDefault(); go(assemblePath()); }}>开始拼</a>}
        </section>

        <section className="card to-assemble">
          <div>
            <h2>看手臂动起来</h2>
            <p className="muted">放一段动作，看哪一刻会碰上。</p>
          </div>
          <a className="btn" href={movePath()} onClick={(e) => { if (e.metaKey || e.ctrlKey) return; e.preventDefault(); go(movePath()); }}>看</a>
        </section>

        <form className="card open-by-id" onSubmit={open}>
          <label htmlFor="report-id"><b>按编号打开检查报告</b></label>
          <p className="small muted">AI 查完会给一个报告编号。粘编号或者整条链接都行。</p>
          <div className="open-row">
            <input id="report-id" value={text} onChange={(e) => { setText(e.target.value); setWrong(false); }} aria-invalid={wrong} aria-describedby="id-wrong" autoComplete="off" autoCapitalize="off" spellCheck={false} placeholder="报告编号" />
            <button className="btn accent" disabled={!text.trim()}>打开</button>
          </div>
          <p id="id-wrong" className="small bad-text" role="alert">{wrong && offline && '样例没取到，短编号没处找。写完整的编号，或者刷新页面再试。'}{wrong && !offline && '没认出这个编号。完整的是 r- 加 16 位（0–9、a–f）。只写前 8 位以上时，只在样例和最近打开过的里找；没有，或者对上不止一份，就要写完整的。'}</p>
        </form>

        <h2>现成的样例</h2>
        {offline && <p>{FAIL_TEXT.offline}</p>}
        <ul className="versions">
          {samples.map((s) => (
            <li key={s.id} className={shown?.id === s.id && wide ? 'version on' : 'version'} onPointerEnter={(e) => e.pointerType === 'mouse' && setLook(s.id)} onFocus={() => setLook(s.id)}>
              <a href={reportPath(s.id)} onClick={(e) => { if (e.metaKey || e.ctrlKey) return; e.preventDefault(); go(reportPath(s.id)); }}>
                <VersionCard sample={s} model={models.get(s.id)} />
              </a>
              <label className="pick">
                <input type="checkbox" checked={picked.includes(s.id)} onChange={() => pick(s.id)} aria-label={`对比 ${s.name}`} />
                对比
              </label>
            </li>
          ))}
        </ul>
        {samples.length > 1 && (
          <div className="pick-bar">
            <span className="muted">{apart ? `「${order[0].name}」和「${order[1].name}」查的不是同一套东西，不能对比。` : order.length ? `已选 ${order.length} 版：${order.map((s) => s.name).join('、')}` : '勾同一套的两版可以对比。'}</span>
            <button className="btn solid" disabled={order.length < 2 || apart} onClick={() => go(comparePath(order[0].id, order[1].id))}>
              <Icon name="compare" />对比这两版
            </button>
          </div>
        )}

        {others.length > 0 && (
          <>
            <h2>最近打开过的</h2>
            <ul className="recent">
              {others.map((r) => (
                <li key={r.id}>
                  <a href={reportPath(r.id)} onClick={(e) => { if (e.metaKey || e.ctrlKey) return; e.preventDefault(); go(reportPath(r.id)); }}>{r.name}　<span className="muted">{r.version}</span></a>
                  <button className="icon-btn" aria-label={`从最近里去掉 ${r.name} ${r.version}`} onClick={() => { dropRecent(r.id); setRecent(readRecent()); }}><Icon name="close" /></button>
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
      {wide && shown && <Preview model={shown} />}
    </main>
  );
}

function VersionCard({ sample, model }: { sample: Sample; model?: Model | null }) {
  const step = model && firstIssue(model)?.step;
  return (
    <>
      <p><b>{model?.name ?? (model === null ? '现在取不到，点开再试' : '正在取…')}</b>　<span className="muted">{sample.name}{sample.note && `：${sample.note}`}</span></p>
      <Fixing text={sample.fixing ?? ''} size={16} />
      {model && hasOverview(model) && <div className="version-whole"><Whole model={model} size={16} /></div>}
      {model && !hasOverview(model) && step != null && (
        <>
          <p><b>第 {step} 步　{headline(model, step)}</b></p>
          <Tallies list={tally(model, step)} size={16} />
          <div className="muted"><OtherSteps model={model} step={step} size={16} /><Coverage model={model} step={step} size={16} /></div>
        </>
      )}
    </>
  );
}

function Preview({ model }: { model: Model }) {
  const step = firstIssue(model)?.step ?? 0;
  const whole = hasOverview(model);
  // 查了整套的画整套，只查了一步的画这一步装完的样子
  const scene = useMemo(() => {
    if (whole) return wholeScene(model);
    const last = model.actions.filter((a) => a.step === step).at(-1)?.n ?? 1;
    return { ...buildScene(model, step, last, null), labels: [] };
  }, [model, step, whole]);
  if (!scene.parts.length) return null;
  const stuck = scene.parts.some((p) => p.offset.some(Boolean));
  return (
    <figure className="home-preview">
      <div>
        <Stage3D scene={scene} section={false} insets={{ top: 24, right: 24, bottom: 24, left: 24 }} viewKey={`home ${model.bundle.report.package.name}`} wide label={`${model.name} ${model.version} ${whole ? '整套' : `第 ${step} 步`}的 3D 画面`} />
      </div>
      <figcaption className="muted">{model.version}　{whole ? '整套装完的样子' : `第 ${step} 步${stuck ? '，销停在被挡住的地方' : '装完的样子'}`}</figcaption>
    </figure>
  );
}

function useModels(samples: Sample[]): Map<string, Model | null> {
  // null：取失败了
  const [map, set] = useState(new Map<string, Model | null>());
  useEffect(() => {
    let live = true;
    for (const s of samples) {
      loadBundle(s.id).then((b) => live && set((o) => new Map(o).set(s.id, buildModel(b))), () => live && set((o) => new Map(o).set(s.id, null)));
    }
    return () => {
      live = false;
    };
  }, [samples]);
  return map;
}
