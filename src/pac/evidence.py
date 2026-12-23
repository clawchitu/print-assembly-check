"""What a failure rests on: the numbers that were measured, the limits they were held against and where
each limit comes from, and the points in the assembly where it happens."""
from __future__ import annotations

from dataclasses import dataclass, field
from importlib import import_module

from .package import FIT_DEFAULTS, HEAT_SET, RULE_DEFAULTS, SOURCE_ZH, Dim, Hole, Package

BASIS_ZH = {"project": "项目自己的规矩", "standard": "标准或规格书", "experience": "经验值，未核实", "guess": "自己推的", "geometry": "按尺寸算的"}
# Every number the engine itself judges by: (label, unit, basis, why this number). Values stay where they are used.
ENGINE = {
    "bands.SAME": ("补画一整圈的锥面、圆柱面时，边上的点离按公式算的位置最多", "mm", "guess", "自己定的计算精度"),
    "geom.SKIN_TOL": ("查实体有没有自己穿过自己时，三角面离真面最多", "mm", "guess", "自己定的计算精度"),
    "geom.SKIN_SHARE": ("小件的三角面离真面最多是大小的", "", "guess", "自己定的计算精度"),
    "geom.SKIN_RAYS": ("先在整个表面上挑多少个点直穿过去看", "个", "guess", "自己定的：明显坏的很快就看出来"),
    "geom.PAIRS": ("查自交时最多比多少对挨着的三角面", "对", "guess", "自己定的：再多就报看不准，这个件不用"),
    "geom.TOUCHING": ("查自交时最多细看多少对包围盒相碰的三角面", "对", "guess", "自己定的：再多就报看不准，这个件不用"),
    "geom.LINES": ("查自交时最多拿多少条线和三角面比", "次", "guess", "自己定的：再多就报看不准，这个件不用"),
    "geom.CROWD": ("查自交时，一小片表面最多挨着多少对、最多在多少处旁边看", "", "guess", "自己定的：再多就报看不准，这个件不用"),
    "geom.FACE_RAYS": ("每个面从多少个点直穿过去看", "个", "guess", "自己定的：整块翻过来的，一个点就看得出"),
    "geom.BESIDE": ("表面交叉处往旁边看，每次远多少倍", "倍", "guess", "自己定的：从三角面误差那么远看到整件那么远"),
    "geom.VOLUME_EPS": ("重叠体积小于这个数当算误差", "mm³", "guess", "自己推的：几何运算的误差量级"),
    "geom.FREE_TOL": ("自由曲面离圆柱面多近，就当成一个认不准的孔", "mm", "guess", "自己定的：导出文件时把圆柱面换成曲面的误差量级"),
    "geom.RIM": ("自由曲面的边上看多少个点，算它转过多少度", "个", "guess", "自己定的：相邻两点之间按转过去算，只要够密"),
    "geom.GAP_BIN": ("孔壁缺口累加的步长", "mm", "guess", "自己推的：只影响算得多细"),
    "holes.POSITION_TOL": ("孔、销和轴线最多偏", "mm", "guess", "自己推的：只容许模型和说明之间的取整误差"),
    "holes.DIAMETER_TOL": ("孔径和说明最多差", "mm", "guess", "自己推的：只容许模型和说明之间的取整误差"),
    "holes.WALL_MISSING_MAX": ("孔壁最多缺", "%", "guess", "自己推的：够放过一个小横孔"),
    "holes.WALL_SLICE": ("孔壁按这么长一段找最差处", "mm", "guess", "自己推的"),
    "holes.WALL_SLICE_MAX": ("最差的 1 mm 孔壁最多缺", "%", "guess", "自己推的"),
    "holes.GUIDE_SLOPE": ("孔口的锥面至少这么陡才算导向（深比宽）", "", "guess", "自己推的"),
    "holes.SEARCH_RADIUS": ("在说明写的位置周围这么远以内找孔", "mm", "guess", "自己推的"),
    "context.SWEEP_STEP": ("试插每步走", "mm", "guess", "自己推的：只影响算得多细"),
    "context.FINE_STEP": ("形状复杂的销试插每步走", "mm", "guess", "自己推的：只影响算得多细"),
    "context.MEET_TOL": ("两段孔叠着不到这么多，就只是首尾相接", "mm", "guess", "自己定的计算精度：只容许坐标的舍入误差"),
    "context.ENGAGE_MIN": ("插进孔里至少这么深才算进了", "mm", "guess", "自己推的"),
    "context.BISECT_TOL": ("碰到的位置算到这么准", "mm", "guess", "自己推的：只影响算得多细"),
    "context.SPEC_TOL": ("销径和说明最多差", "mm", "guess", "自己推的：模型常按名义尺寸画"),
    "sizes.SIZE_TOL": ("螺丝头、垫片的尺寸和说明最多差", "mm", "guess", "自己推的：模型常按名义尺寸画"),
    "context.LENGTH_TOL": ("销长和说明最多差", "mm", "guess", "自己推的：模型常按名义尺寸画"),
    "fits.NEAR_PATH": ("会动的件离销走的路这么近就可能滑过来", "mm", "guess", "自己推的"),
    "fits.MAX_TIGHT": ("同时压的紧配合最多", "处", "experience", "打印件经验：一根销只留一处紧配合。未核实"),
    "context.THREAD_OVER": ("螺丝最多比螺纹的公称直径粗", "mm", "guess", "自己推的：外螺纹不会比公称粗，只容许取整"),
    "context.THREAD_UNDER": ("螺丝最多比螺纹的公称直径细", "mm", "guess", "自己推的：比常见的外螺纹公差略宽，另加公称的 2%"),
    "context.SAME_NOMINAL": ("没量过的螺丝，直径和螺纹公称最多差", "mm", "guess", "自己推的：再多就可能是相邻的另一个规格"),
    "context.THREAD_UNDER_SHARE": ("螺丝可以比螺纹再细公称直径的", "", "guess", "同上"),
    "fits.OFF_NOISE": ("能偏的比孔口容许的多这么多以内，算取整", "mm", "guess", "自己定的计算精度"),
    "context.THREAD_CORE": ("螺纹孔至少画到公称直径的", "%", "guess", "自己推的：M2 到 M3 粗牙的小径是公称的 80% 上下"),
    "overrun.WALL": ("找孔底时离孔壁多远", "mm", "guess", "自己定的：避开孔壁本身的误差"),
    "overrun.TIP_REACH": ("螺丝尖前面往外多找这么远", "mm", "guess", "自己推的：更远的只写「以上」"),
    "geom.SKINS_MEET": ("两件的表面这么近就当碰上，改用实心体再量", "mm", "guess", "几何运算的舍入容差，只影响算得多快"),
    "geom.SKINS_BOX": ("零件的外框可能小这么多", "mm", "guess", "比几何内核自己的误差大得多，只影响算得多快"),
    "motion.EPS": ("重合的数值精度", "mm", "guess", "几何运算的舍入容差"),
    "motion.ANGLE": ("与坐标轴平行的方向余弦偏差", "", "guess", "坐标变换的舍入容差"),
    "motion.RESOLUTION": ("直线行程细分到", "mm", "guess", "自己定的计算精度，仍证不清就未查"),
    "motion.BUDGET": ("每对零件的查验次数预算", "次", "guess", "限制复杂模型的用时，用完就未查"),
    "route.ROUTE_STEP": ("在不准的模型里找更深的重叠时每步走", "mm", "guess", "只补找确定挡住的证据"),
    "route.CONTACT_TOL": ("碰到的位置找到这么准", "mm", "guess", "自己定的计算精度"),
    "route.SEATED": ("两个平面隔多近算贴着", "mm", "guess", "自己推的：只容许模型的取整误差"),
    "route.SEAT_TILT": ("两个平面差多少还算平行（正弦）", "", "guess", "自己定的计算精度"),
    "route.SEATED_AREA": ("至少贴着这么大一块才算靠在上面", "mm²", "guess", "自己推的：更小的是棱或角"),
    "route.SEAT_SKIN": ("沿路稍有一点歪的贴合面，差这么多还算平", "mm", "guess", "自己定的计算精度"),
    "route.SEATS_APART": ("两个贴合面朝向差多少算把件夹在中间", "度", "guess", "自己推的：直角墙角（90 度）不算夹住，带点斜的榫槽算"),
    "route.SEAT_CUT": ("看过不过得去时，从贴合面上方多高切开", "mm", "guess", "自己定的计算精度"),
    "route.FIT_DEPTH": ("轴在圆孔里至少插这么深才算一对配合", "mm", "guess", "自己推的：更浅的只是刚碰到孔口"),
    "route.MOSTLY": ("圆壁至少有多少还在，才算四面都围着", "", "guess", "自己推的：四分之三还能四面挡住"),
    "route.SIDES_MAX": ("判断旁边有什么时，一个件最多用几个平侧面", "个", "guess", "只影响算得多快：多出来的不用，报得更严"),
    "route.FITS_MAX": ("一个件最多认几处圆配合", "处", "guess", "只影响算得多快：再多就当没有，照旧报"),
    "route.SIDE_DIRS": ("量旁边的空时试几个方向", "个", "guess", "自己推的：最近的地方不在正侧面时才用，每 15 度一个"),
    "route.SIDE_FINE": ("往旁边试移时的最小搜索尺度", "mm", "guess", "只用来找碰撞证据，不能证明安全"),
    "route.SIDE_TOL": ("旁边的空量到这么准", "mm", "guess", "自己定的计算精度"),
    "shallow.SURFACE_TOL": ("打印的面离画的位置最多差", "mm", "guess", "自己推的：常说 FDM ±0.2，没核实；只有一个实物例子（重叠 0.35 mm 的两片打印垫圈装上了，外径没量）"),
    "shallow.FINE": ("重叠多深算到这么准", "mm", "guess", "自己定的计算精度"),
    "shallow.HALVES": ("让开碰到别的，就减半再试几次", "次", "guess", "自己定的：0.4 试到 0.05；漏了只会照旧报装不上"),
    "shallow.SIDES": ("重叠时往旁边试着让开几个方向", "个", "guess", "自己推的：每 15 度一个；漏了只会照旧报装不上"),
    "route.OTHER_WAYS": ("写的方向走不通时，再试几个方向", "个", "guess", "自己定的计算量上限：六个轴向，加零件自己最大的几个平面的法向"),
    "route.LOCATED_REACH": ("定位的件最多找到这么远", "mm", "guess", "自己推的：更远就没在挡"),
    "gears.TIP_ANGLE": ("朝对方这么多度以内找齿顶", "度", "guess", "自己推的：一边一个多齿"),
    "gears.TIP_TOL": ("齿顶半径和说明最多差", "mm", "guess", "自己推的：只容许模型和说明之间的取整误差"),
    "gears.DEPTH_TOL": ("齿咬多深算到这么准", "个模数", "guess", "自己定的计算精度，最多 0.01 mm"),
    "gears.NEARER": ("齿面先碰上的位置，按估的这么多倍以内都算可能", "倍", "guess", "自己推的：按侧隙和压力角粗算，差得多的报未查"),
    "gears.STUB": ("齿顶高系数比这还小的齿，默认的咬深不作数", "个模数", "guess", "常见的短齿制是 0.8，再矮没有依据"),
    "gears.STUB_SLACK": ("量到的齿顶高系数，取整误差", "个模数", "guess", "自己定的计算精度"),
    "gears.BACKLASH": ("侧隙不到这么多就提醒可能咬死", "mm", "guess", "自己推的：只当按画的没留，打印要留多少没有数据"),
    "gears.UNSAID": ("销周围的孔比销大这么多、偏这么多以内，才算销插在里面", "mm", "guess", "自己推的：再大就只是让开的窟窿"),
    "gears.BESIDE": ("同一根轴线上的销离齿轮这么远以内才算有关系", "mm", "guess", "自己推的：贴着齿轮的才算"),
    "gears.HEIGHTS": ("沿高度切几刀看齿", "刀", "guess", "自己推的"),
    "gears.RING": ("看齿时切片厚度的一半", "mm", "guess", "自己定的计算精度"),
    "plug.CABLE": ("线至少这么粗（半径）", "mm", "guess", "自己估的：细的 USB 线直径 2 到 3"),
    "plug.FINGER": ("插头旁边放手指的地方，厚和宽各要", "mm", "guess", "自己估的：没有量过"),
    "plug.PINCH": ("手或工具捏住插头尾巴这么长一截", "mm", "guess", "自己估的"),
    "plug.DEEP": ("手指最多伸这么深，再往外要放得下手", "mm", "guess", "自己估的：没有量过"),
    "plug.HAND": ("手有这么大（半径）", "mm", "guess", "自己估的：没有量过"),
    "plug.TURNS": ("手或工具换几个方向试", "个", "guess", "自己定的：每 30° 一个"),
    "plug.WAYS": ("插头和线往侧面试几个方向", "个", "guess", "自己定的：每 30° 一个"),
    "stackups.STEP": ("范围里每隔这么远试一个尺寸", "mm", "guess", "自己推的：只在两件靠得近时用"),
    "stackups.PRESS": ("螺丝再往前推这么多就碰到的，算它的头压着", "mm", "guess", "自己推的：比图上的取整误差大，比缝小"),
    "stackups.CLOSER": ("近了不到这么多不算变近", "mm", "guess", "自己定的计算精度"),
    "stackups.WORK": ("证途中没有更近时，一对零件最多量多少次", "次", "guess", "自己定的计算量上限：用完就未查"),
    "together.MOST": ("最多几个估的尺寸一起试", "个", "guess", "自己定的计算量上限：再多组合翻倍，报未查"),
    "held.ONE": ("同一个打印件里两块实体隔这么近，就当打出来是连着的", "mm", "guess", "自己推的：切片时贴着的会并成一块"),
    "held.STOP": ("往外拉时至少重叠这么多才算挡住", "mm³", "guess", "自己推的：只擦到一点的，歪一下就过去了"),
    "held.WAY_DIGITS": ("往外拉的两个方向，小数点后这么多位都一样就只看一次", "位", "guess", "平行的两个面算出来只差舍入；重叠刚好卡在界限上时，看见挡没挡住可能不同（差多少看接触面多大：20 × 20 mm 的约 0.0004 mm³）"),
    "held.FACES": ("除了四面八方，再按件自己的面多试几个方向", "个", "guess", "自己推的：斜着的滑槽要顺着它拉"),
    "held.WORK": ("往外拉时，一对零件一个方向最多查多少次", "次", "guess", "自己定的计算量上限：方向多，用完就未查"),
    "sleeves.WALL": ("包住销的铜螺母、套筒，孔壁外面一整圈至少这么厚", "mm", "guess", "自己定的：再薄可能只是一张皮，或者开了缝"),
    "sleeves.CLEAR": ("那一圈离孔壁这么远", "mm", "guess", "自己定的计算精度"),
    "dumbbell.THICK": ("套着的那一圈、两头挡着的盘至少这么厚，那一圈也至少这么宽", "mm", "guess", "自己定的：再薄可能掰得开；没按材料算"),
    "dumbbell.LIP": ("两头的盘比那一圈至少大出这么多（半径），尺寸都按最不利的算", "mm", "guess", "自己推的：再窄，只算擦着边"),
    "dumbbell.BAR": ("两片盘之间要有这么粗的一根实心杆（半径）", "mm", "guess", "自己定的计算精度"),
    "dumbbell.LOOK": ("找挡着的盘时，隔多高看一次", "mm", "guess", "自己定的查找精度：找不到只会报未查"),
    "dumbbell.HEIGHTS": ("沿着孔看几个高度，找套着的那一圈", "处", "guess", "自己定的查找范围：找不到只会报未查"),
    "dumbbell.CLEAR": ("那一圈离孔壁这么远", "mm", "guess", "自己定的计算精度"),
    "dumbbell.ROUND": ("孔外面这么近的实体，算这个孔所在的那一块", "mm", "guess", "自己定的：同一个件有几块实体都挨着孔，就不算它们连着，报未查"),
    "dumbbell.TRIES": ("一头最多细看几片盘", "片", "guess", "自己定的计算量上限：用完就未查"),
    "held.ADRIFT": ("离别的件都比这远，又没有东西连着，就是悬在空中", "mm", "guess", "自己推的：比图上的误差大得多"),
    "cavity.SKIN": ("算围没围死时，三角面离真的面最多这么远", "mm", "guess", "自己定的计算精度，已经往严里扣掉"),
    "cavity.CUBES": ("算围没围死时，最多看这么多个小格子", "个", "guess", "自己定的计算量上限：到了还没算完报未查"),
    "cavity.ROOM": ("算围没围死时，最多备这么多个小格子的位置", "个", "guess", "自己定的内存上限：放不下报未查"),
    "cavity.WINDOW": ("算围没围死时，一次看到离件中间几个球半径远", "倍", "guess", "自己定的查找范围：走到边上还没出去的报未查"),
    "cavity.MARGIN": ("算围没围死时，走到件外面这么远就算出去了", "mm", "guess", "自己定的查找范围：更大的空腔报未查"),
    "plug.PORT_TOL": ("说明写的口离那个件的模型最多", "mm", "guess", "自己推的：只容许取整误差"),
    "plug.START": ("从口前面这么远开始看有没有东西挡", "mm", "guess", "自己定的计算精度"),
    "head.HEAD_REACH": ("螺丝头周围至少找到这么远", "mm", "guess", "自己推的：更远的只写「以上」"),
    "head.HEAD_STEP": ("螺丝头周围的空量到多细", "mm", "guess", "自己推的：比界限小得多"),
    "head.OFF_SEAT": ("螺丝头坐的面往上这么多才算旁边", "mm", "guess", "自己定的计算精度：座面本来就贴着头，高出座面的都算"),
    "head.HANDLE": ("工具的手柄多长", "mm", "guess", "自己估的：挡路的东西比杆长加这么多还远，工具就可能从侧面拿进来"),
    "head.HANDLE_REACH": ("没写手柄多粗时，工具外面这么近有东西就不下结论", "mm", "guess", "自己估的：常见手柄的一半"),
    "locating.PLAY_LIMIT": ("会跑多远至少找到这么远", "mm", "guess", "自己推的：更远的只写「以上」"),
    "locating.PLAY_DIRS": ("找会跑多远时试多少个方向", "个", "guess", "自己推的：只影响算得多细"),
    "locating.MAX_DIPS": ("找会跑多远时追几处局部最小", "个", "guess", "自己推的：只影响算得多细"),
    "locating.LEAD_GUESS": ("没写销头倒角时估的导入量", "mm", "guess", "自己推的：只会让结果变成未查"),
    "rough.MODEL_SLACK": ("包络或示意模型的表面和实物最多差", "mm", "guess", "自己推的：正中进到模型里比这深，实物也挡"),
    "removal.PUSH_DEPTH": ("销端这么深以内要是实心的才顶得住", "mm", "guess", "自己推的"),
    "removal.PUSH_CORE": ("看销端中间多大一块是不是实心（占工具半径）", "%", "guess", "自己推的"),
    "removal.PUSH_SOLID": ("销端中间至少这么实才顶得住", "%", "guess", "自己推的"),
    "removal.EXIT_MORE": ("销离开最后一段孔以后至少再走", "mm", "guess", "自己推的：余量"),
    "removal.START_OUT": ("工具至少从最外面的件再往外这么远开始伸", "mm", "guess", "自己推的：余量"),
    "removal.HAND_ROOM": ("工具周围这么近的料算挡手", "mm", "guess", "自己推的"),
}
RULE_ZH = {"tight_max_clearance": "直径间隙不超过这个数算紧", "slip_max_clearance": "直径间隙不超过这个数算滑配合",
           "tight_max_interference": "紧配合最多过盈", "self_tap_max_interference": "自攻最多过盈", "heat_set_max_interference": "热熔铜螺母最多过盈"}
