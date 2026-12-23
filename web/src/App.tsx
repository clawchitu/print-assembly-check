import { Suspense, lazy, useEffect, useMemo, useState } from 'react';
import { Bench } from './pages/Bench';
import { Compare, OnlyOne } from './pages/Compare';
import { Home } from './pages/Home';
import { Notice } from './pages/Notice';
import { ForAi } from './pages/ForAi';
import { Setup } from './pages/Setup';
import { addRecent, readRecent } from './pages/recent';
import { type Sample, loadSamples } from './pages/source';
import { FAIL_TEXT, useCompare, useModel } from './pages/useModel';
import type { Issue, Model } from './model/model';
import { reportPath, useRoute } from './route';
import { startSaving } from './assemble/saved';
import { keyNow } from './assemble/service';
import { CopyForAi } from './ui/CopyForAi';

// 看报告的人用不到，单独一包，不让他们下载
const Assemble = lazy(() => import('./pages/Assemble').then((m) => ({ default: m.Assemble })));
const Move = lazy(() => import('./pages/Move').then((m) => ({ default: m.Move })));
const linkTo = (m: Model, i: Issue) => new URL(reportPath(m.id, i.id), location.href).href;
const footer = (m: Model, i: Issue) => <CopyForAi model={m} issue={i} link={linkTo(m, i)} />;

export function App() {
  const route = useRoute();
  const [samples, setSamples] = useState<Sample[]>([]);
  const [offline, setOffline] = useState(false);
  useEffect(() => {
    loadSamples().then(setSamples, () => setOffline(true));
  }, []);
  useEffect(() => (keyNow() !== null ? startSaving() : undefined), []);
  const listed = useMemo(() => samples.filter((s) => !s.fixing), [samples]);
  if (route.page === 'report') return <Report key={route.id} id={route.id} issue={route.issue} samples={samples} />;
  if (route.page === 'compare') return <Pair key={`${route.left}..${route.right}`} left={route.left} right={route.right} issue={route.issue} />;
  // 资料还在更正的先不列出来
  if (route.page === 'home') return <Home samples={listed} offline={offline} />;
  if (route.page === 'assemble') return <Suspense fallback={<p className="pad muted" role="status">正在打开…</p>}><Assemble /></Suspense>;
  if (route.page === 'move') return <Suspense fallback={<p className="pad muted" role="status">正在打开…</p>}><Move /></Suspense>;
  if (route.page === 'setup') return <Setup />;
  if (route.page === 'ai') return <ForAi />;
  return <Notice title="打不开">{FAIL_TEXT.bad_link}</Notice>;
}

const Loading = () => <p className="pad muted" role="status">正在取报告…</p>;

function Failed({ id, why, which = '这份报告' }: { id: string; why: keyof typeof FAIL_TEXT; which?: string }) {
  const seen = readRecent().find((r) => r.id === id);
  return (
    <Notice title={`${which}打不开`}>
      <p>{FAIL_TEXT[why]}</p>
      <p className="muted">编号：{id}{seen && `（这台机器上打开过：${seen.name} ${seen.version}）`}</p>
    </Notice>
  );
}

function Report({ id, issue, samples }: { id: string; issue: string | null; samples: Sample[] }) {
  const got = useModel(id);
  const model = got.state === 'ready' ? got.model : null;
  useEffect(() => {
    document.title = model ? `${model.name} ${model.version}｜装配台` : '装配台';
    if (model) addRecent({ id: model.id, name: model.name, version: model.version });
    return () => {
      document.title = '装配台';
    };
  }, [model]);
  const foot = useMemo(() => (model ? (i: Issue) => footer(model, i) : undefined), [model]);
  if (got.state === 'loading') return <Loading />;
  if (got.state === 'failed') return <Failed id={id} why={got.why} />;
  if (!got.model.issues.length) {
    return (
      <Notice title="这份报告里没有检查结果">
        {got.model.problems.map((p) => <p key={p.part}>{p.text}</p>)}
      </Notice>
    );
  }
  return <Bench model={got.model} issueId={issue} samples={samples} issueFooter={foot} />;
}

function Pair({ left, right, issue }: { left: string; right: string; issue: string | null }) {
  const [a, b, c] = [useModel(left), useModel(right), useCompare(left, right)];
  if (a.state === 'failed') return <Failed id={left} why={a.why} which="左边这份报告" />;
  if (b.state === 'failed') return <Failed id={right} why={b.why} which="右边这份报告" />;
  if (a.state === 'loading' || b.state === 'loading' || c.state === 'loading') return <Loading />;
  if (c.state === 'failed') return <Notice title="对比打不开"><p>{FAIL_TEXT[c.why].replaceAll('报告', '对比')}</p><OnlyOne left={a.model} right={b.model} /></Notice>;
  return <Compare compare={c.compare} left={a.model} right={b.model} issueId={issue} issueFooter={footer} />;
}
