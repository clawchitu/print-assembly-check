// 临时表：引擎还没给的字段，先在这里补。引擎给了哪个，就删掉哪一段。

/** 界面上叫什么。报告里的包名只写了第 14 步，整套的名字没有字段。 */
export const interimPackageName = (name: string) => (name.startsWith('小布右手') ? '小布右臂' : name);

/** 零件的材质外观（只影响颜色）。没列的按 kind：打印件暖灰，买来的近黑，标准件钢色。 */
export type Finish = 'printed' | 'bought' | 'steel' | 'light';
const FINISH_OF: Record<string, Finish> = {
  horn_gr: 'light',
  horn_gr_screw: 'steel',
  gr_screws: 'steel',
  la_screws: 'steel',
};
/** 成组的几颗共用一行 */
export const interimFinish = (part: string): Finish | undefined => FINISH_OF[part.replace(/#\d+$/, '')];

/** 「拆开看」时新装件挪开多远，抄自说明书的画图偏移。不是装入路线，界面上要写明。 */
export const INTERIM_EXPLODE: Record<string, [number, number, number]> = {
  link_a_l: [-8, 34, 0],
  pin_al: [0, 0, 26],
};
