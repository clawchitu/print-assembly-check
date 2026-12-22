# 只查这一步（pac serve）

口令、只听本机、出错写法照 [serve.md](serve.md)。步骤、尺寸、齿轮这些字段和 [assembly-format.md](assembly-format.md) 同名的，意思也一样。

拼装页把整张台面交过来，说查第几步。引擎把每件按它的位置写成新 STEP，拼成一个普通的装配包，再像 `pac check <包> --step 3` 那样查。查的是同一段代码、同一份文件，所以结论和命令行一样；没证明的照旧报未查。

## 请求

| 请求 | 回什么 |
|---|---|
| `POST /api/checks`，内容 `{"table": …, "step": "3", "lane": "drag"}` | 202 和一个任务 |
| `POST /api/tables`，内容 `{"table": …}` | 200，马上回。只看台面、不查碰撞：`{"steps": {"3": {"key", "missing", "holes", "after"}}}`，每一步一份。用来先知道该问什么、哪些结果还算数 |
| `GET /api/jobs/<id>` | 任务，和读零件的一样，`status` 多一种 `cancelled` |
| `POST /api/jobs/<id>/cancel` | 任务。已经结束的不变 |
| `GET /api/checks/<key>` | 这一步的结果 |
| `POST /api/packages`，内容 `{"table": …}` | 202 和一个任务；做完后 `GET /api/packages/<key>.zip` 是整个装配包 |
| `POST /api/samples/walle_step14` | `{"jobs": […], "table": …}`：九个件直接开始读，不用上传；`table` 是和手写装配包同样内容的台面。只有从仓库里跑才有，不然 404 |

查的任务多这几个字段：`kind`（`"check"`）、`step`、`lane`、`key`（这一步的指纹，取结果用）、`keys`（台面上每一步现在的指纹，`{"1": "…", "2": "…"}`）。查过的指纹再交，直接是 `done`。

## 台面（pac.table/1）

```json
{"schema": "pac.table/1", "name": "我的夹爪",
 "instances": [
   {"id": "palm",  "file": "bf79…", "pose": [1,0,0,0, 0,1,0,0, 0,0,1,0], "label": "手掌", "kind": "printed"},
   {"id": "link",  "file": "bb6e…", "pose": […], "label": "左内连杆", "kind": "printed"},
   {"id": "pin_a", "file": "848e…", "pose": […], "label": "左 A 销", "kind": "standard"}],
 "steps": [
   {"id": "1", "action": "state", "installed": ["palm"]},
   {"id": "2", "action": "place", "part": "link", "way": {"dir": [0,0,-1], "approach_mm": 20}},
   {"id": "3", "action": "insert", "part": "pin_a", "shaft": "s1", "way": {"dir": [0,0,-1]}, "hold": ["link"],
    "fits": {"palm/h2": "tight", "link/h1": "slip", "palm/h3": "tight"}}]}
```

- 件：和 [features-format.md](features-format.md) 的「文件、件、姿态」一样，`file` 是文件指纹（sha256 全长），`pose` 是零件坐标到台面的 3×4 矩阵，按行写，mm，双精度原样交，不要取整。只收刚体（不缩放、不镜像，误差 1e-6 以内）。同一个文件装两次就写两个件，`id` 不同。`id` 只用字母、数字、`.`、`_`、`-`，最长 64。`kind` 不写算 `printed`。
- 步骤的 `id` 用 `"1"`、`"2"`……，改了顺序也不要换号，`steps` 的先后就是装的先后。
- 件上的 `mates`、`open` 可以照样留着：引擎不看，也不进结果。别的网页自己的东西放在步骤或件的 `page` 里，同上。引擎只按 `pose` 查，不分人摆的还是吸上的。
- 还没装的件照样可以交，没有哪一步用到的不进装配包。

### 除了轴线和朝向，引擎还要这些

