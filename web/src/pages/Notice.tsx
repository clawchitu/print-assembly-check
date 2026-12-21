import type { ReactNode } from 'react';
import { go, homePath } from '../route';

/** 打不开、不能比时的整页说明。不显示空的装配台 */
export function Notice({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <main className="notice">
      <h1>{title}</h1>
      {children}
      <button className="btn solid" onClick={() => go(homePath())}>回入口</button>
    </main>
  );
}
