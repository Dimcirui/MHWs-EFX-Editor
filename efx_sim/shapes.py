# -*- coding: utf-8 -*-
"""
efx_sim/shapes.py —— 字段值的读取层（`Range` / `RangeI` / `Int2` / `Vec3` / 枚举）

**behavior 不许直接读原始字段 dict，一律走 `em.f(TYPE_NAME, p)` 拿到的 `FieldView`。**
这条规矩是为"语义待补"准备的：`Range.r` 到底怎么参与抽取、`Int2` 是不是 min/max——这些
现在还是开关，如果让 behavior 直接读 dict，等标定出答案要改几十个文件。

这个文件是本仓**新写**的（上游没有对应物）：MHWI 的字段在字节层就被拍平成标量，
`值 + 抖动` 是两个独立字段；MHWs 的字段是 C# 类字段的直译，`(静态值, 随机量)` 打包在一个
`via.Range` 里，形状不一样，读法也不一样。

成对数值的形状与语义
--------------------
0.4 起 EFX 结构按 REasy / re4.exe 读码给成对数值起了语义化的键名，形状本身就说明怎么取值
（`PAIR_SHAPES`）。**第一个键恒为文件里的第一个数，也是主值。**

| JSON 形状                   | 语义                                   |
|-----------------------------|----------------------------------------|
| `{center, spread}`          | center ± spread（对称随机）            |
| `{min, max}`                | [min, max] 均匀（两端都含）            |
| `{min, maxExclusive}`       | [min, maxExclusive) 取整数             |
| `{min, extra}`              | min + [0, extra]（单侧随机）           |
| `{inner, outer}`            | 发射形状的内 / 外边界                  |
| `{start, span}`             | start + t·span                         |
| `{width, length}`           | 条带锚点                               |
| `{s, r}`                    | 语义还没核对的 via.Range / RangeI      |
| `{X,Y,Z}` 或小写            | 三维向量，`vec3()`                     |

还是 `{s, r}` 的字段默认按 (静态值, 随机量) 读；下面几张名单只覆盖这些未定型字段里本仓靠
语料判出 min/max 的那几个。已经有类型的字段不再进名单。

⚠ 名单是 `blender_efx_re/model.py` 里同名常量的**镜像**——核心层不能 import 那个文件（它要
import bpy）。`tests/test_sim_core.py` 有一条测试解析 `model.py` 断言两边一致。

约束：纯 Python，**禁 import bpy**；零第三方依赖。
"""

from . import rng as _rng
from .state import Vec3

# -- 名单镜像（源头：blender_efx_re/model.py，由单测钉住一致性）--------------

#: 成对数值的键 -> 语义，按顺序匹配（键集合两两不同）。
PAIR_SHAPES = (
    (("center", "spread"), "center_spread"),
    (("min", "max"), "min_max"),
    (("min", "maxExclusive"), "min_max_exclusive"),
    (("min", "extra"), "min_extra"),
    (("inner", "outer"), "inner_outer"),
    (("start", "span"), "start_span"),
    (("width", "length"), "anchor"),
    (("s", "r"), "range"),
)

#: 仍是 `{s,r}` 的字段里 s/r 是"索引 / 计数"的那些。`SequenceNo` 已定型为
#: `{min, maxExclusive}`，名单为空，保留接口。
SR_INDEX_FIELDS = frozenset()

#: 仍是 `{s,r}`、实测是 min/max 的字段（按字段名；`TypeGpuMesh` 上这两个还没定型）。
SR_MIN_MAX_FIELDS = frozenset({"PlaySpeed", "PartsStartNo"})

#: `SR_MIN_MAX_FIELDS` 里上界取不到（`[min, max)`）的那些。
HALF_OPEN_MAX_FIELDS = frozenset({"PartsStartNo"})

#: `Int2{x,y}` 是 min/max 的字段。新版这三个已是 `{min,max}`，名单只给旧数据兜底。
MIN_MAX_INT2_FIELDS = frozenset({"SpawnNum", "IntervalFrame", "EmitterDelayFrame"})

