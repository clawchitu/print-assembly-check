import { useEffect, useState } from 'react';
import { type Model, buildModel } from '../model/model';
import type { RawCompare } from '../model/compare';
import { LoadError, type LoadFail, loadBundle, loadCompare } from './source';

export type Loaded = { state: 'loading' } | { state: 'ready'; model: Model } | { state: 'failed'; why: LoadFail };

type Got<T> = { state: 'loading' } | { state: 'failed'; why: LoadFail } | T;

/** 按编号取一份报告 */
export const useModel = (id: string): Loaded => useLoad(id, async () => ({ state: 'ready' as const, model: buildModel(await loadBundle(id)) }));
/** 取引擎事先做好的对比。null：这两份还没比过 */
export const useCompare = (left: string, right: string) => useLoad(`${left}..${right}`, async () => ({ state: 'ready' as const, compare: await loadCompare(left, right) as RawCompare | null }));

/** 换编号时先回到加载中，不拿上一份冒充 */
function useLoad<T extends { state: 'ready' }>(id: string, load: () => Promise<T>): Got<T> {
  const [got, setGot] = useState<{ id: string; value: Got<T> } | null>(null);
  useEffect(() => {
    let live = true;
    load()
      .catch((e): Got<T> => ({ state: 'failed', why: e instanceof LoadError ? e.kind : 'broken' }))
      .then((value) => live && setGot({ id, value }));
    return () => {
      live = false;
    };
    // load 每次渲染都是新的函数，取哪一份只看 id
  }, [id]);
  return got?.id === id ? got.value : { state: 'loading' };
}

export const FAIL_TEXT: Record<LoadFail | 'bad_link', string> = {
  bad_id: '这个编号的样子不对。报告编号是 r- 加 16 位（0–9、a–f）。',
  not_found: '没有找到这份报告。可能编号抄错了，也可能它没有放到这个网站上。',
  broken: '这份报告的文件坏了，读不出来。',
  offline: '现在取不到报告。检查一下网络再试。',
  bad_link: '这个地址打不开任何报告。',
};
