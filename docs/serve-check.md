# 只查这一步（pac serve）：接口草案

状态：先定接口，还没实现。口令、只听本机、出错写法照 [serve.md](serve.md)。步骤、尺寸、齿轮这些字段和 [assembly-format.md](assembly-format.md) 同名的，意思也一样。

拼装页把整张台面交过来，说查第几步。引擎把每件按它的位置写成新 STEP，拼成一个普通的装配包，再像 `pac check <包> --step 3` 那样查。查的是同一段代码、同一份文件，所以结论和命令行一样；没证明的照旧报未查。

## 请求

| 请求 | 回什么 |
|---|---|
| `POST /api/checks`，内容 `{"table": …, "step": "3", "lane": "drag"}` | 202 和一个任务 |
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
| 底座：别的件往它上面装、自己没有步骤的那件 | 第一步 `state` | 400，写明是哪一件 |
| 这一步是放一个件，还是压销、拧螺丝 | `action`：`place` / `insert` | 400 |
| 从哪边进 | `way.dir`，件往哪边走（台面坐标）。`insert` 的要和轴平行 | `place` 的路线报未查；`insert` 列进 `missing` |
| 从多远开始 | `way.approach_mm` | 20。再往外引擎也会查到所有件之外 |
| 用件上哪根轴 | `insert` 的 `shaft`，特征号 | 列进 `missing` |
| 每个孔的松紧 | `fits`，`件/特征号`：`tight` 压紧、`slip` 能转、`loose` 过孔、`self_tap` 自攻、`heat_set` 铜螺母，螺纹写 `{"fit": "thread", "diameter": 3}` | 列进 `missing`。间隙多大引擎会量，但想要紧还是松只有人知道 |
| 压销时手扶着哪几件 | `insert` 的 `hold` | 没固定的件上的孔可能对不准，多半报未查或难装 |
| 放好的件靠什么固定（卡扣、胶） | `place` 的 `secured_by` | 当它会动，不能当挡块 |
| 销和螺丝的实际尺寸 | 件的 `size`：`diameter`、`length`、`head_diameter`……，写法见装配包的「尺寸怎么写」 | 按画的直径和长度，来源记 `model` |

销穿过哪些孔不用网页说：引擎按位置找，网页只点了一个也会全找出来。

`tool`、`removal_tool`（配台面顶层的 `tools`）、`with`、`located_by`、`in`、`join`、`hold` 和 `connect` 步骤、`fit_rules`、`rules`、`gears`、`stackups` 也收，写法和装配包一样，网页第一版可以不用。

### 每个输入从哪来

步骤和件都可以写 `from`，说自己的哪个字段是怎么定的：`{"way": "guess", "fits.palm/h2": "person", "size.diameter": "data"}`。三种：`person` 人选的，`guess` 网页猜的，`data` 资料里的（图纸、规格表）。没写的算 `unsaid`，没说。

- 来源不改变怎么查，也不会把猜的当成确认过：照样查，但结果里写明每一条靠了哪些猜的值（`inputs[]`、`guessed[]`）。引擎自己取的默认值（从 20 mm 外开始、按画的直径）记 `default`。
- 猜的值也写进报告的 `notes` 和导出的装配包，离开网页也看得到。
- 尺寸另有自己的 `source`（实测、图纸、模型、估的），那个会影响判断：估的又没写范围，相关项报未查。

## 结果（pac.check/1）

