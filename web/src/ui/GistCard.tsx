// 一步的结果先只说几行：能不能装、为什么、怎么办、还有几项没查。其余都在「点开看细节」里。拼装页和报告页共用。
import { type ReactNode, useId } from 'react';
import type { Gist } from '../model/gist';
import type { Mark } from '../model/model';
import { Icon } from './icons';
import { StatusMark } from './StatusMark';
import './gist.css';

export interface GistCardProps extends Pick<Gist, 'word' | 'why' | 'how' | 'more' | 'open'> {
  mark: Mark;
  /** 结论后面的灰字：「有猜的」 */
  doubts?: string;
  /** 为什么说的是哪几个动作 */
  which?: string;
  /** 要人答的，紧跟在结论下面，不收 */
  ask?: ReactNode;
  /** 照办法点的按钮，跟在「怎么办」下面，不收 */
  act?: ReactNode;
  /** 上面没说到的别的不行，一项一行 */
  bad?: { mark: Mark; text: string }[];
  /** 点开没有 */
  opened: boolean;
  onOpen: (open: boolean) => void;
  /** 点「另外还有 N 处」；没给就只是点开 */
  onMore?: () => void;
  /** 点开那一行下面的，不收 */
  foot?: ReactNode;
  /** 没有细节可看：不给「点开看细节」 */
  plain?: boolean;
  children?: ReactNode;
}

/** 「点开看细节」和点开以后的 */
export function GistMore({ opened, onOpen, foot, children }: Pick<GistCardProps, 'opened' | 'onOpen' | 'foot' | 'children'>) {
  const id = useId();
  return (
    <>
      <button className="link gist-toggle" aria-expanded={opened} aria-controls={id} onClick={() => onOpen(!opened)}>
        {opened ? '收起细节' : '点开看细节'}
        <Icon name={opened ? 'up' : 'down'} />
      </button>
      {foot}
      <div id={id} className="gist-details" hidden={!opened}>{opened && children}</div>
    </>
  );
}

export function GistCard({ mark, word, doubts, which, ask, why, how, act, more, bad, open, onMore, plain, ...rest }: GistCardProps) {
  return (
    <div className="gist">
      <p className="gist-word"><StatusMark mark={mark} size={22} /><span><b>{word}</b>{doubts && <span className="small muted"> · {doubts}</span>}</span></p>
      {ask}
      {why && <p className="gist-row"><span className="muted">为什么</span><span>{why}{which && <span className="small muted nowrap">（{which}）</span>}</span></p>}
      {how && <p className="gist-row"><span className="muted">怎么办</span><span>{how.text}{how.tried && <span className="small muted nowrap">（{how.tried}）</span>}</span></p>}
      {act}
      {more && <button className="gist-more" onClick={() => { rest.onOpen(true); onMore?.(); }}><span>{more} ›</span></button>}
      {bad?.map((b) => <p key={b.text} className="gist-open"><StatusMark mark={b.mark} size={16} />{b.text}</p>)}
      {open && <p className="gist-open muted"><StatusMark mark="unchecked" size={16} />{open}</p>}
      {!plain && <GistMore {...rest} />}
    </div>
  );
}
