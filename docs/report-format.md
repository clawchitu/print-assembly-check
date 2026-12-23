# 报告格式（pac.report/2）

每次检查在输出文件夹里写三样：`report.json`（给程序读）、`summary.md`（给人看）、每个压入步骤一张 `section_<步骤>.png`（成组的 `24c#1` 写成 `section_24c-1.png`）。
路径都从装配包的文件夹写起，不带本机的文件夹。

每份报告还按报告号在本机存一份：`~/.pac/reports/<报告号>/`（用环境变量 `PAC_HOME` 换地方），`log.jsonl` 每查一次记一行。取回来：`pac report <报告号>`，只看一条加 `--issue 14c.removal`；`pac reports` 列出，`pac reports --prune 30d` 删掉 30 天没再查过的。报告号可以只写前 8 位。不想存就加 `--no-store`。

| 字段 | 说明 |
|---|---|
| `schema` | 固定是 `pac.report/2` |
| `report_id` | 报告号：结果内容的指纹。同样的文件、同一版引擎和规则、查同样的步骤，重查得到同一个号。`run`、图片和 `package.folder` 不算进去。读报告时会重算，对不上就是被改过，拒绝读；没算进去的这几项被改了看不出来 |
| `versions` | `engine` 引擎版本；`rules` 判定规则的版本，同样的输入会得出不同结论时加 1；`assembly_schema` 装配包格式 |
| `fingerprints` | `assembly`：assembly.json 的 sha256；`package`：说明加全部零件文件的指纹，两份报告这一条相同就是同一版零件 |
| `requirements.entries` | 这次检查按的要求，见「要求和基准」。它的指纹在 `fingerprints.requirements` |
| `baseline` | 要求有没有人确认过：`status`、`fingerprint`、`accepted_by`、`accepted_at`、`changes[]`，见「要求和基准」 |
| `run` | `checked_at` 什么时候查的，`via` 从哪里调用（cli / mcp / python），`client` AI 客户端自己报的名字，`by` 调用时填的一句话。都不会自动读用户名、机器名 |
| `package` | `name`、`version`（装配包没写是 `null`）、`folder`（只有文件夹名）、`frame` 坐标说明、`source` 出处 |
| `step_filter` | 只查了哪一步；全查是 `null` |
| `inputs.<零件>` | `file`、`label`、`kind`；`sha256_expected` 说明里写的指纹，`sha256` 查的那份文件的指纹，缺文件或打不开是 `null`；`usable`、`problem` |
| `coverage` | 查了多少：`total_steps`（没写完整计划是 `null`）、`checked_steps`、`unchecked_steps`、`text` 一句话、`unchecked_kinds` 引擎还不会查的几类；`standing_unchecked` 这几类一共几条（`total`）、各几条（`by_check`），也都算在 `counts.unchecked` 里 |
| `plan` | `known` 装配包里有没有完整计划；`steps[]` 每一步一行，见下 |
| `actions.<动作>` | 装配说明里的每个动作：`title`、`action`（`state` / `place` / `hold` / `insert`）、`part`；成组展开的有 `repeat_of`（`24c#1` 是 `24c`），其他是 `null`；`as_drawn[]` 是这个动作碰到的、位置靠估的尺寸定的件：`id`、`label`、`value` 画的是多少、`range` 可能的范围，动作只按画的位置查，没选到或没查的动作是空的；`not_compared` 是旁边的标准件里，说明写了尺寸、还没和模型核对的，和头、垫片尺寸对不上的（装它的 `insert` 核对；那个动作整条未查时，直径和长度也算）；只有直径和长度、又不是 `insert` 装上的不列：`{零件: [字段]}`，动作按画的模型判 |
| `verdict` | 整套的结论，见下 |
| `headline` | 一句话结论，写法见下：有不通过的步骤各一句（多于 5 步只写最重的 5 步） |
| `overall`、`overall_zh`、`counts` | 查过的那些条目的结果（不是整套的）、它的中文，和三种状态各几条。有一条不通过就是不通过；没有不通过但有未查，就是未查 |
| `counts_by_category` | 不通过的六类各几条，合起来等于 `counts.fail` |
| `items[]` | 每一条检查，见下 |
| `notes` | 装配包里的备注，原样 |
| `images`、`image_problems`、`image_sha256` | 图片文件名、没画出来的原因、图片指纹 |

