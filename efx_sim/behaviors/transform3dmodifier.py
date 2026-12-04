# -*- coding: utf-8 -*-
"""
efx_sim/behaviors/transform3dmodifier.py —— `Transform3DModifier`（Entry 持续变换），P0.5 猜测实现

字段名是 REasy 的引擎名，每个量都是 `{center, spread}`：

    Flags                   启用了哪几组子功能，位含义未破解，本 behavior 不读
    Translate{X,Y,Z}        位移增量（一次性）
    Rotate{X,Y,Z}           旋转增量（一次性，弧度）
    Scale{X,Y,Z}            缩放增量（一次性），**叠加在 1.0 基准上**，0 = 不额外缩放
    Translate{X,Y,Z}Add     位移速度（持续，每帧叠加），配 …AddCoef 变动系数
    Rotate{X,Y,Z}Add        角速度，同上
    Scale{X,Y,Z}Add         缩放速度（累加式增量），同上

变动系数按 `Velocity3D.SpeedCoef` 的模型处理：每帧对速度自乘一次，1 = 匀速。

⚠ 这些字段没有游戏内实测，名字给了含义，但累加方式、时间基仍是推断，`on_emitter_init`
会 note 一条。

时间基未定，按**逐帧**（不乘 `dt`）处理，理由：`Velocity3D.SpeedCoef` 已确认是逐帧乘一次、
不受 `velocity_unit`（per_second/per_frame）影响，这里的"变动系数"字段取值分布和它几乎
同一个模子刻出来的（0.0/~1.0 双峰），推测速度本身也是同一套逐帧模型，不是按秒积分。
**这条假设和字段语义一样未经实测**，跟着 note 一起提醒。

和 `transform3d.py` 的接口约定：两者都写 `em.drift`/`em.rotation_drift`/`em.scale_drift`，
不能互相覆盖——**ORDER 必须比 Transform3D 的 -10 大**（本类用 -5，同一帧内 Transform3D 先
跑），这里读到的是 Transform3D 已经写过的值，往上叠加/相乘，不是推倒重写。`em.drift`/
`em.rotation_drift` 是加法合成，`em.scale_drift` 是乘法合成（比例量）——这两条合成规则和
`transform3d.py` 模块说明里"origin = host_origin + drift"的既有约定一致，缩放的"1.0=不缩放"
基准也是抄它的。

⚠ **`em.has("Transform3D")` 决定当前帧要不要先"退掉"自己上一帧加过的量**：`transform3d.py`
每帧是**整体重算再赋值**（`em.drift = current_pos - base_pos`），不是累加——它在的话，
这一帧轮到我的时候 `em.drift` 已经是它重新算好的干净值，我只管把这一帧该加的量加上去，
不用管上一帧我加过什么。但**这个 entry 完全没有 `Transform3D` 属性**（`efx_sim` 里到处
可见的常态：静态位移/旋转/缩放没人写、只有这个 Modifier 一个 behavior 在动 `em.drift`）
时，压根没人在我之前重置它——`em.drift` 一直是"我上一帧算完留下的那个值"，这时候如果
还是直接 `+=`，我上一帧已经加过的静态增量（`pos_delta` 这种不随时间变化的部分）会被
每一帧重复叠加、线性发散。所以没有 `Transform3D` 时改成"先减掉我上一帧加的总量，再加
这一帧的总量"——`em.user` 记一份"我上次一共加了多少"，代数上等价于每帧都在一个干净
基准上重新算一遍，效果和 `Transform3D` 在场时完全一致，只是没有别人替我们保持这份干净
基准，只能自己维护。缩放同理，只是"减/加"换成"除/乘"。

约束：纯 Python，**禁 import bpy**；零第三方依赖。
"""

from ..registry import Behavior, register
from ..stages import FORCE
from ..state import Vec3

TYPE_NAME = "Transform3DModifier"

_SCALE_NEUTRAL = Vec3(1.0, 1.0, 1.0)

_STATIC_KEY = "_t3dm_static"          # (pos_delta, rot_delta, scale_delta) 一次性抽样结果
_VEL_KEY = "_t3dm_velocity"           # (pos_vel, pos_coef, rot_vel, rot_coef, scale_vel, scale_coef)
_ACCUM_KEY = "_t3dm_accum"            # (pos_accum, rot_accum, scale_accum) 逐帧累计
_LAST_APPLIED_KEY = "_t3dm_last_applied"  # 上一帧实际加/乘进 em.* 的量，没有 Transform3D 时用来退位
_SCALE_EPS = 1e-6


def _roll_axis3(f, prefix, suffix, rng):
    """`<prefix>X<suffix>` / `Y` / `Z` 三个 `{center, spread}` 各抽一次，拼成 Vec3。"""
    return Vec3(*(f.roll(prefix + axis + suffix, rng) for axis in "XYZ"))


