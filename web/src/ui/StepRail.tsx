import { type PointerEvent, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { type Mark, type Model, type Step, MARK_LABEL, severity, slightMark } from '../model/model';
import { Tallies } from './Verdict';
import { hasOverview } from '../model/overview';
import { tallySteps } from '../model/verdict';
import { StatusMark } from './StatusMark';
import './rail.css';

const nameOf = (s: Step) => `第 ${s.n} 步　${s.name}　${MARK_LABEL[s.mark]}`;
const HOLD_MS = 400;

/** 底部 28 格。桌面悬停、手机长按出一行字；长按只看不跳，点一下才跳。 */
export function StepRail({ model, step, onStep, onHold, compact }: {
  model: Model;
  /** null：在看总览，没停在哪一步 */
  step: number | null;
  onStep: (n: number) => void;
  /** 用过一次长按 */
  onHold?: () => void;
  compact?: boolean;
}) {
  const strip = useRef<HTMLOListElement>(null);
  const [tip, setTip] = useState<{ s: Step; x: number; y: number } | null>(null);
  const [ends, setEnds] = useState<{ left: Mark | null; right: Mark | null }>({ left: null, right: null });
  const hold = useRef<{ timer: number; x: number; y: number; on: boolean } | null>(null);
  const swallow = useRef(false);

  const cellAt = (x: number, y: number) => {
    const el = document.elementFromPoint(x, y)?.closest<HTMLElement>('[data-step]');
    return el && strip.current?.contains(el) ? el : null;
  };
  const show = (el: HTMLElement | null) => {
    if (!el) return setTip(null);
    const r = el.getBoundingClientRect();
    const s = model.steps.find((q) => q.n === Number(el.dataset.step));
    setTip(s ? { s, x: r.left + r.width / 2, y: r.top - 12 } : null);
  };

  // 当前格居中；两端提示屏幕外最重的是什么
  const measure = () => {
    const box = strip.current;
    if (!box) return;
    const r = box.getBoundingClientRect();
    const out = { left: null as Mark | null, right: null as Mark | null };
    for (const el of box.querySelectorAll<HTMLElement>('[data-step]')) {
      const c = el.getBoundingClientRect();
      const mark = model.steps.find((q) => q.n === Number(el.dataset.step))!.mark;
      const side = c.right <= r.left + 4 ? 'left' : c.left >= r.right - 4 ? 'right' : null;
      if (side && (!out[side] || severity(mark) < severity(out[side]!))) out[side] = mark;
    }
    setEnds((e) => (e.left === out.left && e.right === out.right ? e : out));
  };
  useEffect(() => {
    const box = strip.current!;
    const el = box.querySelector<HTMLElement>(`[data-step="${step}"]`);
    if (el) box.scrollLeft = el.offsetLeft - (box.clientWidth - el.offsetWidth) / 2;
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(box);
    return () => ro.disconnect();
  }, [step, model]);

  const down = (e: PointerEvent) => {
    swallow.current = false;
    if (e.pointerType === 'mouse') return;
    const { clientX: x, clientY: y } = e;
    hold.current = {
      x, y, on: false,
      timer: window.setTimeout(() => {
        if (!hold.current) return;
        hold.current.on = true;
        strip.current?.classList.add('holding');
        swallow.current = true;
        show(cellAt(x, y));
        onHold?.();
      }, HOLD_MS),
    };
  };
  const move = (e: PointerEvent) => {
    const h = hold.current;
    if (!h) return;
    if (h.on) show(cellAt(e.clientX, h.y));
    else if (Math.hypot(e.clientX - h.x, e.clientY - h.y) > 8) end();
  };
  const end = () => {
    if (!hold.current) return;
    window.clearTimeout(hold.current.timer);
    strip.current?.classList.remove('holding');
    if (hold.current.on) setTip(null);
    hold.current = null;
  };
  // 长按以后手指左右滑是换格子看，不是滚动
  useEffect(() => {
    const box = strip.current!;
    const stop = (e: TouchEvent) => hold.current?.on && e.preventDefault();
    box.addEventListener('touchmove', stop, { passive: false });
    return () => box.removeEventListener('touchmove', stop);
  }, []);

  return (
    <div className={compact ? 'rail compact' : 'rail'}>
      {ends.left && ends.left !== 'unchecked' && <EndHint mark={ends.left} side="left" />}
      <ol
        className="rail-strip" ref={strip} onScroll={measure}
        onPointerDown={down} onPointerMove={move} onPointerUp={end} onPointerCancel={end} onLostPointerCapture={end}
        onContextMenu={(e) => e.preventDefault()}
      >
        {model.steps.map((s) => {
          const on = s.n === step;
          return (
            <li key={s.n}>
              <button
                data-step={s.n}
                className={on ? 'cell on' : 'cell'}
                aria-label={nameOf(s)}
                aria-current={on ? 'step' : undefined}
                onClick={() => (swallow.current ? (swallow.current = false) : onStep(s.n))}
                onPointerEnter={(e) => e.pointerType === 'mouse' && show(e.currentTarget)}
                onPointerLeave={(e) => e.pointerType === 'mouse' && setTip(null)}
              >
                <StatusMark mark={s.mark} size={on ? 20 : 16} />
                {on ? (
                  <span className="cell-text">
                    <span className="small muted">
                      第 {s.n} 步 {/* 手机上这一格窄，哪一类下面大字就写着 */}<b className={compact ? 'sr-only' : s.mark === 'unchecked' || s.mark === 'pass' ? undefined : `bad${slightMark(s.mark)}`}>{MARK_LABEL[s.mark]}</b>
                    </span>
                    <b>{s.name}</b>
                  </span>
                ) : (
                  <span className="cell-n small">{s.n}</span>
                )}
              </button>
            </li>
          );
        })}
      </ol>
      {ends.right && ends.right !== 'unchecked' && <EndHint mark={ends.right} side="right" />}
      {/* 查了整套的，每种几步写在顶上和总览里 */}
      {!compact && !hasOverview(model) && (
        <div className="rail-sum small">
          <Tallies list={tallySteps(model)} unit=" 步" size={16} />
        </div>
      )}
      {tip && createPortal(
        <div className="rail-tip small" style={{ left: `clamp(120px, ${tip.x}px, calc(100vw - 120px))`, top: tip.y }}>
          {nameOf(tip.s)}
        </div>,
        // 抽屉带 transform，放在里面定位会错
        document.body,
      )}
    </div>
  );
}

function EndHint({ mark, side }: { mark: Mark; side: 'left' | 'right' }) {
  return (
    <span className={`rail-end small ${side}`}>
      <StatusMark mark={mark} />
      <span className="cell-n" aria-hidden>…</span>
      <span className="sr-only">{side === 'left' ? '往左还有' : '往右还有'}{MARK_LABEL[mark]}</span>
    </span>
  );
}