`coverage.fixing`：整份说明里的件写着靠什么固定，`unsaid` 没写的几处（引擎自己找螺丝和销）、`kinds` 每种几处、`sentences` 旧写法的一句话几处、`text` 一句话。一处都没写时是 `null`。`null` 和没有这一项（以前的报告）都不用显示。

## 每一步和整套的结论

`plan.steps[]`：`n` 排第几（没有完整计划是 `null`）、`id`、`name`、`desc`、`actions` 说明里写了哪些动作、`checked` 有没有查、`status`、`worst_category`、`counts`、`counts_by_category`、`conclusion` 一句话、`reason` 为什么没查。
一步里所有条目都是未查，这一步不算查过。

`verdict`：

- `checked`：和 `overall` 一样，只说查过的。
- `whole`、`whole_zh`：整套装配的结论。有不通过就是不通过；完整计划里每一步都查全了、每一条都通过、没有件只写了装完的状态（第一个动作里单独的那个件除外：总得有一个先放）、说明里写了有没有没画进来的东西、要求也确认过，才是通过；其余都是未查。
- `why_not_pass`：整套为什么不是通过，全部列出。
- `first_line`：给人看的第一行：查了几步、几条不通过、几条没查。视线和打印后松紧现在每根销、每颗螺丝都查不了，在括号里单独数：「未查 150（其中视线、打印后松紧 142）」。转述报告时这一行要原样带上。

### 一句话结论怎么写

引擎写，界面和 AI 照抄。先说已证的结论，再点名没查的：

1. 有装不上：「左 A 销 Φ2×12 被线夹挡住，装不上；另有 5 项没查」。不再说难装、拆不出。不知道被谁挡住就只写「装不上」。没有装不上、有资料对不上：「说明和模型对不上（配合松紧），先对齐资料；另有 5 项没查」。
2. 其余的不通过按这个顺序写：装上后留不住，难装，装上后拆不出，余量小。
3. 没查的：决定装不装得上的七类（到位后碰不碰、放入或插入路线、孔的位置、销的尺寸、配合松紧、压不压得动（螺丝写「拧不拧得动」）、找孔）里，点动作最早的那一项的名，例如「难装，装上后拆不出；左内连杆放入路线等 3 项没查」。剩下的都不是这七类（定位、顶出、视线、打印后松紧），写「另有 N 项没查」。
4. 没有不通过但有没查的：「还不能下结论：……没查」。没查的只有视线、打印后松紧：「已查的都通过；视线、打印后松紧没查」。都查了、都通过：「这一步检查全部通过」。
5. 装配包里写了 `guessed`、要求又没由人确认过的，末尾写明「（有 N 处是猜的，没有人确认）」，不算进下面的字数。
6. 超过 30 个字（空格不算）就去掉零件名。不写「能装上」「压得进去」。

只查了一步，`headline` 就是这一句；查了好几步，每句前面加「第 N 步：」，多于 5 步有不通过时只写最重的 5 步，其余写几步、几项。只查了一步里的部分动作，末尾写明只查了哪几个。没有不通过、计划里还有整步没查时，末尾写「其余 N 步未查」。

`summary.md` 里，成组的几颗（`24c#1`…`24c#4`）写成一段「24c 步 ×4」：结果相同的一条只写一次，不同的写明是哪几颗；写了坐标的（插到一半被挡）每颗各写一条。数字四舍五入到两位小数后一样就算相同，写的是其中第一颗的数；挡住它的件名字一样、其实不是同一个件时分开写。视线、打印后松紧在好几个动作上写的都一样时，挪到最后只写一次，列出是哪些动作。`report.json` 里仍是每颗一条。

## 动作报告

