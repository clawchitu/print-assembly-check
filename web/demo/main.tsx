// 三个以后要给聊天卡片复用的组件，只喂一份真报告，放在 320、380、760 宽的框里看。只在 npm run dev 里有，不进打包。
import { useMemo, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { type Model, buildModel, firstIssue } from '../src/model/model';
import { buildScene } from '../src/model/scene';
import type { Bundle } from '../src/model/types';
import { loadPart } from '../src/three/loader';
import { IssueCard } from '../src/ui/IssueCard';
import { Verdict } from '../src/ui/Verdict';
import { Viewer3D } from '../src/ui/Viewer3D';
import '../src/styles/tokens.css';
import '../src/styles/base.css';

const get = async (f: string) => (await fetch(`/reports/${f}`)).json();
const loadMesh = (f: string) => loadPart(`/meshes/${f}`);

function Card({ model, width }: { model: Model; width: number }) {
  const issue = model.issues.find((i) => i.check === 'removal') ?? firstIssue(model)!;
  const [open, setOpen] = useState(true);
  const scene = useMemo(() => buildScene(model, issue.step, issue.action || 1, issue), [model, issue]);
  return (
    <section className="card" style={{ width, overflow: 'hidden' }} data-width={width}>
      <div style={{ padding: 16 }}><Verdict model={model} step={issue.step} /></div>
      <div style={{ position: 'relative', height: 280 }}>
        <Viewer3D scene={scene} loadMesh={loadMesh} section closeUp={width < 500 ? 1.9 : 1} label="演示" />
      </div>
      <IssueCard model={model} issue={issue} open={open} onToggle={() => setOpen(!open)} />
    </section>
  );
}

const [first] = await get('samples.json');
const [report, assembly, meshes] = await Promise.all(['report', 'assembly', 'meshes'].map((f) => get(`${first.id}/${f}.json`)));
const model = buildModel({ id: first.id, report, assembly, meshes, version: first } as Bundle);
createRoot(document.getElementById('root')!).render(
  <div style={{ display: 'flex', gap: 24, padding: 24, alignItems: 'flex-start' }}>
    {[320, 380, 760].map((w) => <Card key={w} model={model} width={w} />)}
  </div>,
);