DESIGN_ZH = {"head_recess_extra": ("螺丝头那里的空，直径比头至少大", "1.5 是打印件项目常留的，批头和手指要进得去，未核实"),
             "passage_min": ("放进去的路上，不是定位面的地方每边至少空", "1 mm 是打印件项目常留的缝，未核实"),
             "min_gap": ("估的尺寸走到两头时，会动的件离别的件至少", "1 mm 是打印件项目常留的缝，未核实"),
             "gear_min_depth_coef": ("齿咬进去至少几个模数", "自己推的：标准齿理论上最多咬 2 个模数，留 15% 给轴孔间隙；短齿、长齿按齿顶高系数同比例算；1.7 是估的，没有实物数据"),
             "gear_min_contact_ratio": ("重合度至少", "教科书常用的下限，未核实"),
             "axial_float_max": ("齿轮沿轴最多能窜", "自己推的：两面各留 0.3 mm 的转动间隙"),
             "tip_min_gap": ("螺丝尖沿轴往前，离别的件至少", "1 mm 是打印件项目常留的缝，未核实")}
DIM_BASIS = {"drawing": "standard", "measured": "project", "model": "geometry", "estimated": "guess"}


@dataclass
class Fault:
    """One thing about a hole or pin that contradicts the description, with the number that shows it."""
    text: str
    key: str
    label: str
    value: float
    limit: str | tuple[str, float, str]     # name in ENGINE; or (op, value, why) of a limit that follows from the description
    unit: str = "mm"
    z: float | None = None                  # height in the frame of the insertion, when it is at one place of the hole