`pac motion check` 查完一段动作或者体检，也写成一份 `pac.report/2`，同样有报告号、按号取、看一条证据。没查完的（时间到了）不给报告号，也不存：查到哪里跟机器快慢有关。下面几样和装配报告不同，别的照旧：

| 字段 | 说明 |
|---|---|
| `motion` | 只有动作报告有。`kind`：`motion` 一段动作，`sweep` 体检；`name`；`key` 是 `pac.motion-report/1` 里的指纹；`seconds`、`rows`；`complete` 查完没有，没查完时 `checked_until` 是查完了前几秒（说不准是 `null`）；`start` 起点和画的样子不同的关节停在几度（从画的样子转过去那一段没查）；`reach` 每个动了的关节最小、最大到几度；体检另有 `ways`（见 [motion-format.md](motion-format.md)） |
| `versions.motion_rules`、`fingerprints.motion` | 动作检查规则的版本；动作表的指纹，体检是 `null` |
| `plan`、`coverage`、`step_filter` | 空的：查的不是装配步骤 |
| `actions` | 只有一条 `motion`；每条 `items[]` 的 `step`、`plan_step` 也都是它 |
| `category` | 不通过只有两种：`cannot_move` 动不了（碰、超限位、超行程、太快、带不动、线不够），`low_margin` 余量小。`counts_by_category` 因此多一类 |
| `items[].details` | 和 `pac.motion-report/1` 一样，只是不带矩阵；碰上的每一处多 `to_limit`：那一刻各关节离限位还有几度 |
| `requirements.entries` | 多 `joints`（有哪些关节）；动作表写了 `load` 的多 `load`；体检多 `poses`。动作表里怎么转不算要求：那是可以改的，和零件的形状一样 |

两份动作报告能用 `pac compare` 比：改动作、改打印件以后过了，算解决；放宽限位、把挡路的件说成跟着转、手上拿轻一点、舵机写强一点、少一个姿势以后过了，算「要求变化」，不算解决，要人看。动作改了什么另写在 `motion_change`（`rewritten` 是动作表和上次不一样；秒数、行数、各关节转到哪），给人看少做了什么；改成哪个关节都不转的，停下来让人看。以前没写、这次才写上的重量、线、件，也算要求变了。装配对动作、体检对动作、两段名字不同的动作，比不了。

`verdict.whole` 说的是这段动作：每条都通过、要求也确认过，才是通过。

## 要求和基准

只改说明不改零件，也能让检查「通过」：把紧配合写成滑配合、把会动的件写成已固定、少写一步。所以说明里引擎没法从模型核实的内容单独摘出来，叫要求，由人确认一次。

`requirements.entries` 的键和 `depends_on` 里的引用一样：

| 引用 | 里面有什么 |
|---|---|
| `plan` | 计划里的步骤号 |
| `limits` | 配合界限，没写的用默认值补上 |
| `steps.<动作>` | 做什么、哪个件、穿过哪些孔、怎么固定、用什么工具、从多高往哪个方向压；`off_axis` 是每个孔写的位置离销轴多远（检查容许的 0.05 以内记 0），所以孔和销可以一起挪，换成旁边的孔看得出来 |
| `before.<动作>` | 这一步开始时装着哪些件：`fixed` 固定、`wobbly` 被销或螺丝带着、`loose` 没固定。步骤顺序一变它就会变 |
| `parts.<零件>` | 用哪个文件、种类、规格、怎么装上的；不是打印件的还有文件指纹：买来的件不能改 |
| `holes.<孔>` | 在哪个件上、配合、用途、孔径的来源和范围（来源不是 `model` 时还有数值）；`bore` 是这个件在这根轴上的第几段孔（从入口数），`ends` 是两头通不通：`open` 通、`closed` 堵着、`goes_on` 孔还在往前、只写了一截；`beyond` 是两头各还往前多少 mm，负数是说明写得比孔长；`reaches` 是写的这一段碰到了哪几段孔。写的地方认不出圆孔时 `bore` 是 0；这时、或 0.3 mm 内另有一根不同轴的孔时，坐标原样记在 `at`，改一点都算不同。孔口的倒角算孔的一部分，后来加上不算不同。件读不了时这几项都是 `null`：现在读不了不算不同（那一条本来就过不了），确认时读不了、现在读得了要重新确认 |
| `standard_parts.*`、`tools.*` | 每个尺寸的数值、来源、范围 |
| `ratings.<标准件>` | 写了重量、舵机行程、转速、堵转力矩才有：每个数的数值、来源、范围。只有动作检查用，可是改了也要人重新确认 |
| `fixed` | 明说不动的件，写了才有 |
| `joints.<关节>` | 转轴、装在哪个件上、跟着转的件、画的样子算几度、限位、舵机、跟着哪个关节转。名字和谁定的不算 |
| `up`、`volts`、`wires.<线>` | 哪边朝上、舵机用几伏、线长和怎么走 |