| 要什么 | 写在哪 | 不写会怎样 |
|---|---|---|
| 底座：别的件往它上面装、自己没有步骤的那件 | 第一步 `state` | 400，写明是哪一步 |
| 这一步是放一个件，还是压销、拧螺丝 | `action`：`place` / `insert` | 400 |
| 从哪边进 | `way.dir`，件往哪边走（台面坐标）。`insert` 的要和轴平行 | `place` 的路线报未查；`insert` 列进 `missing` |
| 从多远开始 | `way.approach_mm` | 20。再往外引擎也会查到所有件之外 |
| 用件上哪根轴 | `insert` 的 `shaft`，特征号 | 列进 `missing` |
| 每个孔的松紧 | `fits`，`件/特征号`：`tight` 压紧、`slip` 能转、`loose` 过孔、`self_tap` 自攻、`heat_set` 铜螺母，螺纹写 `{"fit": "thread", "diameter": 3}` | 列进 `missing`，靠它的几条（配合、压不压得动、找孔、顶出）未查，别的照查。想要紧还是松只有人知道，引擎只在 `suggest` 里给个猜的 |
| 压销时手扶着哪几件 | `insert` 的 `hold` | 当没扶，`inputs[]` 里写 `default`。没固定的件上的孔可能对不准，多半报未查或难装 |
| 放好的件靠什么固定（卡扣、胶） | `place` 的 `secured_by` | 当它会动，不能当挡块 |
| 销和螺丝的实际尺寸 | 件的 `size`：`diameter`、`length`、`head_diameter`……，写法见装配包的「尺寸怎么写」 | 按画的直径和长度，来源记 `model` |

销穿过哪些孔不用网页说：引擎按位置找，网页只点了一个也会全找出来。

`tool`、`removal_tool`（配台面顶层的 `tools`）、`with`、`located_by`、`in`、`join`、`hold` 和 `connect` 步骤、`fit_rules`、`rules`、`gears`、`stackups` 也收，写法和装配包一样，网页第一版可以不用。

### 每个输入从哪来

步骤和件都可以写 `from`，说自己的哪个字段是怎么定的：`{"way": "guess", "fits.palm/h2": "person", "size.diameter": "data"}`。三种：`person` 人选的，`guess` 网页猜的，`data` 资料里的（图纸、规格表）。没写的算 `unsaid`，没说。

- 来源不改变怎么查，也不会把猜的当成确认过：照样查，但结果里写明每一条靠了哪些猜的值（`inputs[]`、`guessed[]`）。引擎自己取的默认值（从 20 mm 外开始、按画的直径）记 `default`。
- 有猜的，报告的一句话结论（`headline`）后面就写明「有 N 处是猜的，没有人确认」，`notes` 里列出是哪几处。导出的装配包也带着（`guessed`），另跑 `pac check` 一样写在结论后面。
- **装入方向是猜的（`way` 标 `guess`）又走不通时**，引擎再试别的方向：放的件试反方向、它自己的孔轴和面的朝向、台面的 X/Y/Z，最多 12 个、30 秒；销试从另一头进。有一个走得通，「放得进去吗」这一条就报未查，写明「从猜的方向进不去，从某方向可以」，方向在 `other_ways[]` 里，换上再查一次。都不行也报未查，写明试过几个方向：试不通不等于没有路。只有到位以后就和别的件重叠，才报装不上：那从哪边进都一样。人选的方向走不通，照旧报从这个方向放不进去。
- 尺寸另有自己的 `source`（实测、图纸、模型、估的），那个会影响判断：估的又没写范围，相关项报未查。

## 结果（pac.check/1）

| 字段 | 说明 |
|---|---|
| `schema`、`key`、`step`、`engine` | |
| `report` | `pac.report/2`，只含这一步，`step_filter` 就是它。结论看 `overall` 和 `items[]`，原因看 `summary`、`reason`，撞在哪看 `where`、`anchors[]`（台面坐标）。`inputs`、`items` 里的件号就是网页交的 `id`，孔号是 `件/特征号`；同一个孔第二根销再用时是 `件/特征号~步骤号`。没有剖面图。缺装入方向或轴时是 `null`，页面写未查 |
| `assembly` | 这次查用的装配说明（`pac.assembly/2`），用来把孔号、动作号换成人话。`report` 是 `null` 时它也是 |
| `other_ways[]` | 猜的方向走不通、另外找到的：`dir`、`text`。没有就是空的 |
| `missing[]` | 缺什么：`step`、`need`（`fit` / `way` / `shaft`）、`instance`、`feature`、`text` 一句话 |
| `holes[]` | 引擎找到这根销穿过的孔，按先后：`instance`、`feature`、`certain`、`drawn_diameter`、`fit`（没填是 `null`）；`gap_mm` 孔径减轴径，按引擎实际用的尺寸；`suggest` 猜的松紧 `{"fit", "text"}`，看不出是 `null`；`secured` 到这一步时这件固定住了没有；`held` 这一步有没有扶着它 |
| `inputs[]` | 这一步用到的每个输入：`ref`（比如 `steps.3.way`、`steps.3.fits.palm/h2`、`instances.pin_a.size.diameter`）、`value`、`from`、`items` 靠它的问题号。前面的步里影响到这一步的也在里面 |
| `guessed[]` | `inputs` 里 `from` 是 `guess` 的 `ref`。不是空的，页面要写「有 N 处是猜的」；每条问题卡按 `items` 对 |
| `after[]` | 这一步的结果靠前面哪几步 |

