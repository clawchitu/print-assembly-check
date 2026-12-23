---
name: print-assembly-check
description: 3D 打印的件切好、画好之后，打印之前，用 pac 在电脑里把它们装一遍，找出装不上、压不动、螺丝不对、工具伸不进、顺序堵死的地方。用户给了一套 STEP（或刚用 CAD 代码做出来的几个件）、问「装不装得上」「切得合不合理」「先装哪个」时用。只有 STL、只问强度或打印参数时不用。
---

# 打印之前先装一遍

`pac` 读一个文件夹：每个件一个 STEP，加一份 `assembly.json`（尺寸、孔、装配先后），一步一步查。结论只有三种：通过、不通过、未查。

**说明是你写的，说明写错，结论就跟着错。** 时间主要花在把孔的位置和先后写对上。

## 怎么叫它

有 MCP 就用 `check_assembly`；没有就用命令行：

```bash
pac features 某个件.step          # 列出孔、轴、平面：位置、方向、直径、哪头通
pac check 文件夹 --no-images      # 查全部；--step 5 只查第 5 步
pac compare 之前的报告 之后的报告
```

没有 `pac` 这个命令的，照 [README 的「五分钟跑起来」](https://github.com/clawchitu/print-assembly-check#五分钟跑起来)取一份仓库，在里面用 `uv run pac …`。`pac check` 的退出码：0 全部通过，1 有不通过，2 有未查，3 说明写错（会说错在哪一行），4 程序出错。
字段的完整写法：[assembly-format.md](https://github.com/clawchitu/print-assembly-check/blob/main/docs/assembly-format.md)。用到哪种写法再去查哪一节，不用从头读。

## 做法

1. **摆位置。** 每个件的 STEP 坐标就是装好以后的位置，同一个坐标系。没摆好的先摆好再导出。买来的件、螺丝也要有模型；没有就按规格画一个（螺丝：杆加圆柱头，`kind` 写 `standard`；M2–M3 常见的在[标准件库](https://github.com/clawchitu/print-assembly-check/blob/main/docs/library.md)里有尺寸和模型）。照实物画不准的写 `"model": "schematic"`。
2. **量孔。** 对每个件跑 `pac features`，孔的两头、直径从那里抄，不要目测；只有 `thread` 的孔写公称直径（M3 写 3，不管画成多大）。同一根轴上宽窄两段是两个孔；螺丝头坐的沉孔不用写。
3. **写先后。** 一步一个动作：底座用 `state`，放件用 `place`（写 `path.dir`，从哪个方向放），拧螺丝、压销、压铜螺母用 `insert`。底下的孔装的时候看不见、又怕件跑偏的，在前面加一步 `hold`，`insert` 里写 `"aligned_by": ["hold 那步的 id"]`，它查不扶时会偏多少。件压着下一步的，先后要照真的来。
4. **跑，先看退出码 3 的报错改说明，再看结论。**
5. **核对「资料对不上」。** 说孔没找到、直径不对、方向反了的，多半是说明抄错。先回去量，确认是件的问题才报给用户。
6. **报给用户。** 见下。

## 最小的例子

盖板用一颗 M3×8 自攻拧到底座上（底座在 z 0–10，盖板 10–13，螺丝头朝上）：

```json
{
  "schema": "pac.assembly/2", "name": "盖板", "units": "mm",
  "parts": {
    "base": {"file": "base.step", "sha256": "…", "kind": "printed", "label": "底座"},
    "lid": {"file": "lid.step", "sha256": "…", "kind": "printed", "label": "盖板"},
    "screw": {"file": "screw.step", "sha256": "…", "kind": "standard", "label": "螺丝", "spec": "m3x8"}
  },
  "standard_parts": {"m3x8": {
    "diameter": {"value": 3.0, "source": "drawing"}, "length": {"value": 11.0, "source": "drawing"},
    "head_diameter": {"value": 5.5, "source": "drawing"}, "head_height": {"value": 3.0, "source": "drawing"}}},
  "tools": {"driver": {"label": "六角螺丝刀", "diameter": {"value": 4, "source": "estimated"}, "reach": {"value": 60, "source": "estimated"},
    "straight": true, "socket": false, "handle_diameter": {"value": 20, "source": "estimated"}}},
  "holes": [
    {"id": "lid.a", "part": "lid", "label": "盖板的过孔", "from": [0, 0, 13], "to": [0, 0, 10], "diameter": 3.4, "fit": "loose"},
    {"id": "base.a", "part": "base", "label": "底座的底孔", "from": [0, 0, 10], "to": [0, 0, 0], "diameter": 2.6, "fit": "self_tap"}
  ],
  "steps": [
    {"id": "1", "action": "state", "installed": ["base"]},
    {"id": "2", "action": "place", "part": "lid", "path": {"dir": [0, 0, -1], "approach_mm": 30}},
    {"id": "3", "action": "insert", "part": "screw", "axis": {"point": [0, 0, 13], "dir": [0, 0, -1]}, "through": ["lid.a", "base.a"], "tool": "driver"}
  ]
}
```

- 例子里的螺丝刀没量过，所以写 `estimated`，「工具够不够得着」会是未查；用户量了再改成 `measured`。
- `sha256` 是那个 STEP 文件的。重新导出过就要重算。用脚本生成 `assembly.json`，别手抄。
- `from` 是装的时候先到的那一头；`through` 按先后写；`length` 连螺丝头一起算。
- `fit`：`loose` 过孔、`slip` 滑、`tight` 紧、`self_tap` 自攻、`thread` 金属螺纹、`heat_set` 压铜螺母的孔。
- 铜螺母当一根销，先 `insert` 进打印件的 `heat_set` 孔；后面拧螺丝，`through` 写铜螺母自己的 `thread` 孔。
- 一圈几颗一样的螺丝用 `repeat`。先装成一摊再整个装上去的，用 `in` 和 `join`。插头用 `connect`。

## 不许编

- 尺寸凭什么知道的，照实写 `source`：`measured` 量的、`drawing` 图纸、`model` 模型上的、`estimated` 估的。估的又没写 `range`，那一项会报未查，这是对的，不要改成 `measured` 去换通过。
- 不知道件靠什么固定，就别写 `secured_by`，更别用 `state` 写「已经装好」。只有用户确认了才写。
- 「没画进来的东西」（线、密封圈、弹簧）写进 `not_drawn`：`by` 写 `ai`，`parts` 写每个件的 sha256，`items` 列出来；说「没有」要等用户确认。
- 不要为了让它通过去改界限、改孔径、删步骤。

## 怎么报给用户

- 先说不通过的：哪一步、哪几个件、差多少毫米、怎么改（报告里有）。
  - 「装不上」：要改。
  - 「难装」「余量小」「拆不出」：看是哪一条。螺丝刀够不着、尺寸偏了会撞上的，照要改来说（换工具、改先后或改件）；只是要用手扶、偏紧、以后拆不下来的，说成提醒。
  - 「留不住」：先问用户这个件靠什么固定（卡扣、胶、后面的螺丝），确实没有才叫他改件。
  - 「资料对不上」：说明和模型不一致，先查自己写的。
- 能改件就给出新的尺寸，改完重跑，用 `pac compare` 证明变好了、没带坏别的。
- 再说未查的，挑要紧的：装的时候看什么、要用户量哪个数。每颗螺丝都会有「视线」「打印后的松紧」两条未查，用铜螺母的还会多出「顶出」「找孔」「取不取得出来」，提一句就行，不用一条条列；但「找孔」里写着要靠手找、件会滑开的，要说。
- **未查不是通过，也不是有问题。** 不要说「全部没问题」，除非退出码是 0。
- 说明里哪些是你猜的，说清楚。

## 它不查的，要你自己看

转着装、斜着装、卡扣弯不弯得过去、胶和磁铁的力、强度、手伸不伸得进、线会不会被夹。这些地方自己看一眼模型，和引擎的结论分开说。引擎说通过的，也想一想你写的先后是不是真的装得出来。
