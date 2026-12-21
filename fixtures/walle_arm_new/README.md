# 考题：小布的整条右手臂，安装友好版（2026-12-13）

来自 小布同学（xiaobu-robot，https://github.com/clawchitu/xiaobu-robot）的 CAD 代码，这些文件由作者按 Apache-2.0 放在本仓库，只覆盖这里的文件；
舵机、螺丝、销、转接板都是自己按尺寸画的示意件，不是厂家模型。详见 `THIRD_PARTY_NOTICES.md`。

- 大臂朝下、肘伸直、手腕正、夹爪张开 30 mm。一个实体一个 STEP，都摆在装好的位置上。
- 步骤按这一版的装配教程写。教程没说从哪边放的，不写放入方向，对应的检查报未查。
- 两个版本（`walle_arm_old`、`walle_arm_new`）用同一份导出脚本，只差模型、教程和当时量到的尺寸本来就不同的地方；`tests/test_exam.py` 会核对。
- 转接板的插口位置按商品页的图画，误差约 1 mm。
- 考题和预期的数字在 `tests/exam/walle_arm.expected.json`，是用不依赖引擎的脚本从 CAD 量的，每题写了怎么量。那些脚本没放进仓库。
- 重新导出（只读 walle，不写它；cf47a27 是小布的本地开发仓库 walle 的提交号，在公开的 xiaobu-robot 里查不到）：

```
uv run python tools/export_walle_arm.py <walle 的目录> cf47a27 fixtures/walle_arm_new
```