#: 仍是 `{s,r}`、语料判出是 (min, max) 的字段，键是 `(类型短名, 字段名)`。判据：副值 < 主值
#: 0 例，且"副值 == 主值且主值 ≠ 0"占比高（static/random 下那等于"浮动幅度恰好等于基值"）。
#: 括号里是那个占比。同一批判出的 Life 四个 Frame、EmitterShape3D.Range*、PtCollision、
#: UVSequenceModifier 在新结构里已有类型，不再列。
PAIR_MIN_MAX_FIELDS = frozenset({
    ("PlaneCollider", "BounceNum"),                  # 54.0%  (1,1) (1,2) (2,3)
    ("PlaneCollider", "BounceRate"),                 # 16.1%  (0.4,0.5) (0.5,0.8)
    ("PlaneCollider", "IdleTime"),                   # 12.6%  (10,10) (60,60) (500,500)
    ("EmitterHSV", "Range1"),                        # 77.5%  (100,100) (100,650)
    ("EmitterHSV", "Range3"),                        # 75.0%  (100,100) (240,650)
    ("TexelChannelOperator", "Keep"),                # 26.3%  (20,60) (100,100) (0,5)
    ("TexelChannelOperator", "Vanish"),              # 73.7%  (80,80) (20,20)
    # 2026-09-18 用户实机测试：改这一对会让衰减区沿对应轴伸缩，按区间读。
    ("Attractor", "AttractShapeSizeX"),
    ("Attractor", "AttractShapeSizeY"),
    ("Attractor", "AttractShapeSizeZ"),
})

_XYZ_UPPER = ("X", "Y", "Z")
_XYZ_LOWER = ("x", "y", "z")


def pair_shape(v):
    """成对数值 dict -> `(主键, 副键, 语义)`；不是成对数值返回 `None`。"""
    if not isinstance(v, dict):
        return None
    for keys, kind in PAIR_SHAPES:
        if keys[0] in v and keys[1] in v:
            return keys[0], keys[1], kind
    if "x" in v and "y" in v and "z" not in v:
        return "x", "y", "int2"
    return None


def _primary_secondary(v):
    """成对数值 -> `(主值, 副值)`。主值恒为文件里的第一个数（`PAIR_SHAPES` 的第一个键）。"""
    shape = pair_shape(v)
    if shape is None:
        raise KeyError("not a pair: %r" % (sorted(v) if isinstance(v, dict) else v,))
    return v[shape[0]], v[shape[1]]


class FieldShapeError(ValueError):
    """字段的实际形状和调用方要求的读法对不上。

    **故意抛而不是静默退回默认值**：形状对不上说明 behavior 的假设错了（vendor 升级改了
    字段类型、或者抄错了字段名），静默容忍只会产出一个看起来正常、数值全错的预览。
    """