@register(TYPE_NAME)
class Transform3DModifier(Behavior):
    """FORCE 阶段：叠加位移/旋转/缩放的静态随机增量 + 持续速度，见模块说明。
    ORDER 必须晚于 `Transform3D`（-10），才能在它写完 `em.drift` 等三个量之后再叠加。"""

    STAGE = FORCE
    ORDER = -5

    def on_emitter_init(self, em, rng):
        f = em.f(TYPE_NAME)
        if f is None:
            return
        em.note("Transform3DModifier 没有游戏内实测，累加方式和逐帧不乘 dt 的时间基是推断，"
                 "预览效果可能和游戏里不符")

        pos_delta = _roll_axis3(f, "Translate", "", rng)
        rot_delta = _roll_axis3(f, "Rotate", "", rng)
        scale_delta = _roll_axis3(f, "Scale", "", rng)
        em.user[_STATIC_KEY] = (pos_delta, rot_delta, scale_delta)

        pos_vel = _roll_axis3(f, "Translate", "Add", rng)
        pos_coef = _roll_axis3(f, "Translate", "AddCoef", rng)
        rot_vel = _roll_axis3(f, "Rotate", "Add", rng)
        rot_coef = _roll_axis3(f, "Rotate", "AddCoef", rng)
        scale_vel = _roll_axis3(f, "Scale", "Add", rng)
        scale_coef = _roll_axis3(f, "Scale", "AddCoef", rng)
        # 变动系数字段全语料默认恒为 0（不是 1）——和"变动系数=1 匀速"的语义矛盾，猜测是
        # "没设置"和"设置成 1.0 匀速"在编辑器里长得一样、字段真实默认值就是 0，这里按"系数
        # 0 视为 1（不变）"处理，否则没设置过这组字段的绝大多数 entry 会在第一帧就把速度乘成 0。
        pos_coef = Vec3(*(c if c != 0.0 else 1.0 for c in pos_coef))
        rot_coef = Vec3(*(c if c != 0.0 else 1.0 for c in rot_coef))
        scale_coef = Vec3(*(c if c != 0.0 else 1.0 for c in scale_coef))
        em.user[_VEL_KEY] = [pos_vel, pos_coef, rot_vel, rot_coef, scale_vel, scale_coef]
        em.user[_ACCUM_KEY] = [Vec3(), Vec3(), Vec3()]
        em.user[_LAST_APPLIED_KEY] = [Vec3(), Vec3(), _SCALE_NEUTRAL.copy()]

    def on_emitter_step(self, em):
        f = em.f(TYPE_NAME)
        if f is None:
            return
        pos_delta, rot_delta, scale_delta = em.user[_STATIC_KEY]
        pos_vel, pos_coef, rot_vel, rot_coef, scale_vel, scale_coef = em.user[_VEL_KEY]
        pos_accum, rot_accum, scale_accum = em.user[_ACCUM_KEY]

        # 速度每帧先自乘一次系数（同 Velocity3D.SpeedCoef 模型），再累加——顺序和
        # on_particle_step() 里 `p.vel *= coef` 在 `p.pos += p.vel * dt` 之前一致。
        pos_vel = pos_vel * pos_coef
        rot_vel = rot_vel * rot_coef
        scale_vel = scale_vel * scale_coef
        em.user[_VEL_KEY][0] = pos_vel
        em.user[_VEL_KEY][2] = rot_vel
        em.user[_VEL_KEY][4] = scale_vel

        pos_accum = pos_accum + pos_vel
        rot_accum = rot_accum + rot_vel
        scale_accum = scale_accum + scale_vel
        em.user[_ACCUM_KEY] = [pos_accum, rot_accum, scale_accum]

        pos_total = pos_delta + pos_accum
        rot_total = rot_delta + rot_accum
        # 缩放是比例量：静态/持续两部分都按"叠加在 1.0 基准上的增量"读（见模块说明），
        # 先合成成一个乘数再和 Transform3D 已经算好的比例相乘，不是相加。
        scale_total = _SCALE_NEUTRAL + scale_delta + scale_accum

        last_pos, last_rot, last_scale = em.user[_LAST_APPLIED_KEY]
        if not em.has("Transform3D"):
            # 没人在我之前把 em.drift 等三个量重置成干净基准——先退掉我自己上一帧加/乘
            # 过的量，代数上等价于每帧都在干净基准上重新算一遍（见模块说明）。
            em.drift = em.drift - last_pos
            em.rotation_drift = em.rotation_drift - last_rot
            if abs(last_scale.x) > _SCALE_EPS and abs(last_scale.y) > _SCALE_EPS and abs(last_scale.z) > _SCALE_EPS:
                em.scale_drift = Vec3(em.scale_drift.x / last_scale.x,
                                      em.scale_drift.y / last_scale.y,
                                      em.scale_drift.z / last_scale.z)
            else:
                em.note("Transform3DModifier：缩放比例分量过小无法安全退位，"
                        "本帧缩放增量可能和上一帧重复叠加")

        em.drift = em.drift + pos_total
        em.rotation_drift = em.rotation_drift + rot_total
        em.scale_drift = em.scale_drift * scale_total
        em.user[_LAST_APPLIED_KEY] = [pos_total, rot_total, scale_total]