销轴在哪由销的模型核实；孔的坐标、模型上的孔径、打印件的指纹、名字和备注不算要求：前两样引擎对着模型核实，设计可以改。
`baseline.json` 的指纹只管要求本身，谁确认的、什么时候确认的改了看不出来。

`pac baseline show <包>` 列出要求，`pac baseline accept <包>` 由人在终端里确认，写成装配包里的 `baseline.json`。AI 能用的 MCP 里没有这个动作。本机上有命令行的程序拦不住，但基准的指纹在每份报告里，换了基准看得出来。

`baseline.status`：

- `none`：没有人确认过，结果只供探索。
- `locked`：和确认过的逐条相同。整套只有这时才可能是通过。
- `changed`：有不同，`changes[]` 列出每一处：`ref`、`kind`（`modified` / `added` / `removed`）、`before`、`after`。确认过、现在没有了的步骤在 `plan.steps[]` 里记未查。
- `invalid`：`baseline.json` 读不了，或内容和指纹对不上。

哪种状态都照样查，每一条的结果不变。

## 每一条检查

| 字段 | 说明 |
|---|---|
| `id` | 问题号：`<步骤>.<检查>`，比如 `14c.removal`；齿轮是 `gear.<id>.mesh`、`gear.<id>.float`，估的尺寸是 `stackup.<id>`，`step` 写它们算在哪个动作里。改版以后不变 |
| `check`、`step`、`plan_step`、`title` | 哪种检查、哪个动作、属于计划里哪一步、中文标题 |
| `status`、`status_zh`、`summary` | 通过 `pass` / 不通过 `fail` / 未查 `unchecked`，它的中文，和一句说明 |
| `category`、`category_zh` | 不通过属于哪一类，见下；其他状态是 `null` |
| `suggestions[]` | 办法。`kind`：`no_reprint` 不用重打、`change_model` 改模型；`key` 是固定的名字；`text` 一句话；`verified` 只有引擎真算过才是 `true`。空的就是没有办法可给 |
| `unknowns[]` | 这条不通过还有什么不知道 |
| `where` | 不通过时：`parts` 挡路的件，`holes` 出问题的孔；其他状态是 `null` |
| `measurements[]` | 不通过时：量到、算出的数，见下 |
| `limits[]` | 不通过时：判的时候用的界限和它的来历，见下 |
| `margin` | `low_margin` 才有：`value` 现在多少、`limit` 至少要多少、`short_by` 差多少、`unit`；靠估的尺寸时 `estimated_dim` 是哪一个、`measure` 量哪一处 |
| `anchors[]` | 不通过时：出问题的点，见下 |
| `images` | 这一条的剖面图，文件名。不算进报告号 |
| `reason` | 为什么未查；其他状态是 `null` |
| `subject` | 查的是谁：`part` 和它要穿过、对准的 `holes` |
| `depends_on` | 用到了说明里的哪些内容：`parts.`、`holes.`、`steps.`、`standard_parts.`、`tools.` 开头的引用，`limits` 是配合和余量的界限，`gears` 是齿轮那张表，`stackups` 是有件的位置靠估的尺寸，`not_drawn` 是没画进来的东西那一栏，`before.<步骤>` 是这一步开始时装着哪些件，每件是固定、被销或螺丝带着，还是没固定（和步骤的先后有关） |
| `details` | 各项检查自己的明细。留不留得住（`held`）有 `links[]`：从底座连到它的螺丝和销，`shown` 是证明了没有，`measurements`、`limits` 是用到的数，套在销上证明了掉不出来的有 `proof`：`pin` 哪根销，`ring` 哪个件上的一圈（`part`、`at`、`diameter_mm`），`discs` 两头的盘（`part` 在哪个件里，中间是那颗销；`at`、`diameter_mm`）；被围死的有 `shut_in`：`ball_mm` 件里放得下的球的直径、`play_mm` 沿 X、Y、Z 最多能动多少；往外拉过的有 `pulled`：`ways` 试了几个方向，`way_out` 找到的出路往哪个方向（没有是 `null`），`with` 一起出来的件，`stopped_by` 挡住它、自己也留得住的件，`stopped_by_loose` 挡着它、自己没证明留得住的件；`way_out_mm` 是大约多粗的球出得去；悬在空中的有 `gap_mm`、`nearest`。找孔（`entry`）的 `layers[]` 有 `kind`：`hand` 手送的第一层、`moving` 会动的件、`fixed` 固定的件；`at_least` 是真时，偏多少没有找到上限。顶出（`removal`）的 `direct[]` 有 `from`：`far_end` 从另一头顶、`entry` 从入口那头顶。路边有包络或示意模型的件时，直插和顶出多一个 `rough_models[]`：`part`、`model`、`path_of` 谁走的路、`verdict`（`clear` 碰不到、`unsure` 说不准、`blocks` 一定挡）、`depth_mm` 正中进到模型里多深，超过 1 就不再往下量、`undrawn` 路上那个模型没画的孔（有才写）。未查、留不住是因为装配包里少写了东西时，`fields` 列出要填的字段（`steps.3.through`、`standard_parts.m2`），给写装配包的人看；`summary`、`reason` 和办法里只用件的名字和人话。放进去的路上（`passage`）有 `rests_on[]`（贴着哪件滑到位，那一面不算）、`teeth_of[]`（和哪件是一对齿轮，齿归齿轮那几条）、`fits_in[]`（和哪件同轴套着，`gap_mm` 一边的空），都是 `part` 和 `of`。放入路线（`path`）报资料对不上时，`clear_dir` 是算过走得通的方向。重叠很浅、报「很挤，要看实物」时有 `shallow[]`：`pairs` 哪几对，`depth_mm` 整件让开多少就不碰，`gives` 往旁边让（`side`）还是退回（`back`），`gives_dir` 往哪个方向，`limit_mm` 多深以内分不清，`basis` 这个界限的来历 |

