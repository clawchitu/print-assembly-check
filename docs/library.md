# 标准件库

`src/pac/library/`：按名字买的件，每个有尺寸、出处和一个 STEP。现在有内六角圆柱头螺丝（M2、M2.5、M3）和圆柱销（Φ2、Φ2.5、Φ3）。

| 文件 | 是什么 |
|---|---|
| `table.json` | 尺寸表，手写。每个数写 `value`、`source`、`range` 和 `ref`（在哪看到的，指到 `sources` 里的一条）。只用来画的（内六角的对边和深、销倒角的长）在 `draw`，出处在 `draw_ref` |
| `make.py` | 照表画 STEP。`uv run python -m pac.library.make` 重出全部，写 `step/` 和 `files.json`（文件指纹），这两样不要手改 |

用法：`pac.library.items()["iso4762-m3x8"]`，`.size` 直接放进装配包的 `standard_parts`，`.part()` 是 `parts` 里的那一行（另外给它 `file`，摆到位的那一份）。

## 规矩

- **每个数都有出处。** 标准原文要买，这里看的是别人抄出来的表，出处写的就是那张表，不写成标准本身。只在一个网站上看到的，备注里会带「只有这一个网站」。
- **没有依据的不写数。** 例如销倒角的斜度没查到，就不写 `tip_chamfer`，只在备注里说画的是示意。
- 商品页的数算 `estimated`，不写 `range` 的，引擎用到它就报未查。卡尺量过的写 `measured`，备注里写哪天、量了几个。
- `range` 按标准的公差写，判断按最坏的一端算。螺丝头按最大的滚花头（M3 是 5.68，不是 5.5）画，旁边的空按它查。
- 螺丝的 `length` 连头：M3×8 是 11。
- 两个来源对不上：查清楚再写。例如 fasten.it 的表里 M2.5 的头高最小 2.66，比最大的 2.5 还大，是印错了，那一格没用它。

## 加一个件

在 `table.json` 加一组，要新的形状就在 `make.py` 的 `SHAPES` 里加一个画法，重出，跑 `uv run --group dev pytest tests/test_library.py`。
