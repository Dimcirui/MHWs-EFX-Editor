# -*- coding: utf-8 -*-
"""
efx_sim/behaviors/attractor.py —— `Attractor`（吸引子）

字段名是 REasy 的引擎名，公式取自 RE4 exe（RE-MotionVfxStudio 读 billboardcompute
UpdateAttractor 得到，见 vendor `EfxMiscStructs.cs` 里 `EFXAttributeAttractorRE4` 的注释），
和本仓 2026-09-17/18 的实机测试一致：

    k = |目标 − 位置| > ReversalDistance ? 1 : −ReversalForceScale
    v += normalize(目标 − 位置) · ForceScale · k · dt        大小恒定，与距离无关
    v −= 0.5 · ForceResist · v·|v| · min(dt, 1/60)           逐分量二次阻力

- 吸引力大小恒定，所以粒子绕目标往返；ForceScale 越大往返越快（实测 1 / 3.5 两档）。
- 进入反推距离后吸引变推出，粒子停在这层壳附近（实测"0.5 变慢、1.0 几乎停住"）。
- 阻力逐分量算，各轴独立衰减，粒子群会从球壳压成正八面体再压成十字（实测）。
- 超出 InfluenceRadius 完全不受力，-1 不限（实测）。
- 衰减区：到目标点的距离在 AttenuationRadius 以内时，速度每帧额外乘 AttenuationRate
  （实测是叠加在正常吸引之上的乘数）。

目标点由 Flags 低 2 位（attractPosType）决定：

    0 Offset   = AttractOffset（发射器局部）
    1 Joint    = 骨骼 + AttractOffset；预览没有骨骼，按 Offset 处理
    2 World    = AttractPosition + AttractOffset
    3 SpawnPos = 粒子自己的出生点

⚠ 预览全部在发射器局部坐标里算，World 模式等于假设发射器在世界原点、没有旋转。

没做的：吸引形状（Flags 位 3–5、AttractShapeSize*、AttractShapeRotation），预览把衰减区
当成以目标点为球心的球；非默认值时 note。

约束：纯 Python，**禁 import bpy**；零第三方依赖。
"""

from .. import rng as _rng
from ..registry import Behavior, register
from ..stages import FORCE
from ..state import Vec3

TYPE_NAME = "Attractor"

_MODE_MASK = 3
_MODE_OFFSET = 0
_MODE_JOINT = 1
_MODE_WORLD = 2
_MODE_SPAWN_POS = 3

_SHAPE_MASK = 24          # 位 3–4 attractShapeType
_RESIST_DT_CAP = 1.0 / 60.0


@register(TYPE_NAME)
class Attractor(Behavior):
    """FORCE 阶段：只写 `p.vel`，位置积分交给 `Velocity3D`（INTEGRATE 阶段，排在本阶段之后）。"""

    STAGE = FORCE
    ORDER = 100

    def on_emitter_init(self, em, rng):
        f = em.f(TYPE_NAME)
        if f is None:
            return

        flags = f.i("Flags")
        mode = flags & _MODE_MASK
        if mode == _MODE_JOINT:
            em.note("Attractor 的吸引目标是骨骼（attractPosType=1），预览没有骨骼，按发射器"
                    "位置 + 偏移处理")
        elif mode == _MODE_WORLD:
            em.note("Attractor 的吸引目标是世界坐标（attractPosType=2），预览假设发射器在"
                    "世界原点、没有旋转，实际位置或朝向不同时会和游戏里不一致")

        if flags & _SHAPE_MASK:
            em.note("Attractor 打开了吸引形状（Flags 位 3–4），预览不画形状，衰减区按以目标点"
                    "为球心的球处理")

    def on_particle_spawn(self, p, em, rng):
        f = em.f(TYPE_NAME)
        if f is None:
            return
        sym = _rng.DIST_SYMMETRIC
        p.rolled["attractor_force"] = _rng.roll_static_random(
            f.f("ForceScale"), f.f("ForceScaleRandom"), rng, sym)
        p.rolled["attractor_reversal"] = _rng.roll_static_random(
            f.f("ReversalForceScale"), f.f("ReversalForceScaleRandom"), rng, sym)
        p.rolled["attractor_reversal_dist"] = _rng.roll_static_random(
            f.f("ReversalDistance"), f.f("ReversalDistanceRandom"), rng, sym)
        p.rolled["attractor_atten"] = f.roll(
            "AttenuationRate", rng, em.config.random_dist, default=(1.0, 0.0))
        p.rolled["attractor_delay"] = max(0, int(round(f.roll(
            "DelayFrame", rng, em.config.random_dist))))

    def on_particle_step(self, p, em):
        f = em.f(TYPE_NAME)
        if f is None:
            return
        if p.age < p.rolled.get("attractor_delay", 0):
            return
        dt = em.config.dt()

        mode = f.i("Flags") & _MODE_MASK
        if mode == _MODE_SPAWN_POS:
            target = p.spawn_pos
        else:
            target = f.vec3("AttractOffset", Vec3())
            if mode == _MODE_WORLD:
                target = target + f.vec3("AttractPosition", Vec3())

        delta = target - p.pos
        dist = delta.length()

        influence = f.f("InfluenceRadius", -1.0)
        if influence >= 0.0 and dist > influence:
            return  # 超出作用半径：完全不受力（实测）

        force = p.rolled.get("attractor_force", 0.0)
        if force != 0.0 and dist > 1e-9:
            k = 1.0 if dist > p.rolled.get("attractor_reversal_dist", 0.0) \
                else -p.rolled.get("attractor_reversal", 0.0)
            p.vel = p.vel + delta * (force * k * dt / dist)

        resist = f.f("ForceResist")
        if resist != 0.0:
            c = 0.5 * resist * min(dt, _RESIST_DT_CAP)
            v = p.vel
            p.vel = Vec3(v.x - c * v.x * abs(v.x),
                         v.y - c * v.y * abs(v.y),
                         v.z - c * v.z * abs(v.z))

        atten_r = f.f("AttenuationRadius")
        if atten_r > 0.0 and dist <= atten_r:
            mult = p.rolled.get("attractor_atten", 1.0)
            if mult != 1.0:
                p.vel = p.vel * mult