| 字段 | 说明 |
|---|---|
| `schema`、`key`、`step`、`engine` | |
| `report` | `pac.report/2`，只含这一步，`step_filter` 就是它。结论看 `overall` 和 `items[]`，原因看 `summary`、`reason`，撞在哪看 `where`、`anchors[]`（台面坐标）。没有剖面图。缺东西没法查时是 `null`，页面写未查 |
| `missing[]` | 缺什么：`step`、`need`（`fit` / `way` / `shaft`）、`instance`、`feature`、`text` 一句话 |
| `holes[]` | 引擎找到这根销穿过的孔，按先后：`instance`、`feature`、`certain`、`drawn_diameter`、`fit`（没填是 `null`） |
| `inputs[]` | 这一步用到的每个输入：`ref`（比如 `steps.3.way`、`steps.3.fits.palm/h2`、`instances.pin_a.size.diameter`）、`value`、`from`、`items` 靠它的问题号。前面的步里影响到这一步的也在里面 |
| `guessed[]` | `inputs` 里 `from` 是 `guess` 的 `ref`。不是空的，页面要写「有 N 处是猜的」；每条问题卡按 `items` 对 |
| `after[]` | 这一步的结果靠前面哪几步 |

- 任务 `done` 只表示有结果，不表示通过。
- 有 `hold` 的步骤在报告里是两个动作：`3a` 扶、`3b` 压，问题号跟着是 `3b.removal`。`report.actions` 里都有。
- 前面有没填全的步，照样查这一步：没填全的那件只当放在那里、没固定。

## 改了前面的步

**看指纹，不用自己推。** 指纹包含这一步以前（和它自己）的全部件、位置、松紧、顺序，还有引擎版本。每次交台面都会回所有步的 `keys`：和手上结果的 `key` 相同，结果还算数；不同，变回未查。所以：

- 改后面的步，前面的结果不变。撤销回去，指纹也回到原来的，结果马上就有。
- `after` 现在就是前面所有装上了件的步：装好的件都可能挡路，没有证明不相干以前不缩小。它只用来跟人解释。
- 整摊一起挪，指纹也会变。不想重查就一直按底座没挪时的坐标交（每件的位置都相对底座算）。
- 只查到这一步为止，所以报告里没有「后面还要装什么」，报告号也和查整套的不同，不要拿来比；要比就比每一条的结论。写了 `gears`、`stackups` 的，按整张台面算指纹。

## 取消和时间

- 同一个 `lane` 只认最后一次：新的一到，旧的不管在排队还是在查，都变 `cancelled`，1 秒内不再占机器。拖动用一个（比如 `drag-` 加这个页面的随机数），补查别的步各用各的，互不影响。不写 `lane` 就不会被顶掉。
- 同时只查一步，别的排队；读零件另有进程，不受影响。
- 查一步右臂多在 1–7 秒（92 个件里实测），第一次要多读一遍零件。上限 120 秒，到了是 `failed`，写明超时，网页当未查。
- 引擎没有「查了百分之几」，只有 `seconds`。

## 出错

| 状态码 | 什么时候 |
|---|---|
| 400 | 台面写错了：不认识的字段、不是刚体、步骤互相矛盾、`step` 不存在。`error` 写明哪一处 |
| 409 | 有零件没传、还没读完，或者读了不能用：多一个 `parts`，列出 `sha256` |
| 413 / 429 | 台面超过 5 MB / 排队太多 |
| 404 | 没有这个任务或结果。服务重开后任务没了，结果还在 |

## 拼装页由谁端出来

`pac serve` 端 `web/` 打好的包（`web/dist`，没有就还是现在的上传页）。页面文件不用口令，里面没有用户的东西；`/api/` 照旧要。别的网址连不上，也不会放开。网页要配合两处：

- 口令在 `#key=` 里，和报告页的 `#问题号` 用的是同一个位置。页面要在路由之前取走、从地址里去掉，存 `sessionStorage`。
- 不能连外网，也不能用 `eval`。meshopt 解码要 WebAssembly，会单独放开（`wasm-unsafe-eval`）。

## 怎么算做对

1. 右臂新版每个动作单独查，和查整套时同一动作的每一条比：结论、分类、数字、挡路的件都相同。
2. 右臂的件各自转到别的位置再传，用台面摆回来查，和手写装配包逐条比，同上。第 14 步的样例也比。
3. 连着交 20 次，只有最后一次有结果，没有进程留下。
