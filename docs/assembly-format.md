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
- 写成对象时 `value`、`source` 都要有，`value` 大于 0。
- `value` 离 `range` 最近的一端不能超过 `value` 的 10%：差这么远多半是抄错了行。真差这么多，就把实测值写成 `value`。
- 只写一个数字等于 `{"value": 数字, "source": "model"}`。

## 字段

| 字段 | 说明 |
|---|---|
| `schema` | 固定 `"pac.assembly/1"` |
| `name`、`units`、`frame`、`source` | 名字、单位（mm）、坐标说明、出处 |
| `parts.<名>` | `file`、`sha256`（必须有，对不上就算版本不对）、`kind`（printed / bought / standard）、`label`（中文名）、`spec`（标准件规格名） |
| `standard_parts.<规格>` | 标准件尺寸：销要有 `diameter`、`length`（总长；螺丝连头一起算）。引擎会拿它核对 STEP。可以有 `tip_chamfer` |
| `tools.<名>` | 工具：`diameter`（能伸进孔的最大直径）、`reach`（能伸多长） |
| `holes[]` | 每一段孔一条：`id`（固定编号，改版后不变）、`part`、`label`、`from`/`to`（孔轴两端的坐标，`from` 是装入时先到的那头）、`diameter`、`fit`（设计意图：tight 紧 / slip 滑 / loose 松 / self_tap 自攻螺丝咬进去）、`purpose`。**同一个零件、同一根轴上的两段孔要分成两条。** 螺丝头坐的沉孔不要写进来，配合是按进孔的那一段最粗处算的 |
| `fit_rules` | 配合分类的界限（直径间隙，mm）：`tight_max_clearance` 默认 0.05、`slip_max_clearance` 默认 0.4；允许的过盈（直径，mm）：`tight_max_interference` 默认 0.1、`self_tap_max_interference` 默认 0.7，超过就算压不进 |
| `steps[]` | 装配步骤，按顺序，见下。`id` 会用在图片文件名里，只能有字母、数字、`.`、`_`、`-`，最长 64 个；只差大小写算重复 |
| `notes[]` | 给人看的备注，原样进报告 |

## 步骤

| action | 意思 | 字段 |
|---|---|---|
| `state` | 某一步结束时已经装好的件。列进来就算固定，能当挡块；会动的件不要列 | `installed: [零件名]` |
| `place` | 把一个件放到位 | `part`，可以有 `secured_by`（写了靠什么固定，比如「卡扣」；不写就算会动的件，不当挡块：没有销或螺丝把它连到固定件上的，当它不存在；连着的，要靠它挡住时定位报未查。确实装牢的要写） |
| `hold` | 扶住一个件、保持孔对位（几根销都靠它时，每根各算一遍，取最差的） | `part`、`for_holes: [孔 id]`（这个件在同一根销上的别的孔也会一起查） |
| `insert` | 沿一根轴把销（或螺丝）压进去 | `part`、`axis: {point, dir}`（`dir` 是压入方向）、`through: [孔 id，按先后]`、`approach_mm`（从入口上方多远开始查，必须大于 0，默认 20）、`aligned_by`（靠哪一个 hold 步骤对位，可以写几个）、`removal_tool`（顶出用的工具名） |

一个大步骤拆成几个动作时用同一个前缀：`14a`、`14b`、`14c`。检查时 `step="14"` 查这三个，`step="14c"` 只查一个。

## 会被直接拒绝的写法

有不认识的字段（多半是拼错了）；`units` 不是 `"mm"`；`file` 在包外面、是绝对路径或带 `..`；`fit` 不在上面四种里；`dir` 是零向量；`through` 是空的或没按销先后穿过的顺序写；孔的 `from`→`to` 和压入方向相反或不平行；`approach_mm` 不是正数；`hold` 没写 `for_holes`；`aligned_by` 指向的不是前面的 hold 步骤，或那一步扶的孔不在 `through` 里；销要穿的件、要扶的件还没装；同一个件装两次；同一个键写了两遍；`spec`、`removal_tool` 指向表里没有的东西；有零件没有哪一步装它。

一次压几颗销或螺丝时，每颗单独一个 STEP、单独一个 `insert` 步骤。

## 版本

`sha256` 是「这份说明对的是哪一版文件」。文件换了而说明没改，用到这个文件的检查全部报未查，别的照查。
确认文件确实是新的那一版以后，用 `tools/rehash.py` 更新。