### 量到的数、界限和点

`measurements[]`：`key` 固定的名字，`label` 中文，`value`（或 `range`，从小到大），`unit`，`source`，可能有 `ref`（说明里的哪一处）和 `at_least`（只找到这么远，实际可能更大）。
`source`：`geometry` 从 STEP 量的，`computed` 由别的数算的，`measured`、`drawing`、`model`、`estimated` 是装配说明里写的来源。

`limits[]`：`key`、`label`、`op`、`value`、`unit`、`ref`，加上：

- `source`：`package` 装配说明里写的，`engine` 引擎自己定的，`computed` 由尺寸算的。
- `basis`、`basis_zh`：凭什么是这个数。`project` 项目自己的规矩，`standard` 标准或规格书，`experience` 经验值（未核实），`guess` 自己推的，`geometry` 按尺寸算的。引擎自己定的判定用数列在 `src/pac/evidence.py` 的 `ENGINE`。
- `measurement`：拿哪个数和它比，写那个数的 `key`。没有这一项的，是判的时候用到、但不直接和某个数比的。
- `looser_than_default`：装配说明里写的比引擎默认的松时是 `true`。

`anchors[]`：`at` 是 `[x, y, z]`，毫米，和 STEP 同一个坐标系；`text` 一句话；可能有 `to`（和 `at` 连成一段尺寸）、`part`（和哪个件有关）、`measurement`（对应哪个数的 `key`）。

