import { useEffect, useState } from 'react';
import { Bench } from './pages/Bench';
import { type Sample, loadSamples } from './pages/source';
import { FAIL_TEXT, useModel } from './pages/useModel';
import { homePath, reportPath, useRoute } from './route';

export function App() {
  const route = useRoute();
  const [samples, setSamples] = useState<Sample[]>([]);
  const [offline, setOffline] = useState(false);
  useEffect(() => {
    loadSamples().then(setSamples, () => setOffline(true));
  }, []);
  if (route.page === 'report') return <Report key={route.id} id={route.id} issue={route.issue} samples={samples} />;
  if (route.page === 'home') {
    if (offline) return <p className="pad">{FAIL_TEXT.offline}</p>;
    return (
      <ul>
        {samples.map((s) => (
          <li key={s.id}>
            <a href={reportPath(s.id)}>{s.name}</a>
          </li>
        ))}
      </ul>
    );
  }
  return <p>{route.page === 'compare' ? '对比还没做好。' : FAIL_TEXT.bad_link}</p>;
}

function Report({ id, issue, samples }: { id: string; issue: string | null; samples: Sample[] }) {
  const got = useModel(id);
  if (got.state === 'loading') return <p className="pad muted">正在取报告…</p>;
  if (got.state === 'failed') {
    return (
      <p className="pad">
        {FAIL_TEXT[got.why]} <a href={homePath()}>回入口</a>
      </p>
    );
  }
  if (!got.model.issues.length) {
    return (
      <main className="pad">
        <p>这份报告里没有检查结果。</p>
        {got.model.problems.map((p) => <p key={p.part}>{p.text}</p>)}
      </main>
    );
  }
  return <Bench model={got.model} issueId={issue} samples={samples} />;
}