- 任务 `done` 只表示有结果，不表示通过。
- 有 `hold` 的步骤在报告里是两个动作：`3a` 扶、`3b` 压，问题号跟着是 `3b.removal`。`report.actions` 里都有。
- 前面有没填全的步，照样查这一步：没填全的那件只当放在那里、没固定。

## 改了前面的步

**看指纹，不用自己推。** 指纹包含这一步以前（和它自己）、同一摊上的全部件、位置、松紧、顺序，还有引擎版本。每次交台面都会回所有步的 `keys`：和手上结果的 `key` 相同，结果还算数；不同，变回未查。所以：

- 改后面的步，前面的结果不变。撤销回去，指纹也回到原来的，结果马上就有。
- `after` 现在就是前面所有装上了件的步：装好的件都可能挡路，没有证明不相干以前不缩小。它只用来跟人解释。
- 整摊一起挪，坐标变了指纹就变。所以位置和 `way.dir` 一律按相对底座的交：只挪整摊时原样再交上次的数，指纹不变。
- 只查到这一步为止，所以报告里没有「后面还要装什么」，报告号也和查整套的不同，不要拿来比；要比就比每一条的结论。写了 `gears`、`stackups` 的，按整张台面算指纹。

## 取消和时间

- 同一个 `lane` 只认最后一次：新的一到，旧的不管在排队还是在查，都变 `cancelled`，1 秒内不再占机器。拖动用一个（比如 `drag-` 加这个页面的随机数），补查别的步各用各的，互不影响。不写 `lane` 就不会被顶掉。
- 同时只查一步，别的排队；读零件另有进程，不受影响。
- 查一个动作，右臂（92 个件）最慢 9.4 秒，读零件和写报告在内；多数 1–4 秒。上限 120 秒，到了是 `failed`，写明超时，网页当未查。
- 引擎没有「查了百分之几」，只有 `seconds`。

## 出错

| 状态码 | 什么时候 |
|---|---|
| 400 | 台面写错了：不认识的字段、不是刚体、步骤互相矛盾、`step` 不存在。`error` 写明哪一处。照装配包写法收的几样（`tools`、`gears`……）写错了，要到查的时候才知道：任务是 `failed`，`error` 写明 |
| 409 | 有零件没传、还没读完，或者读了不能用：多一个 `parts`，列出 `sha256` |
| 413 / 429 | 台面超过 5 MB / 排队太多 |
| 404 | 没有这个任务或结果。服务重开后任务没了，结果还在 |

## 拼装页由谁端出来

`pac serve` 端 `web/` 打好的包（`web/dist`，从仓库里跑、打过包才有）。这时上传页挪到 `/upload`，启动时打开的也还是它；拼装页在 `/assemble#key=…`。没打过包，`/` 就是上传页。页面文件不用口令，里面没有用户的东西；`/api/` 照旧要。别的网址连不上，也不会放开。网页要配合两处：

- 口令在 `#key=` 里，和报告页的 `#问题号` 用的是同一个位置。页面要在路由之前取走、从地址里去掉，存 `sessionStorage`。
- 不能连外网，也不能用 `eval`。meshopt 解码要 WebAssembly，已单独放开（`wasm-unsafe-eval`）。

## 猜松紧的界限

只在引擎里（`src/pac/table.py`）。`gap_mm` 在 −0.1 到 −0.02 之间猜压紧，大于 0.05 到 0.4 猜能转，大于 0.4 猜过孔；界限跟着台面的 `fit_rules` 走。其余回 `null`，要问人：画得一样大的看不出来；孔小 0.1 以上的，自攻、螺纹、铜螺母都可能。

## 怎么算做对

右臂的件各自转到别的位置，用台面摆回来，每个动作单独查，和手写装配包查整套时的同一个动作逐条比：状态、分类、量到的数（0.01 mm）、界限、挡路的件、给的办法都相同。`uv run python tests/laid_out.py --compare fixtures/walle_arm_new`，要五分钟；第 14 步的样例在测试里每次都比。齿轮和估的尺寸那几条不比：台面这次没带那两张表。