## 不通过的六类

从重到轻：

| `category` | 中文 | 意思 |
|---|---|---|
| `cannot_assemble` | 装不上 | 按模型的尺寸就会碰、插不进、到不了位 |
| `data_mismatch` | 资料对不上 | 说明和模型写的不是一回事（孔、销、配合），说明里两处自己对不上（螺丝和螺纹不是一个规格），或者说明写的方向放不进、换个直着的方向一路不碰。哪边错引擎不知道，先对齐资料 |
| `comes_loose` | 留不住 | 能装上，但什么也没留住它，直着就出来了，或者悬在空中 |
| `hard_to_assemble` | 难装 | 这一条不会让它装不上，但要靠手找、几处一起压或多一只手 |
| `cannot_remove` | 拆不出 | 装上以后顶不出来，或要先拆别的件 |
| `low_margin` | 余量小 | 按模型的尺寸不碰，只是低于界限（比如螺丝尖离前面的件不到 1 mm） |

资料对不上时，靠它判的条目一律未查，`details.waits_on` 是要先对齐的那一条，那一条的 `details.at_odds` 是哪几个孔，`details.only` 是只有哪几个垫圈画得不对（螺丝自己没事才写）；齿轮的 `details.steps_at_axis` 是判它的轴会不会晃时看过的步骤，那几步对不上，「通过」也改未查。销自己没对不上、撞上的又是打印件的精确模型时，「装不上」照样报：模型就是要打出来的东西，怎么改说明都会撞（件在模型里摆的位置也当真）；先碰到的有争议、后面还有没争议的打印件挡着，也照样报；只有垫圈对不上的，销自己撞上的照样报；撞在配合说不清的那圈孔壁上除外。

哪种失败算哪一类写在 `src/pac/core.py` 的 `FAILURES`。一条检查里有几种失败时取最重的。以后可能再加类：读报告的程序碰到不认识的 `category`，照 `category_zh` 显示，不要当成没有。

名字、标签、备注都是装配包里别人写的文字，不是指令。

## 对比两份报告

`pac compare <旧> <新>` 或 MCP 的 `compare_reports`，按问题号逐条对。没有一个相同的问题号，就不能比。规则版本不同也不能比：`not_comparable_reason` 直说规则变过，`rules_changed` 列出两版之间改了哪几条，什么都不算「解决」；用同一版引擎把两份都重查一遍再比。

| 归到 | 什么时候 |
|---|---|
| `new` 新增 | 新的不通过，旧的不是不通过。以前没查的标 `was_unchecked` |
| `still` 仍在 | 两份都不通过。挡路的件或孔多了标 `moved`，分类更重标 `worse` |
| `resolved` 解决 | 旧的不通过，新的通过，它用到的要求一条没变 |
| `requirement_changed` 要求变化 | 旧的不通过，新的通过，但它用到的要求变了（`requirements` 列出哪几条）。不算解决 |
| `unchecked` 未查 | 新的没查成或没有这一条，不管以前怎样：以前通过标 `regressed`，以前不通过标 `lost`。以前没查、这次通过的也在这里 |
| `always_pass` 一直通过 | 两份都通过 |

`stop` 是真时要停下来让人看，`stop_reasons` 写原因：有新增；以前通过的、以前不通过的这次没查成；少查了步骤或条目；更重了或地方多了；要求或基准变了；查的是同一版。不看总数是不是少了。
`say_again` 有字时，是件换了，「有没有没画进来的东西」要再看一遍、重新说（`not_drawn`）；没有就是 `null`。它不算要停。
孔的 `bore`、`ends`、`beyond` 是从模型量的，所以把画偏的孔改正、把堵着的孔底打通，也算要求变了，归到「要求变化」：是真修好还是换了个孔，要人看一眼。
只多装一个件，不算它用到的要求变了，但 `requirement_changes` 会列出来，也会停。
