# 考题：小布的右手臂 v1.1（2026-12-21），带关节

来自 小布同学（xiaobu-robot，https://github.com/clawchitu/xiaobu-robot）的 CAD 代码，这些文件由作者按 Apache-2.0 放在本仓库，只覆盖这里的文件；
舵机、舵盘、螺丝、销、板子都是自己按尺寸画的示意件，不是厂家模型。详见 `THIRD_PARTY_NOTICES.md`。

- 81 个件，9 个关节：肩、肘、手腕、夹爪，和跟着夹爪转的五个（另一根内连杆、两个外连杆框、两块夹板）。画的样子是大臂朝下、肘伸直、手腕正、夹爪张开 30 mm。
- 只用来查动起来以后的事，没写装配步骤和孔；要查怎么装，看 `walle_arm_new`。
- `robot/` 里是手臂旁边的头、车身、门、右护板，坐标和手臂一样；`robot.json` 是它们要加进说明里的内容。`tests/arm_v11.py` 把两边合成整机（去掉桌面支架）。
- 夹爪的角度是连杆对正前方摆了多少度，不是张开几毫米。
- `tests/motion/walle_arm_v11.expected.json` 是 CAD 自己摆出来的 7 个姿势里每个件几个顶点的坐标，不经过引擎。
- 重新导出（只读 walle，不写它；cbf2331 是小布的本地开发仓库 walle 的提交号，在公开的 xiaobu-robot 里查不到）：

```
uv run python tools/export_walle_motion.py <walle 的目录> cbf2331 fixtures/walle_arm_v11 tests/motion/walle_arm_v11.expected.json
```
