# 装配包格式（pac.assembly/2）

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
| `schema` | `"pac.assembly/2"`。旧的 `"pac.assembly/1"` 照样能读，结果一样，只是不认标了「/2」的字段 |
| `name`、`units`、`frame`、`source` | 名字、单位（mm）、坐标说明、出处 |
| `version`（/2，可以不写） | `name` 这一版叫什么，`note` 可以不写 |
| `plan[]`（/2，可以不写） | 整套装配的全部步骤，按顺序：`id`、`name`，可以有 `desc`。见「完整计划」 |
| `patterns.<名>`（/2，可以不写） | 一组偏移 `[[x, y, z], …]`，至少两个。见「成组的螺丝」 |
| `parts.<名>` | `file`、`sha256`（必须有，对不上就算版本不对）、`kind`（printed / bought / standard）、`label`（中文名）、`spec`（标准件规格名） |
| `standard_parts.<规格>` | 标准件尺寸：销要有 `diameter`、`length`（总长；螺丝连头一起算）。引擎会拿它核对 STEP。可以有 `tip_chamfer` |
| `tools.<名>` | 工具：`diameter`（能伸进孔的最大直径）、`reach`（能伸多长） |
| `holes[]` | 每一段孔一条：`id`（固定编号，改版后不变）、`part`、`label`、`from`/`to`（孔轴两端的坐标，`from` 是装入时先到的那头）、`diameter`、`fit`（设计意图：tight 紧 / slip 滑 / loose 松 / self_tap 自攻螺丝咬进去）、`purpose`。**同一个零件、同一根轴上的两段孔要分成两条；两条写到同一段孔上会报不通过。** 螺丝头坐的沉孔不要写进来，配合是按进孔的那一段最粗处算的 |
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

## 成组的螺丝

法兰上一圈四颗一样的螺丝，孔和步骤各写一条，加 `repeat`（只有 /2 认）：

```json
"patterns": {"flange4": [[8, 0, 0], [0, 8, 0], [-8, 0, 0], [0, -8, 0]]},
"parts": {"screw#1": {"file": "screw_1.step", "sha256": "…", "spec": "m3x10"}, "screw#2": {}, "screw#3": {}, "screw#4": {}},
"holes": [{"id": "cover.m3", "part": "cover", "from": [0, 0, 10], "to": [0, 0, 7], "diameter": 3.4, "fit": "loose", "repeat": "flange4"}],
"steps": [{"id": "24c", "action": "insert", "part": "screw", "repeat": "flange4", "through": ["cover.m3"], "axis": {"point": [0, 0, 10], "dir": [0, 0, -1]}}]
```

- 坐标写中心（或任意一颗）的，每个偏移加上去就是一颗。读进来时展开成 `24c#1`、`24c#2`……，孔是 `cover.m3#1`……，零件是 `screw#1`……。每颗要有自己的 STEP，摆在自己的位置上。
- `repeat` 只能写在 `holes` 和 `insert` 上。成组的 `insert` 穿过的孔也都要写同一个 `repeat`。孔在每颗自己的件上时（比如每颗一个螺母），`part` 写不带 `#` 的名字。
- `hold` 的 `for_holes` 写 `cover.m3` 就是四个孔都算；别的步骤要用其中一个，写 `cover.m3#2`。
- `--step 24c` 查四颗，`--step "24c#2"` 只查一颗。

## 能写、但本版还不会查的

这些字段 /2 已经认，写了不会被拒绝，但引擎还不会按它判。用到它们的动作整条报未查，写明用了哪一样；顶层的几张表没查也会写进「整套为什么不是通过」。以后哪个版本会查了，就从这里拿掉。

- 顶层：`rules` 间隙类的界限、`gears` 哪两件是一对齿轮、`stackups` 估的尺寸带动哪些件。
- 动作：`join` 把装好的一摊并进来、`orient` 这一步怎么摆、`connect` 插插头。
- 步骤：`in` 在哪一摊上做、`tool` 拧它的工具、`with` 跟着一起上的垫片（写了就算这一步装上）、`path` 从哪边放、`located_by` 靠哪些件定位、`hold` 的 `mode`（`carry` 是托着重量），和新动作用的 `sub`、`gravity`、`plug`、`to`、`port`。
- 孔：`fit` 的 `thread` 金属螺纹、`heat_set` 热熔铜螺母的孔；`modelled: false` 模型里没画的孔。
- 零件的 `model`：`exact`、`envelope` 比实物大的包络、`schematic` 示意。
- 标准件的螺丝头、垫片、插头尺寸；工具的 `straight`。

例子见 `fixtures/walle_arm_new/`：一条机器人手臂，92 个件，28 步。

## 完整计划

`steps` 只写要检查的动作，`plan` 写整套装配一共有哪些步骤。写了，报告才能说「共 28 步，查了 1 步」；不写，总步数就是未知，整套不会算通过。

```json
"plan": [{"id": "13", "name": "装右内连杆"}, {"id": "14", "name": "装左内连杆", "desc": "放上去，压一根销"}]
```

- `steps` 里每个动作（包括 `state`）要正好属于计划里的一步：号相同，或者步骤号以数字结尾、动作号是它加字母（`14` 对 `14a`、`14b`；`1` 不对 `14a`）。
- 计划里有、`steps` 里没写的步骤，报告里是未查。只写了 `state` 的也是未查。

## 会被直接拒绝的写法

有不认识的字段（多半是拼错了）；`units` 不是 `"mm"`；`file` 在包外面、是绝对路径或带 `..`；`fit` 不在上面几种里；`dir` 是零向量；`through` 是空的或没按销先后穿过的顺序写；孔的 `from`→`to` 和压入方向相反或不平行；`approach_mm` 不是正数；`hold` 没写 `for_holes`；`aligned_by` 指向的不是前面的 hold 步骤，或那一步扶的孔不在 `through` 里；销要穿的件、要扶的件还没装；同一个件装两次；同一个键写了两遍；`spec`、`removal_tool` 指向表里没有的东西；有零件没有哪一步装它；两个零件用同一个文件；`plan` 是空的、号重复，或者有动作不属于计划里的任何一步、属于两步，或者 `steps` 的先后和计划相反；`repeat` 指向没有的偏移组、偏移组没人用、少于两个或有两个相同、同一个号既成组又单独写、写在别的动作上，或者穿过的孔没有一起成组；成组以后图片会重名（同时有成组的 `24c` 和手写的 `24c-1`）。

一次压几颗销或螺丝时，每颗单独一个 STEP、单独一个 `insert` 步骤。

## 版本

`sha256` 是「这份说明对的是哪一版文件」。文件换了而说明没改，用到这个文件的检查全部报未查，别的照查。
确认文件确实是新的那一版以后，用 `tools/rehash.py` 更新。
