import { useEffect, useState } from 'react';
import { type Model, buildModel } from '../model/model';
import { LoadError, type LoadFail, loadBundle } from './source';

export type Loaded = { state: 'loading' } | { state: 'ready'; model: Model } | { state: 'failed'; why: LoadFail };

/** 按编号取一份报告。换编号时先回到加载中，不拿上一份冒充 */
export function useModel(id: string): Loaded {
  const [got, setGot] = useState<{ id: string; value: Loaded } | null>(null);
  useEffect(() => {
    let live = true;
    loadBundle(id)
      .then((b): Loaded => ({ state: 'ready', model: buildModel(b) }))
      .catch((e): Loaded => ({ state: 'failed', why: e instanceof LoadError ? e.kind : 'broken' }))
      .then((value) => live && setGot({ id, value }));
    return () => {
      live = false;
    };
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