class FieldView(object):
    """一个 attribute 的字段 dict 的只读视图。

    `raw` 就是 `model.children_to_dict(attr_obj.efx_fields)` 的产物（也就是导出时喂给
    EfxBridge 的那份 dict，去掉 `$type`/`UniqueID`/`Version`/`type`/`IsTypeAttribute`）。
    """

    __slots__ = ("raw", "type_name")

    def __init__(self, raw, type_name=""):
        self.raw = raw or {}
        self.type_name = type_name

    # -- 基础 --------------------------------------------------------------
    def has(self, key):
        return key in self.raw

    def get(self, key, default=None):
        return self.raw.get(key, default)

    def _need(self, key):
        v = self.raw.get(key)
        if v is None:
            raise FieldShapeError("%s 没有字段 %r" % (self.type_name or "<attr>", key))
        return v

    # -- 标量 --------------------------------------------------------------
    def f(self, key, default=0.0):
        """浮点标量。字段缺失或不是数值 → `default`。"""
        v = self.raw.get(key)
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return float(default)
        return float(v)

    def i(self, key, default=0):
        """整数 / 枚举。枚举在 JSON 里是纯整数（实测），但对 `"RotationOrder_XYZ"` 这种
        字符串形式也容忍——取下划线后的部分解析不了就退回 `default`。"""
        v = self.raw.get(key)
        if isinstance(v, bool):
            return int(v)
        if isinstance(v, (int, float)):
            return int(v)
        if isinstance(v, str):
            try:
                return int(v)
            except ValueError:
                return int(default)
        return int(default)

    def b(self, key, default=False):
        v = self.raw.get(key)
        if isinstance(v, bool):
            return v
        if isinstance(v, (int, float)):
            return bool(v)
        return bool(default)

    def s(self, key, default=""):
        v = self.raw.get(key)
        return v if isinstance(v, str) else default

    # -- 向量 --------------------------------------------------------------
    def vec3(self, key, default=None):
        """`{X,Y,Z}`（Vector3）或 `{x,y,z}`（Int3/PaddedVec3）→ `Vec3`。"""
        v = self.raw.get(key)
        if not isinstance(v, dict):
            if default is not None:
                return default.copy()
            raise FieldShapeError("%s.%s 不是三维向量: %r" % (self.type_name, key, v))
        for order in (_XYZ_UPPER, _XYZ_LOWER):
            if all(k in v for k in order):
                return Vec3(v[order[0]], v[order[1]], v[order[2]])
        if default is not None:
            return default.copy()
        raise FieldShapeError("%s.%s 的键不是 XYZ/xyz: %r" % (self.type_name, key, sorted(v)))

    # -- 成对数值 ----------------------------------------------------------
    def pair_kind(self, key):
        """字段的成对语义（`PAIR_SHAPES` 的语义名，或 `"int2"`）；不是成对数值返回 `None`。"""
        shape = pair_shape(self.raw.get(key))
        return shape[2] if shape else None

    def pair(self, key, default=(0.0, 0.0)):
        """任意成对数值 -> `(主值, 副值)`，不解释语义。用来判断"是不是默认值"这类事。"""
        v = self.raw.get(key)
        if pair_shape(v) is None:
            return (float(default[0]), float(default[1]))
        a, b = _primary_secondary(v)
        return (float(a), float(b))

    def sr(self, key, default=(0.0, 0.0)):
        """(静态值, 随机量)：只接受 `{center, spread}` 和未定型的 `{s, r}`。其他语义直接抛，
        免得按错误语义读。"""
        kind = self.pair_kind(key)
        if kind is None:
            return (float(default[0]), float(default[1]))
        if kind == "range":
            if (self.type_name, key) in PAIR_MIN_MAX_FIELDS or key in SR_MIN_MAX_FIELDS:
                raise FieldShapeError(
                    "%s.%s 是 (min, max) 语义，不能按 static/random 读，用 min_max_pair()"
                    % (self.type_name, key))
        elif kind != "center_spread":
            raise FieldShapeError(
                "%s.%s 是 %s，不是 (静态值, 随机量)；用 pair() / min_max_pair() / roll()"
                % (self.type_name, key, kind))
        return self.pair(key, default)

    def min_max_pair(self, key, default=(0.0, 0.0)):
        """区间语义的成对数值 -> `(min, max)`。`{min, extra}` 换算成 `(min, min + extra)`，
        `{min, maxExclusive}` 原样给 `(min, maxExclusive)`。"""
        kind = self.pair_kind(key)
        if kind is None:
            return (float(default[0]), float(default[1]))
        a, b = self.pair(key, default)
        if kind in ("min_max", "min_max_exclusive", "int2"):
            return (a, b)
        if kind == "min_extra":
            return (a, a + b)
        if kind == "range" and ((self.type_name, key) in PAIR_MIN_MAX_FIELDS
                                or key in SR_MIN_MAX_FIELDS):
            return (a, b)
        raise FieldShapeError("%s.%s 是 %s，不是区间语义" % (self.type_name, key, kind))

    def roll_sr_min_max_int(self, key, rng):
        """整数区间 -> 抽一个整数。`{min, maxExclusive}` 和 `HALF_OPEN_MAX_FIELDS` 上界不含。"""
        lo, hi = self.min_max_pair(key)
        lo = int(lo)
        hi = int(hi)
        if self.pair_kind(key) == "min_max_exclusive" or key in HALF_OPEN_MAX_FIELDS:
            hi -= 1
        if hi <= lo:
            return lo
        return _rng.roll_uniform_int(lo, hi, rng)

    def sr_index(self, key):
        """`SequenceNo`（`{min, maxExclusive}`）-> `(min, maxExclusive)`。"""
        return self.min_max_pair(key)

    def sr_min_max(self, key):
        """`PatternNo` / `PlaySpeed` 这类区间 -> `(min, max)`。"""
        return self.min_max_pair(key)

    # -- Int2 --------------------------------------------------------------
    def xy(self, key, default=(0, 0)):
        """`Int2{x,y}` → `(x, y)`，不解释语义。"""
        v = self.raw.get(key)
        if not isinstance(v, dict) or "x" not in v or "y" not in v:
            return (default[0], default[1])
        return (v["x"], v["y"])

    def min_max(self, key, default=(0, 0)):
        """整数 min/max（`{min, max}`，旧数据是 `Int2{x,y}`）→ `(min, max)`，原样不交换。"""
        v = self.raw.get(key)
        if isinstance(v, dict) and "min" in v and "max" in v:
            return (v["min"], v["max"])
        if key not in MIN_MAX_INT2_FIELDS:
            raise FieldShapeError(
                "%s.%s 不是 {min,max}，也不在 MIN_MAX_INT2_FIELDS 里" % (self.type_name, key))
        return self.xy(key, default)

    # -- 抽取（把成对数值变成一个具体值）------------------------------------
    def roll(self, key, rng, mode=_rng.DIST_SYMMETRIC, default=(0.0, 0.0)):
        """成对数值 → 抽一个浮点值，按形状选公式；只有未定型的 `{s,r}` 才看 `mode`。"""
        kind = self.pair_kind(key)
        if kind in ("min_max", "min_extra", "min_max_exclusive"):
            lo, hi = self.min_max_pair(key, default)
            return _rng.roll_uniform(lo, hi, rng)
        s, r = self.sr(key, default)
        if kind == "center_spread":
            mode = _rng.DIST_SYMMETRIC
        return _rng.roll_static_random(s, r, rng, mode)

    def roll_int(self, key, rng, mode=_rng.DIST_SYMMETRIC, default=(0, 0)):
        """整数成对数值 → 抽一个整数。"""
        kind = self.pair_kind(key)
        if kind in ("min_max", "min_extra", "int2"):
            lo, hi = self.min_max_pair(key, default)
            return _rng.roll_uniform_int(int(lo), int(hi), rng)
        if kind == "min_max_exclusive":
            return self.roll_sr_min_max_int(key, rng)
        s, r = self.sr(key, default)
        if kind == "center_spread":
            mode = _rng.DIST_SYMMETRIC
        return _rng.roll_static_random_int(s, r, rng, mode)

    def roll_min_max_int(self, key, rng, default=(0, 0)):
        """整数 min/max → 抽一个整数值。"""
        lo, hi = self.min_max(key, default)
        return _rng.roll_uniform_int(lo, hi, rng)

    def roll_min_max_pair(self, key, rng, default=(0.0, 0.0)):
        """区间语义的成对数值 → 抽一个浮点值。"""
        lo, hi = self.min_max_pair(key, default)
        return _rng.roll_uniform(lo, hi, rng)

    def roll_min_max_pair_int(self, key, rng, default=(0, 0)):
        """区间语义的成对数值 → 抽一个整数值（`Life` 的帧数用这个）。"""
        lo, hi = self.min_max_pair(key, default)
        return _rng.roll_uniform_int(int(lo), int(hi), rng)

    def roll_vec3(self, key_x, key_y, key_z, rng, mode=_rng.DIST_SYMMETRIC):
        """三个成对字段合成一个向量（`Velocity3D.DirectionVectorX/Y/Z` 那种）。"""
        return Vec3(self.roll(key_x, rng, mode),
                    self.roll(key_y, rng, mode),
                    self.roll(key_z, rng, mode))

    def __repr__(self):
        return "<FieldView %s %d fields>" % (self.type_name or "?", len(self.raw))
