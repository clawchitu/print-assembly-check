// 一步先说什么：能不能装、为什么一句、怎么办一句、还有几项没查。拼装页和报告页都从这里取，说法才一样。
// 句子都是引擎写的，这里只挑哪一句、截到多长；截过的带「…」，全文在「点开看细节」里。
import { alike } from './alike';
import { type Remedy, detailOf } from './detail';
import { CATEGORY_LABEL, type Issue, MARK_LABEL, type Mark, type Model, failText, issuesOf, markOf, severity, unseenActions, worst } from './model';
import { reasonsOf } from './unchecked';

export interface Gist {
  mark: Mark;
  /** 结论，十来个字 */
  word: string;
  /** 最重的一条，和结果跟它一样的几颗 */
  lead: Issue[];
  /** 一句原因。没有就是空的 */
  why: string;
  /** 一句办法。null：这一步没有要办的 */
  how: { text: string; /** 引擎说没说试过 */ tried: string } | null;
  /** 除了最重的一条还有几处：「另外还有 3 处：难装 2，拆不出 1」 */
  more: string;
  /** 没查的那一行。空的才是都查了 */
  open: string;
}

/** 一句话：去掉括号里的（「第 2 个」留着，不然分不清说的是哪个），到第一个句号、分号为止。不改写；没说完的都带「…」 */
export function first(text: string, most = 40): string {
  let s = text;
  for (let was = ''; was !== s;) [was, s] = [s, s.replace(/（(?!(?:先后)?第 \d+ 个）)[^（）]*）/g, '')];
  const [said, ...more] = s.trim().split(/[。；\n]+/);
  const left = more.some((x) => x.trim());
  s = said.replace(/\s+/g, ' ').replace(/(\d ?mm)(?=[\u4e00-\u9fff])/g, '$1 ').replace(/[：，、]$/, '');
  const chars = [...s];
  if (chars.length <= most) return left ? `${s}…` : s;
  // 在逗号、冒号上断，比断在半个词里好读；断得太靠前就不找了
  const cut = chars.slice(0, most).join('');
  const at = Math.max(cut.lastIndexOf('，'), cut.lastIndexOf('：'));
  return `${at > most / 2 ? cut.slice(0, at) : cut}…`;
}

export const triedText = (r: Remedy): string => (r.verified === undefined ? '' : r.verified ? '试过，行得通' : '办法没试过');
export const REMEDY_LABEL: Record<Remedy['kind'], string> = { no_reprint: '不用重打', change_model: '改模型' };

/** 有不通过的一步，结论怎么说。`rest`：里面还有没查的，那就不能说「能装」 */
function badWord(bad: Issue[], rest: boolean): string {
  const lead = bad[0];
  if (lead.category === 'low_margin') return rest ? CATEGORY_LABEL.low_margin : `能装，${CATEGORY_LABEL.low_margin}`;
  if (lead.category === 'cannot_remove') return '装上后拆不出';
  // 装得上的才谈得上拆不拆得出
  return `${failText(lead)}${lead.category === 'hard' && bad.some((i) => i.category === 'cannot_remove') ? '，装上后拆不出' : ''}`;
}

/** lacks：拼装页还有没答的、没认准的，查出来的都过了也不算查完 */
export function gistOf(m: Model, n: number, lacks = false): Gist {
  const all = issuesOf(m, n);
  const step = m.steps.find((s) => s.n === n);
  const mark = worst([step?.mark ?? 'unchecked', ...(lacks ? (['unchecked'] as const) : [])]);
  const bad = all.filter((i) => i.status === 'fail');
  const un = all.filter((i) => i.status === 'unchecked');
  const ok = all.filter((i) => i.status === 'pass').length;
  const unseen = unseenActions(m, n);
  const open = [
    un.length === 1 ? `还有 1 项没查：${un[0].heading}` : un.length && !bad.length && !ok ? `${un.length} 项都没查` : un.length ? `还有 ${un.length} 项没查` : '',
    // 一条结果都没有的步骤，上面已经写了没查
    all.length && unseen.length ? `动作 ${unseen.join('、')} 没查` : '',
    !un.length && !unseen.length && (lacks || mark === 'unchecked') && all.length ? '还有没认准的，不算查完' : '',
  ].filter(Boolean).join('，');
  const base = { mark, lead: [], why: '', how: null, more: '', open };
  if (!bad.length) {
    if (mark === 'pass') return { ...base, word: MARK_LABEL.pass };
    if (ok) return { ...base, word: `查过的 ${ok} 项没问题` };
    // 一项都没查成的，为什么没查就是要说的那一句
    const why = reasonsOf(m, n)[0]?.text ?? (step?.conclusion ?? '').replace(/^未查：?/, '');
    return { ...base, word: MARK_LABEL.unchecked, why: first(why) };
  }
  const groups = alike(m, bad);
  const lead = groups[0];
  const d = detailOf(m, lead[0]);
  const r = d.remedies[0];
  const rest = groups.slice(1).flat();
  const kinds = new Map<string, number>();
  for (const i of [...rest].sort((a, b) => severity(markOf(a)) - severity(markOf(b)))) kinds.set(failText(i), (kinds.get(failText(i)) ?? 0) + 1);
  return {
    ...base,
    word: badWord(bad, !!open),
    lead,
    why: first(d.short),
    how: r ? { text: first(r.text, 60), tried: triedText(r) } : { text: d.noRemedy.length ? '这一条程序没给办法' : '报告没写办法', tried: '' },
    more: !rest.length ? '' : kinds.size === 1 ? `另外还有 ${rest.length} 处${[...kinds.keys()][0]}` : `另外还有 ${rest.length} 处：${[...kinds].map(([k, c]) => `${k} ${c}`).join('，')}`,
  };
}

/** 一步的结果，两三个字：步骤轨、清单上用 */
export function shortWord(m: Model, n: number, mark: Mark): string {
  const lead = issuesOf(m, n)[0];
  if (lead?.status === 'fail' && markOf(lead) === mark) return failText(lead);
  return mark === 'unchecked' && m.steps.find((s) => s.n === n)?.checked ? '没查完' : MARK_LABEL[mark];
}

/** 别的步骤怎么样，一句话 */
export function othersText(m: Model, n: number): string {
  if (!m.planKnown) return '一共几步没写，报告里没有的步骤都没查';
  const rest = m.steps.filter((s) => s.n !== n);
  if (!rest.length) return '';
  const small = rest.filter((s) => s.mark === 'low_margin').length;
  const bad = rest.filter((s) => severity(s.mark) < severity('unchecked')).length - small;
  const part = rest.filter((s) => s.checked && s.mark === 'unchecked').length;
  const none = rest.filter((s) => !s.checked).length;
  if (none === rest.length) return `其余 ${rest.length} 步都没查`;
  const said = [bad && `${bad} 步有问题`, small && `${small} 步${CATEGORY_LABEL.low_margin}`, part && `${part} 步没查完`, none && `${none} 步没查`].filter(Boolean);
  return `其余 ${rest.length} 步${said.length ? `里 ${said.join('，')}` : '都没问题'}`;
}
