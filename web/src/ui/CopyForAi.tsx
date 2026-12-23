import { useEffect, useRef, useState } from 'react';
import { copyText } from '../model/copy';
import type { Issue, Model } from '../model/model';
import { Dialog } from './Dialog';
import { Feedback } from './Feedback';
import { Icon } from './icons';
import './copy.css';

/** 先看清楚要发出去什么，再复制 */
export const CopyForAi = ({ model, issue, link }: { model: Model; issue: Issue; link?: string }) => <span className="copy-row"><CopyButton text={() => copyText(model, issue, link)} /><Feedback step={issue.step} version={model.bundle.report.versions?.engine} /></span>;
export function CopyButton({ text }: { text: () => string }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button className="btn copy-open" onClick={() => setOpen(true)}>
        <Icon name="copy" />
        复制给我的 AI
      </button>
      {open && <Preview text={text()} onClose={() => setOpen(false)} />}
    </>
  );
}

function Preview({ text, onClose }: { text: string; onClose: () => void }) {
  const [state, setState] = useState<'idle' | 'done' | 'failed'>('idle');
  const pre = useRef<HTMLPreElement>(null);
  useEffect(() => {
    if (state !== 'done') return;
    const t = setTimeout(() => setState('idle'), 2000);
    return () => clearTimeout(t);
  }, [state]);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setState('done');
    } catch {
      // 浏览器不让写剪贴板：把字选中，让人自己复制
      getSelection()?.selectAllChildren(pre.current!);
      setState('failed');
    }
  };
  return (
    <Dialog
      title="复制给我的 AI"
      onClose={onClose}
      actions={
        <>
          <span className="small muted copy-note" role="status">
            {state === 'failed' ? '浏览器不让自动复制，文字已经选中，请自己复制。' : '下面就是要复制的全部内容。'}
          </span>
          <button className="btn solid copy-do" onClick={copy}>
            <Icon name={state === 'done' ? 'check' : 'copy'} />
            {state === 'done' ? '已复制' : '复制'}
          </button>
        </>
      }
    >
      <pre ref={pre} className="copy-text" tabIndex={0}>{text}</pre>
    </Dialog>
  );
}
