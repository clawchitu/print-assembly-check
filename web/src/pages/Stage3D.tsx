import { Component, type ComponentProps, type ReactNode, Suspense, lazy } from 'react';
import { NoStage } from '../ui/NoStage';

const Stage = lazy(() => import('./Stage'));
type Props = ComponentProps<typeof Stage>;

/** 3D 那一块脚本取不到（断网、刚更新过网站）时，只有这一格换成说明，结论和问题照常 */
class Guard extends Component<{ fallback: ReactNode; onFail: () => void; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  componentDidCatch() {
    this.props.onFail();
  }
  render() {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}

export function Stage3D(props: Props) {
  return (
    <Guard onFail={() => props.onState?.(false)} fallback={<div className="viewer"><NoStage insets={props.insets} image={props.fallback} label={props.label} /></div>}>
      <Suspense fallback={<p className="sr-only" role="status">正在取模型…</p>}>
        <Stage {...props} />
      </Suspense>
    </Guard>
  );
}
