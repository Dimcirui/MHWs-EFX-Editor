# -*- coding: utf-8 -*-
"""
efx_sim/behaviors/ribbonfollow.py —— `TypeRibbonFollow`（轨迹跟随条带：由粒子历史位置连成
的折线，姊妹项目 EFX-Editor（MHWI）"条带"三档——ribbonMode 0=轨迹跟随/1=定长面片/2=柔体链
——里的第一档，见 `ribbonlength.py` 模块说明。MHWs 这边同一个概念拆成了不同的属性类型：
`TypeRibbonFollow` 对应"轨迹跟随"，`TypeRibbonLength` 对应"定长面片"。

几何取自 `Particle.trail`（`Simulator` 逐帧记录，旧→新，见 `state.py`/`simulator.py`），
不是解析式算出来的——这是它和 `TypeRibbonLength` 唯一的本质区别，其余字段读法基本照抄
（`Width`/`SizeScalar`/`Color` 同 `ribbonlength.py`）。声明 `NEEDS_TRAIL = True` 打开
全局轨迹记录（见 `registry.Behavior.NEEDS_TRAIL` 的说明）。

字段判据（`EfxBridge fieldstats`，MHWs 全语料 1431 个实例）
------------------------------------------------------------
    SizeScalar/Width   {s, r}  同 `TypeRibbonLength`：总体倍率 + 宽度，乘 `p.scale.x`
    Color/ColorRange   Color   染色模型同 `TypeBillboard3D`，P0 只取 `Color`

P0 只画等宽等色的原始折线
--------------------------
下面这些字段都还没有语料/实机验证过读法，猜错了比"没做"更容易误导人，P0 不猜、只记 note：

    ShapeDivision / SplineDivision / IntervalFrame
        条带截面细分、样条细分、采样间隔（帧）。Wilds 用的是 `TypeRibbonFollowV2` 布局，
        旧版按旧布局读，这几个字段都错了位。插值算法没有实机确认，非零时 note。
    StretchDistance
        `{s, r}`，拉伸距离，语义没核对，不消费。
    FlagsFollow
        跟随方式的位标志，语义未定，只在取值跳出最常见两档时 note。
    GhostStretch
        `{s, r}`，语义未定，只在非默认值（`(1.0, 0.0)`）时 note。
    ColorPlaceHead / ColorPlacePlace1 / ColorPlacePlace2 / ColorPlacePlace1Ratio / ColorPlacePlace2Ratio
    ScalePlaceHead / ScalePlacePlace1 / ScalePlacePlace2 / ScalePlacePlace1Ratio / ScalePlacePlace2Ratio
        同 `TypeRibbonLength` 的沿长度渐变家族，语义未定，不实现。
    FadeByTwistMin / FadeByTwistMax
        名字暗示按扭转角衰减透明度，`TypeRibbonLength` 没有这两个字段（RE3 才加，MHWs
        独有）。默认值 1.0（不衰减），非默认时 note。
    ColorRate / Intensity / AlphaRate / EdgeBlendRange / ShadowMultiplier / FadeSide /
    TexRepeatNum / Flags / BlendTypeParamsFlags
        同 `TypeRibbonLength` 的处境：P0 只画纯色片，不做光照/边缘渐变/贴图重复/混合模式。

约束：纯 Python，**禁 import bpy**；零第三方依赖。
"""

from ..registry import Behavior, register
from ..stages import RENDER_BODY
from ..state import RenderItem

TYPE_NAME = "TypeRibbonFollow"

_UINT32_MAX = 0xFFFFFFFF

_NOT_CONSUMED_ALWAYS = ("ColorRate", "Intensity", "AlphaRate", "EdgeBlendRange",
                        "ShadowMultiplier", "FadeSide", "TexRepeatNum")
_NOT_CONSUMED_GRADIENT = ("ColorPlaceHead", "ColorPlacePlace1", "ColorPlacePlace2",
                          "ColorPlacePlace1Ratio", "ColorPlacePlace2Ratio",
                          "ScalePlaceHead", "ScalePlacePlace1", "ScalePlacePlace2",
                          "ScalePlacePlace1Ratio", "ScalePlacePlace2Ratio")


