// 一份编的小手臂：两摊、垫片、插头、齿轮都有，看整套报告的测试用。
import type { Bundle, RawItem } from '../src/model/types';

const box = (x: number) => ({ file: `${x}.glb`, box: [[x, 0, 0], [x + 10, 10, 10]] as [[number, number, number], [number, number, number]] });
export const item = (id: string, step: string, plan: string, status: string, more: Partial<RawItem> = {}): RawItem => ({ id, step, plan_step: plan, title: `${id.split('.').pop()}：说明`, status, summary: '引擎的话', details: {}, ...more });

/** 两摊：手掌上拧一颗带垫片的螺丝，整摊套到手臂上，再插一个插头 */
export function arm(items: RawItem[] = []): Bundle {
  return {
    id: 'r-00000000000000aa',
    report: {
      schema: 'pac.report/2',
      package: { name: '手臂' },
      items,
      plan: {
        known: true,
        steps: [
          { id: '1', name: '拧螺丝', actions: ['1a', '1b'], conclusion: '还不能下结论：甲等 3 项没查' },
          { id: '2', name: '套上去', actions: ['2a'], conclusion: '装不上' },
          { id: '3', name: '插线', actions: ['3a'], conclusion: '已查的都通过；视线、打印后松紧没查' },
          { id: '4', name: '理线', actions: [], conclusion: '未查', reason: '装配说明里没有这一步的做法' },
          { id: '5', name: '盖盖子', actions: ['5a'], conclusion: '这一步检查全部通过' },
        ],
      },
      actions: { '1b': { action: 'insert', as_drawn: [{ id: 'h', label: '舵盘高出多少', value: 4.8, range: [4.3, 5.2] }], not_compared: { washer: ['thickness'], screw: ['head_diameter'] } } },
    },
    assembly: {
      parts: Object.fromEntries(['arm', 'palm', 'screw', 'washer', 'board', 'lid'].map((k, i) => [k, { label: ['手臂', '手掌', '螺丝', '垫片', '转接板', '盖子'][i], kind: 'printed' }])),
      holes: [{ id: 'palm.h', part: 'palm', label: '手掌孔', from: [0, 0, 10], to: [0, 0, 0] }],
      gears: [{ id: 'g', a: { part: 'arm' }, b: { part: 'palm' } }],
      stackups: [{ id: 'a.b', label: '高出多少', moves: 'palm', relative_to: 'arm' }],
      steps: [
        { id: '0', action: 'state', title: '开始', installed: ['arm', 'board'] },
        { id: '1a', action: 'place', title: '放手掌', part: 'palm', in: 'hand' },
        { id: '1b', action: 'insert', title: '拧', part: 'screw', with: ['washer'], in: 'hand', axis: { point: [25, 5, 10], dir: [0, 0, -1] }, approach_mm: 20, through: ['palm.h'] },
        { id: '2a', action: 'join', title: '套上去', sub: 'hand', path: { dir: [0, -1, 0], approach_mm: 40 }, located_by: ['arm'] },
        { id: '3a', action: 'connect', title: '插线', plug: 'usb', to: 'board', port: { point: [40, 0, 5], dir: [0, 1, 0] } },
        { id: '5a', action: 'place', title: '盖', part: 'lid', path: { dir: [0, 0, -1], approach_mm: 100 } },
      ],
    },
    meshes: Object.fromEntries(['arm', 'palm', 'screw', 'washer', 'board', 'lid'].map((k, i) => [k, box(i * 20)])),
  };
}
