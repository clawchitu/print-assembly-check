// 哪一步的样子变了就查哪一步。结果跟着样子走：撤销回去，原来的结果就在；样子一变，旧的就不算数。
import type { Trying } from './air';
import type { Asked } from './ask';
import { type Checked, type Look, ServiceError } from './service';

export type State<G = Checked> =
  /** 排着队 */
  | { at: 'waiting' }
  /** look：结果没出来，但已经知道缺什么；trying：查出来贴死会撞，正在试留多少空 */
  | { at: 'busy'; since: number; look?: Look; trying?: Trying | 'queued' }
  | { at: 'done'; got: G }
  /** 没查成，why 是给人看的，可能是空的 */
  | { at: 'failed'; why: string }
  /** 人叫停的 */
  | { at: 'stopped' }
  /** 网站上没存这个摆法的结果 */
  | { at: 'unkept' };
/** off：没有口令；gone：连着的断了；key：口令过期了 */
export type Link = 'off' | 'on' | 'gone' | 'key';

export const sigOf = (a: unknown) => JSON.stringify(a);

export class Checker<A = Asked, G = Checked> {
  link: Link;
  #known = new Map<string, State<G>>();
  #want: { sig: string; asked: A }[] = [];
  #now: { sig: string; stop: AbortController } | null = null;

  constructor(
    on: boolean,
    private readonly run: (a: A, signal: AbortSignal, seen: (l: Look) => void) => Promise<G>,
    private readonly changed: () => void,
  ) {
    this.link = on ? 'on' : 'off';
  }

  stateOf(a: A): State<G> {
    return this.#known.get(sigOf(a)) ?? { at: 'waiting' };
  }

  /** 台上现在这几步，要紧的在前。正在查的不在里面了就停下：一次只查一步，不为旧的占着 */
  want(list: A[]) {
    this.#want = list.map((asked) => ({ sig: sigOf(asked), asked }));
    if (this.#now && !this.#want.some((w) => w.sig === this.#now!.sig)) this.#drop();
    this.#next();
  }

  /** 这一步不查了，接着查别的。样子变了、按「再查一次」才再查 */
  skip(a: A) {
    const sig = sigOf(a);
    const s = this.stateOf(a);
    if (s.at !== 'waiting' && s.at !== 'busy') return;
    if (this.#now?.sig === sig) this.#drop();
    this.#known.set(sig, { at: 'stopped' });
    this.changed();
    this.#next();
  }

  /** 有结果也再查一次：上次时间不够，没查完 */
  retry(a: A) {
    this.#known.delete(sigOf(a));
    this.again();
  }

  /** 没查成的、叫停的、断了的，再来一次 */
  again() {
    for (const [sig, s] of this.#known) if (s.at === 'failed' || s.at === 'stopped') this.#known.delete(sig);
    if (this.link !== 'off') this.link = 'on';
    this.changed();
    this.#next();
  }

  stop() {
    this.#want = [];
    this.#drop();
  }

  #drop() {
    if (!this.#now) return;
    this.#now.stop.abort();
    this.#known.delete(this.#now.sig);
    this.#now = null;
  }

  async #next() {
    if (this.link !== 'on' || this.#now) return;
    const w = this.#want.find((x) => !this.#known.has(x.sig));
    if (!w) return;
    const mine = { sig: w.sig, stop: new AbortController() };
    this.#now = mine;
    const since = Date.now();
    this.#known.set(w.sig, { at: 'busy', since });
    this.changed();
    let end: State<G> | null = null;
    let link: Link = 'on';
    try {
      end = { at: 'done', got: await this.run(w.asked, mine.stop.signal, (look) => {
        if (this.#now !== mine) return;
        this.#known.set(w.sig, { at: 'busy', since, look });
        this.changed();
      }) };
    } catch (e) {
      if (!(e instanceof ServiceError)) end = { at: 'failed', why: '' };
      else if (e.kind === 'refused') end = { at: 'failed', why: e.message };
      else if (e.kind === 'unkept') end = { at: 'unkept' };
      else link = e.kind;
    }
    // 已经换成查别的了，这个回来晚了
    if (this.#now !== mine) return;
    this.#now = null;
    if (end) this.#known.set(w.sig, end);
    else this.#known.delete(w.sig);
    this.link = link;
    this.changed();
    this.#next();
  }
}