@dataclass
class Evidence:
    parts: list[str] = field(default_factory=list)          # what is in the way
    holes: list[str] = field(default_factory=list)          # which holes it is about
    measurements: list[dict] = field(default_factory=list)
    limits: list[dict] = field(default_factory=list)
    anchors: list[dict] = field(default_factory=list)       # points in the frame of the package, mm

    def __post_init__(self):
        for name in ("measurements", "limits"):
            setattr(self, name, list({x["key"]: x for x in getattr(self, name)}.values()))
        self.parts, self.holes = list(dict.fromkeys(self.parts)), list(dict.fromkeys(self.holes))


def measured(key: str, label: str, value: float, unit: str = "mm", source: str = "geometry", ref: str | None = None,
             at_least: bool = False) -> dict:
    out = {"key": key, "label": label, "value": round(value, 5 if unit == "mm³" else 3), "unit": unit, "source": source}
    return out | ({"ref": ref} if ref else {}) | ({"at_least": True} if at_least else {})


def span(key: str, label: str, low: float, high: float, source: str = "computed", ref: str | None = None) -> dict:
    out = {"key": key, "label": label, "range": [round(low, 3), round(high, 3)], "unit": "mm", "source": source}
    return out | ({"ref": ref} if ref else {})


def dimension(key: str, label: str, dim: Dim, ref: str) -> dict:
    """A size out of the description."""
    out = measured(key, label, dim.value, source=dim.source, ref=ref)
    return out | ({"range": list(dim.range)} if dim.range else {})


