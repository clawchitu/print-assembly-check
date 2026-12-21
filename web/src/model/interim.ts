// 临时表：引擎还没给的字段，先在这里补。引擎给了哪个，就删掉哪一段（model.ts 里已经优先用报告自己的）。
import type { PlanStep, RawItem } from './types';

export type Category = 'cannot_assemble' | 'hard' | 'cannot_remove' | 'low_margin' | 'other';

/** 按检查项归到四类问题。没列在里面的不通过项归「其他」，照样显示成不通过。 */
const CATEGORY_BY_CHECK: Record<string, Category> = {
  final_clear: 'cannot_assemble',
  path: 'cannot_assemble',
  holes: 'cannot_assemble',
  pin: 'cannot_assemble',
  locating: 'hard',
  entry: 'hard',
  press: 'hard',
  removal: 'cannot_remove',
};
export const interimCategory = (item: RawItem, all: RawItem[]): Category =>
  // 「过盈太大，压不进」也记在配合、压不压得动这两项里，但那是装不上，不是难装
  (checkOf(item.id) === 'press' || checkOf(item.id) === 'fits') && clashes(item, all) ? 'cannot_assemble' : (CATEGORY_BY_CHECK[checkOf(item.id)] ?? 'other');
const clashes = (item: RawItem, all: RawItem[]) =>
  all.some((i) => i.step === item.step && checkOf(i.id) === 'fits' && i.details?.layers?.some(surelyClashes));
/** 孔径有误差范围：最紧、最松两头都压不进才算压不进，只有一头是的话是「松紧定不下来」 */
export const surelyClashes = (l: { fit?: string; fit_at_loosest?: string }) => l.fit === 'clash' && (l.fit_at_loosest ?? 'clash') === 'clash';
export const checkOf = (id: string) => id.split('.').pop() ?? id;

/** 界面上叫什么。报告里的包名只写了第 14 步，整套的名字没有字段。 */
export const interimPackageName = (name: string) => (name.startsWith('小布右手') ? '小布右臂' : name);

/** 零件的材质外观（只影响颜色）。没列的按 kind：打印件暖灰，买来的近黑，标准件钢色。 */
export type Finish = 'printed' | 'bought' | 'steel' | 'light';
export const INTERIM_FINISH: Record<string, Finish> = {
  horn_gr: 'light',
  horn_gr_screw: 'steel',
  gr_screws: 'steel',
  la_screws: 'steel',
};

/** 「拆开看」时新装件挪开多远，抄自说明书的画图偏移。不是装入路线，界面上要写明。 */
export const INTERIM_EXPLODE: Record<string, [number, number, number]> = {
  link_a_l: [-8, 34, 0],
  pin_al: [0, 0, 26],
};

/**
 * 小布右臂的 28 步，抄自它的装配说明书（xiaobu-robot，CC BY 4.0）。
 * 报告里只有查过的步骤，「其余 27 步未查」要靠这张表的总数减出来。
 */
const XIAOBU_ARM_STEPS: [string, string][] = [
  ['烫铜螺母（支架、舵机舱）', '铜螺母：支架立板正面 4 个；肘舵机舱开口那一圈 4 个'],
  ['夹板贴硅胶垫', '硅胶垫贴进两块夹板内侧的浅槽'],
  ['肘舵机装到大臂', '肘舵机贴到大臂外侧，4 颗小螺丝从内侧拧'],
  ['肘舵机背面插两根线', '肘舵机背面两个口各插一根线'],
  ['扣上舵机舱', '扣上舵机舱，4 颗 M3×8 从内侧拧'],
  ['肘舵机装主舵盘', '翻过来：主舵盘套到肘舵机上，孔摆成正十字'],
  ['小臂装到肘舵盘', '小臂贴住舵盘，和大臂摆成一条直线，4 颗 M3×20'],
  ['按上肘盖', '肘盖按进舵机舱外面的孔'],
  ['手腕舵机放进小臂', '手腕舵机放进小臂远端的槽，2 颗 M2×8 自攻'],
  ['手腕舵机装单臂舵盘', '单臂舵盘套上去，臂朝外（垂直于小臂）'],
  ['夹爪舵机放进手掌', '夹爪舵机从手掌底下放进去，2 颗 M2×8 自攻从下往上拧'],
  ['夹爪舵盘装上拧中心螺丝', '短单臂舵盘不剪，臂朝前、往外偏 20 度左右压到底，拧中心螺丝'],
  ['装右内连杆', '右内连杆从上面放下，扣住舵盘臂，2 颗原装自攻带垫圈拧进孔 2、孔 4'],
  ['装左内连杆', '左内连杆插进去，齿咬上，1 根销从上面压下去'],
  ['装两个外连杆框', '两个外连杆框从前面套上，上面各压 1 根销'],
  ['装两块夹板', '夹板：根部插到外连杆框中间，每块 3 根销'],
  ['用手开合检查', '用手开合几次：不卡，两边对称'],
  ['手套到小臂上', '手沿手腕轴从上面落下，上片盖住手腕舵盘'],
  ['装手掌底板', '底板从下面盖上：3 颗 M2×8 自攻，再压 2 根销'],
  ['拧手腕舵盘螺丝盖手腕盖', '1 颗原装自攻带垫圈穿过长缝拧进手腕舵盘，按上手腕盖'],
  ['肩舵机放进肩模块', '肩舵机从背后放进肩模块，4 颗小螺丝从正面拧'],
  ['肩舵机装主舵盘', '主舵盘套到肩舵机上，孔摆成正十字'],
  ['按上肩盖', '肩盖的两个销对准面板上的两个小孔按进去'],
  ['整只手臂装到肩模块上', '在桌上把手臂装到肩模块上：大臂朝正前方，4 颗 M3×30 各垫 2 片垫片'],
  ['肩舵机背面插两根线', '肩舵机背面插两根线：去转接板的、从肘过来的'],
  ['肩模块装到支架', '肩模块连手臂一起，槽和两根线穿过立板开口，4 颗 M3×8'],
  ['转接板装到支架背面', '转接板装到支架背面的 4 个小柱子上'],
  ['夹到桌边', '支架放到桌边，2 个 G 字夹压在底板的圆窝上'],
];
export const interimPlan = (packageName: string): PlanStep[] | null =>
  packageName.startsWith('小布右手') ? XIAOBU_ARM_STEPS.map(([name, desc], i) => ({ n: i + 1, name, desc })) : null;
