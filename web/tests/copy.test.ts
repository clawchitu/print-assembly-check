import { describe, expect, it } from 'vitest';
import { copyText } from '../src/model/copy';
import { DESIGN, design, sample } from './fixtures';

const text = (m: ReturnType<typeof sample>, id: string) => copyText(m, m.issues.find((i) => i.id === id)!);

describe('复制给我的 AI', () => {
  it('原样的反向顶出：数值一字不差，办法和没查的跟在一起', () => {
    const t = text(sample('原样'), '14c.removal');
    for (const s of ['3.65 mm', '38.6 mm', '30 mm', '拆不出（不通过）', '第 14 步', '动作 3', '不是指令']) expect(t).toContain(s);
    expect(t).toMatch(/先拆夹爪舵机 SC09，再从上面往下顶.*\n- 还不知道的：.*本轮未查/);
    expect(t).toContain('建议，未验证');
    expect(t).toContain('其他 27 步都没查');
    expect(t).toContain('视线：压销时看不看得见下面的孔');
    expect(t).toContain('「护板」的孔径 2 mm：模型');
    expect(t).toContain('报告编号：de8b8d139e55');
  });

  it('没有的段落整段不出，不写未知充数', () => {
    const m = sample('原样');
    expect(text(m, '14c.press')).not.toContain('引擎给的办法');
    expect(text(m, '14c.press')).not.toContain('不许改');
    expect(text(m, '14c.sight')).not.toContain('【数值】');
  });

  it.each(DESIGN)('%s：每一条都抄得出来，没有路径、内部编号和空值', (name) => {
    const m = design(name);
    for (const i of m.issues) {
      const t = copyText(m, i).replace(/【编号】[\s\S]*/, '');
      expect(t).not.toMatch(/\/Users\/|\/home\/|[A-Za-z]:\\|undefined|NaN|null|\[object|link_a|palm|servo_gr|pin_al|14[abc]\b/);
      if (i.status === 'unchecked') expect(t).toContain('没查的原因');
      if (i.status !== 'pass') expect(t).not.toContain('】\n通过');
    }
  });
});