def _unpack_rgba(raw):
    """同 `billboard3d.unpack_rgba`：`{"rgba": <uint32>}` -> `(r, g, b, a)`，低字节 R。"""
    raw = int(raw) & _UINT32_MAX
    return ((raw & 0xFF) / 255.0,
            ((raw >> 8) & 0xFF) / 255.0,
            ((raw >> 16) & 0xFF) / 255.0,
            ((raw >> 24) & 0xFF) / 255.0)


def _color_of(f, key, default=(1.0, 1.0, 1.0, 1.0)):
    v = f.get(key)
    if isinstance(v, dict) and "rgba" in v:
        return _unpack_rgba(v["rgba"])
    return default


@register(TYPE_NAME)
class TypeRibbonFollow(Behavior):
    """RENDER_BODY 阶段：产出 kind='RIBBON' 的轨迹跟随条带（几何取自 `p.trail`，见模块
    说明；不消费颜色/宽度渐变，全程等宽等色）。"""

    STAGE = RENDER_BODY
    ORDER = 100
    NEEDS_TRAIL = True

    def on_emitter_init(self, em, rng):
        f = em.f(TYPE_NAME)
        if f is None:
            return
        for key in ("Flags", "BlendTypeParamsFlags"):
            if f.i(key):
                em.note("TypeRibbonFollow.%s=%d 未参与模拟（疑似混合/形状变体，取值语义"
                        "未确认）" % (key, f.i(key)))
        for key in _NOT_CONSUMED_ALWAYS:
            if f.has(key):
                em.note("TypeRibbonFollow.%s 未参与模拟（P0 只画等宽等色的折线）" % key)
        for key in _NOT_CONSUMED_GRADIENT:
            if f.has(key):
                em.note("TypeRibbonFollow.%s 未参与模拟（沿长度的渐变未实现，语义未确认）"
                        % key)
        for key in ("ShapeDivision", "SplineDivision", "IntervalFrame"):
            if f.i(key):
                em.note("TypeRibbonFollow.%s=%d 未参与模拟" % (key, f.i(key)))
        if f.has("StretchDistance") and f.pair("StretchDistance") != (0.0, 0.0):
            em.note("TypeRibbonFollow.StretchDistance 非零，未参与模拟")
        if f.i("FlagsFollow"):
            em.note("TypeRibbonFollow.FlagsFollow=%d 未参与模拟" % f.i("FlagsFollow"))
        if f.has("GhostStretch") and f.pair("GhostStretch") != (1.0, 0.0):
            em.note("TypeRibbonFollow.GhostStretch 非默认值，未参与模拟")
        for key in ("FadeByTwistMin", "FadeByTwistMax"):
            if f.has(key) and f.f(key, 1.0) != 1.0:
                em.note("TypeRibbonFollow.%s 非默认值，未参与模拟（语义未确认）" % key)

    def on_particle_spawn(self, p, em, rng):
        f = em.f(TYPE_NAME)
        if f is None:
            return
        mode = em.config.random_dist
        scalar = f.roll("SizeScalar", rng, mode, default=(1.0, 0.0))
        p.rolled["rf_width"] = f.roll("Width", rng, mode, default=(1.0, 0.0)) * scalar
        p.rolled["rf_color"] = _color_of(f, "Color")

    def build_render(self, p, em, view, item):
        f = em.f(TYPE_NAME)
        if f is None:
            return item

        width = p.rolled.get("rf_width", 0.0) * p.scale.x
        col = p.rolled.get("rf_color", (1.0, 1.0, 1.0, 1.0))
        half = max(1e-5, 0.5 * width)

        #: `p.trail` 由 `Simulator` 每帧末尾追加，旧→新；新生成的粒子在它出生的这一帧
        #: 就已经有 1 个点（同一帧内先 spawn 后追加轨迹，见 simulator.py::step()）。少于
        #: 2 个点没法组成一条带（至少要有 base/tip 两端），复制当前点垫成零长度的退化条带，
        #: 不是留一个 None 让上层猜要不要画。
        trail = p.trail if len(p.trail) >= 2 else [p.pos, p.pos]
        points = [(pos.copy(), half, 1.0) for pos in trail]

        it = RenderItem(kind="RIBBON", pos=points[-1][0].copy())
        it.points = points
        it.color = [col[0] * p.color[0], col[1] * p.color[1], col[2] * p.color[2],
                    col[3] * p.alpha]
        it.blend = "ALPHA"
        return it
