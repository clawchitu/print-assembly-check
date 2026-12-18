# 装配包格式（pac.assembly/1）

一个装配包 = 一个文件夹：每个零件一个 STEP（已经摆在装好后的位置，同一个坐标系）+ 一份 `assembly.json`（装配说明）。
引擎只读这个文件夹。例子见 `fixtures/walle_step14/`。

## 尺寸怎么写

凡是要拿来判断的尺寸，都写成：

```json
{"value": 2.0, "source": "drawing", "range": [2.002, 2.008], "note": "..."}
```

- `source`：`measured` 实测 / `drawing` 图纸 / `model` 模型里的设计值 / `estimated` 估的。
- `range`：可能的范围。判断按最坏的一端算。**估的又没写范围的，相关项报未查（要复测）。**
- 只写一个数字等于 `{"value": 数字, "source": "model"}`。

## 字段

| 字段 | 说明 |
|---|---|
| `schema` | 固定 `"pac.assembly/1"` |
| `name`、`units`、`frame`、`source` | 名字、单位（mm）、坐标说明、出处 |
| `parts.<名>` | `file`、`sha256`（必须有，对不上就算版本不对）、`kind`（printed / bought / standard）、`label`（中文名）、`spec`（标准件规格名） |
| `standard_parts.<规格>` | 标准件尺寸：销要有 `diameter`、`length`，可以有 `tip_chamfer` |
| `tools.<名>` | 工具：`diameter`（能伸进孔的最大直径）、`reach`（能伸多长） |
| `holes[]` | 每一段孔一条：`id`（固定编号，改版后不变）、`part`、`label`、`from`/`to`（孔轴两端的坐标，`from` 是装入时先到的那头）、`diameter`、`fit`（tight / slip / loose，设计意图）、`purpose`。**同一个零件、同一根轴上的两段孔要分成两条。** |
| `fit_rules` | 配合分类的界限（直径间隙，mm）：`tight_max_clearance` 默认 0.05、`slip_max_clearance` 默认 0.4 |
| `steps[]` | 装配步骤，按顺序，见下 |
| `notes[]` | 给人看的备注，原样进报告 |

## 步骤

| action | 意思 | 字段 |
|---|---|---|
| `state` | 某一步结束时已经装好的件 | `installed: [零件名]` |
| `place` | 把一个件放到位 | `part` |
| `hold` | 扶住一个件、保持孔对位 | `part`、`for_holes: [孔 id]` |
| `insert` | 沿一根轴把销（或螺丝）压进去 | `part`、`axis: {point, dir}`（`dir` 是压入方向）、`through: [孔 id，按先后]`、`approach_mm`（从入口上方多远开始查，默认 20）、`aligned_by`（靠哪一个 hold 步骤对位）、`removal_tool`（顶出用的工具名） |

一个大步骤拆成几个动作时用同一个前缀：`14a`、`14b`、`14c`。检查时 `step="14"` 查这三个，`step="14c"` 只查一个。

## 版本

`sha256` 是「这份说明对的是哪一版文件」。文件换了而说明没改，用到这个文件的检查全部报未查，别的照查。
确认文件确实是新的那一版以后，用 `tools/rehash.py` 更新。
