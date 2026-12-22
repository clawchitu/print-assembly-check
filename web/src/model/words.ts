// 说明里的字段和尺寸，页面上怎么叫；两处写的一不一样
const sorted = (v: any): any =>
  Array.isArray(v) ? v.map(sorted) : v && typeof v === 'object' ? Object.fromEntries(Object.keys(v).sort().map((k) => [k, sorted(v[k])])) : v;
/** 键的先后不算 */
export const same = (a: unknown, b: unknown) => JSON.stringify(sorted(a)) === JSON.stringify(sorted(b));
const SOURCE: Record<string, string> = { measured: '实测', drawing: '图纸', model: '模型', estimated: '估的' };
export const sourceName = (s: unknown): string => (typeof s === 'string' ? (SOURCE[s] ?? '没写清来源') : '没写来源');
export const showSize = (v: any): string =>
  v === undefined || v === null ? '没写'
  : typeof v === 'object' && 'value' in v ? `${v.value} mm（${v.range ? `${v.range[0]}～${v.range[1]}，` : ''}${sourceName(v.source)}）`
  : String(v);
export const SIZE_KEY: Record<string, string> = { diameter: '直径', length: '长度', reach: '能伸多长', tip_chamfer: '倒角' };
export const STEP_KEY: Record<string, string> = {
  action: '做法', part: '零件', through: '要穿过的孔', for_holes: '要对准的孔', axis: '插入的方向和位置', approach_mm: '从多高开始插',
  aligned_by: '靠哪一步对位', removal_tool: '拆卸工具', secured_by: '靠什么固定',
  path: '从哪边放进去', located_by: '靠哪些件定位', tool: '拧它的工具', with: '跟着装上的件', in: '在哪一摊上做', sub: '并进来的是哪一摊',
  plug: '插头', to: '插到哪个件', port: '插口在哪',
};

/** 说明里能写、引擎这一版还不会查的（`src/pac/later.py`）。引擎报未查时列的是字段名 */
const LATER: Record<string, string> = {
  in: '在哪一摊上装', join: '把装好的一摊并进来', sub: '把装好的一摊并进来', orient: '这一步怎么摆', gravity: '这一步怎么摆',
  connect: '插插头', plug: '插插头', to: '插插头', port: '插插头', wide: '插插头', full_turn: '齿轮要不要量一整圈', tool: '拧它的工具', with: '跟着装上的垫片', path: '从哪边放',
  located_by: '靠哪些件定位', mode: '怎么托住', thread: '金属螺纹孔', heat_set: '热熔铜螺母的孔', modelled: '模型里没画的孔',
  model: '零件模型和实物像不像', stackups: '估的尺寸带动别的件', straight: '工具是不是直的', socket: '工具是不是套住头的套筒',
  ...Object.fromEntries(['head_diameter', 'head_height', 'outer_diameter', 'inner_diameter', 'thickness', 'width', 'height', 'body_length', 'bend_room', 'insert_length'].map((k) => [k, '螺丝头、垫片或插头的尺寸'])),
};
/** 只差模型不准这一样的，直接说是怎么回事 */
const ROUGH = '这一步用到的件，有的没照真的量过，画的只是大概样子，装不装得上说不准';
export const laterText = (s: string) =>
  s.replace(/用到了本版还不会查的写法：model(?![\w、])/, ROUGH).replace(/(?<=用到了本版还不会查的写法：)[\w、]+/, (list) => [...new Set(list.split('、').map((k) => (Object.hasOwn(LATER, k) ? LATER[k] : '一种新写法')))].join('、'));

/** 引擎的整句里还剩几处说明里的字段名和内部说法，换成人话。part：零件名怎么叫，不是零件就没有 */
export const plainWords = (s: string, part: (name: string) => string | undefined): string =>
  s
    .replace(/写进 located_by(?:（([\w.#、-]+)）)?/g, (_, who?: string) => `写进「${STEP_KEY.located_by}」${who ? `（${who.split('、').map((p) => part(p) ?? p).join('、')}）` : ''}`)
    .replace(/写了 located_by，没写 path/g, `写了${STEP_KEY.located_by}，没写${STEP_KEY.path}`)
    .replace(/在 through 里补上/g, `在「${STEP_KEY.through}」里补上`)
    .replace(/（(?:handle_diameter|straight)）/g, '')
    .replace(/gear_min_depth_coef/g, '啮合深度系数')
    .replace(/视线本轮不做（第二轮做）/g, '这一版还不查视线');

export const SIZE_FIELD: Record<string, string> = {
  ...SIZE_KEY, head_diameter: '头的直径', head_height: '头的高度', outer_diameter: '外径', inner_diameter: '内径', thickness: '厚度',
  width: '宽', height: '高', body_length: '插头长度', bend_room: '线弯过来要多长', insert_length: '插进口里多长', handle_diameter: '手柄多粗',
};
export const sizeField = (k: string): string => SIZE_FIELD[k] ?? '一处尺寸';