def _limit(key, label, op, value, unit, source, ref, basis, why, of=None) -> dict:
    return {"key": key, "label": label, "op": op, "value": value if abs(value) < 0.0001 else round(value, 4), "unit": unit, "source": source, "ref": ref,
            "basis": basis, "basis_zh": why} | ({"measurement": of} if of else {})


def engine_limit(name: str, op: str = "<=", of: str | None = None) -> dict:
    """`of`: key of the measurement that is held against it."""
    label, unit, basis, why = ENGINE[name]
    module, const = name.split(".")
    value = getattr(import_module(f"pac.{module}"), const)
    return _limit(const.lower(), label, op, value * 100 if unit == "%" else value, unit, "engine", f"engine:{name}", basis, why, of)


def rule_limit(pkg: Package, key: str, op: str = "<=", hole: Hole | None = None, counting: bool = False) -> dict:
    """A limit of the fits: the package may set it. As limits of the clearance, interferences are negative.
    `counting`: it decides which holes count as tight, not whether a hole is as described."""
    value, default = pkg.fit_rules[key], (FIT_DEFAULTS | HEAT_SET)[key]
    sign = -1 if key.endswith("interference") else 1
    name, label, of = key, RULE_ZH[key], None
    if hole:
        name, label, of = f"{key}.{hole.id}", f"{hole.label} {RULE_ZH[key]}", f"clearance.{hole.id}"
    if key not in (pkg.data.get("fit_rules") or {}):
        return _limit(name, label, op, sign * value, "mm", "engine", f"fit_rules.{key}", "experience", "经验值，未核实（引擎默认）", of)
    out = _limit(name, label, op, sign * value, "mm", "package", f"fit_rules.{key}", "project",
                 "装配说明里写的" + ("（和引擎默认相同）" if value == default else f"（引擎默认 {sign * default:g}）"), of)
    # a lower end of the clearance lets more through when it is smaller, and fewer holes count as tight
    looser = value < default if counting or op == ">" else value > default
    return out | ({"looser_than_default": True} if looser else {})


