# 考题：小布右手第 14 步（左内连杆 + 左 A 销）

来自 小布同学（xiaobu-robot，https://github.com/clawchitu/xiaobu-robot）的 CAD 代码，
这些文件由作者按 Apache-2.0 放在本仓库，只覆盖这里的文件；舵机、螺丝、销都是自己按尺寸画的示意件，不是厂家模型。详见 `THIRD_PARTY_NOTICES.md`。

- 状态：手掌 v3（2026-12-13，盘 8c）、夹爪张开 30 mm、第 13 步刚装完。
- 坐标：walle `cad/stage1/arm.py` 的手部设计坐标（X 夹爪张开方向，Y 往前，Z 沿手腕轴、手背朝上）。左 A 销轴在 (−6.0, 22.2)。
- 文件：第 13 步装好的件（手掌、夹爪舵机、舵盘、舵盘中心螺丝、舵机耳朵螺丝、右内连杆、右内连杆螺丝）+ 第 14 步的两件（左内连杆、销）。
- `walle_commit`（cf47a27）是小布的本地开发仓库 walle 的提交号，在公开的 xiaobu-robot 里查不到；公开仓库是从它同步出去的。
- 重新导出（只读 walle，不写它）：

```
python tools/export_walle_step14.py <walle 的目录> fixtures/walle_step14
uv run python tools/rehash.py fixtures/walle_step14     # 确认文件就是要的那一版以后再跑
```

`geometry.json` 是导出时顺手记下的 arm.py 原始数字，给人核对用，引擎不读。
