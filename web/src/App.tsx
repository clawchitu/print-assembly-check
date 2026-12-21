import { useEffect, useState } from 'react';
import { type Model, buildModel, issuesOf } from './model/model';
import { loadBundle, loadSamples } from './pages/source';
import { IssueList } from './ui/IssueList';
import { Verdict } from './ui/Verdict';

/** 静态版：读第一份样例。3D 和步骤轨在后面的 PR。 */
export function App() {
  const [model, setModel] = useState<Model | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);
  useEffect(() => {
    loadSamples()
      .then((s) => loadBundle(s[0].id))
      .then((b) => {
        const m = buildModel(b);
        setModel(m);
        setOpenId(issuesOf(m, 14)[0]?.id ?? null);
      });
  }, []);
  if (!model) return null;
  return (
    <main style={{ maxWidth: 420, margin: '24px auto' }}>
      <Verdict model={model} step={14} />
      <IssueList model={model} step={14} openId={openId} onOpen={(i) => setOpenId(i?.id ?? null)} />
    </main>
  );
}