def design_limit(pkg: Package, key: str, op: str, of: str | None, default: float | None = None) -> dict:
    """A limit of `rules`; the package may set it. `default`: what it is when the package says nothing, where that depends."""
    default, (label, why) = RULE_DEFAULTS[key] if default is None else default, DESIGN_ZH[key]
    value = pkg.rules[key] if key in (pkg.data.get("rules") or {}) else default
    unit = {"gear_min_depth_coef": "个模数", "gear_min_contact_ratio": "对齿"}.get(key, "mm")
    if key not in (pkg.data.get("rules") or {}):
        return _limit(key, label, op, value, unit, "engine", f"rules.{key}", "guess" if why.startswith("自己推的") else "experience", f"{why}（引擎默认）", of)
    return _limit(key, label, op, value, unit, "package", f"rules.{key}", "project",
                  "装配说明里写的" + ("（和引擎默认相同）" if value == default else f"（引擎默认 {default:g}）"), of) | (
                      {"looser_than_default": True} if (value > default if op == "<=" else value < default) else {})


def dim_limit(key: str, label: str, op: str, value: float, dim: Dim, ref: str, of: str | None = None) -> dict:
    """A limit that is a size out of the description, at the end of its range that counts."""
    why = SOURCE_ZH[dim.source] + (f"，{dim.range[0]:g}–{dim.range[1]:g}" if dim.range else "")
    return _limit(key, label, op, value, "mm", "package", ref, DIM_BASIS[dim.source], why, of)


