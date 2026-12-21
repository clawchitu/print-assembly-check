import { useEffect, useState } from 'react';
import { loadSamples } from './pages/source';
import { FAIL_TEXT, useModel } from './pages/useModel';
import { reportPath, useRoute } from './route';
import { IssueList } from './ui/IssueList';
import { Verdict } from './ui/Verdict';

/** 静态版：按地址里的编号读报告。入口页、对比、3D 和步骤轨在后面的 PR。 */
export function App() {
  const route = useRoute();
  if (route.page === 'report') return <Report key={route.id} id={route.id} />;
  if (route.page === 'home') return <Samples />;
  return <p>{route.page === 'compare' ? '对比还没做好。' : FAIL_TEXT.bad_link}</p>;
}

function Samples() {
  const [list, setList] = useState<{ id: string; name: string }[]>([]);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    loadSamples().then(setList, () => setFailed(true));
  }, []);
  if (failed) return <p>{FAIL_TEXT.offline}</p>;
  return (
    <ul>
      {list.map((s) => (
        <li key={s.id}>
          <a href={reportPath(s.id)}>{s.name}</a>
        </li>
      ))}
    </ul>
  );
}

function Report({ id }: { id: string }) {
  const got = useModel(id);
  const [openId, setOpenId] = useState<string | null>(null);
  if (got.state === 'loading') return <p>正在取报告…</p>;
  if (got.state === 'failed') return <p>{FAIL_TEXT[got.why]}</p>;
  const { model } = got;
  if (!model.issues.length) {
    return (
      <main>
        <p>这份报告里没有检查结果。</p>
        {model.problems.map((p) => <p key={p.part}>{p.text}</p>)}
      </main>
    );
  }
  return (
    <main style={{ maxWidth: 420, margin: '24px auto' }}>
      {/* 查过的步骤都列出来，不挑一步 */}
      {model.steps.filter((s) => s.checked).map((s) => (
        <section key={s.n}>
          <Verdict model={model} step={s.n} />
          <IssueList model={model} step={s.n} openId={openId} onOpen={(i) => setOpenId(i?.id ?? null)} />
        </section>
      ))}
    </main>
  );
}