def computed_limit(key: str, label: str, op: str, value: float, why: str, ref: str | None = None, unit: str = "mm",
                   of: str | None = None, guessed: str = "") -> dict:
    """`guessed`: what among the sizes it was worked out from is only an estimate."""
    return _limit(key, label, op, value, unit, "computed", ref, "guess" if guessed else "geometry", why + (f"；{guessed}是估的" if guessed else ""), of)


def anchor(at, text: str, part: str | None = None, measurement: str | None = None, to=None) -> dict:
    def xyz(p):
        return [round(v, 3) + 0.0 for v in (tuple(p) if not hasattr(p, "X") else (p.X, p.Y, p.Z))]
    out = {"at": xyz(at), "text": text}
    if to is not None and xyz(to) != out["at"]:
        out["to"] = xyz(to)
    return out | ({"part": part} if part else {}) | ({"measurement": measurement} if measurement else {})


def middle(h: Hole) -> tuple[float, ...]:
    return tuple((a + b) / 2 for a, b in zip(h.start, h.end))


def of_faults(faults: list[tuple[Fault, Hole | None]], at, part: str | None = None) -> Evidence:
    """Faults of holes, `at` giving the point of (hole, fault); or, with no hole, of the pin (`part`), shown at `at`."""
    found, limits, points = [], [], []
    seen: dict[str, int] = {}
    for f, h in faults:
        key = f"{f.key}.{h.id}" if h else f.key
        seen[key] = seen.get(key, 0) + 1
        key += f".{seen[key]}" if seen[key] > 1 else ""         # the same thing at two places of a hole
        label = f"{h.label} {f.label}" if h else f.label
        found.append(measured(key, label, f.value, f.unit, ref=f"holes.{h.id}" if h else None))
        if isinstance(f.limit, str):
            limits.append(engine_limit(f.limit, of=key) | {"key": f"{f.limit.split('.')[1].lower()}.{key}"})
        else:
            op, value, why = f.limit
            limits.append(computed_limit(f"allowed.{key}", label, op, value, why, unit=f.unit, of=key))
        points.append(anchor(at(h, f) if h else at, f"{label} {found[-1]['value']:g} {f.unit}", h.part if h else part, key))
    return Evidence([], [h.id for _, h in faults if h], found, limits, points)
