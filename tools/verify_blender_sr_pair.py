"""
tools/verify_blender_sr_pair.py —— 成对数值字段的"主值是哪个子节点"在真实属性树上的门禁

    <blender> --background --factory-startup --python tools/verify_blender_sr_pair.py         [-- --sample <efx 文件>]

退出码 0/1。找不到样本 -> 报错退 1，不静默全绿。

## 它防的是什么

0.4 起 EFX 结构按 REasy / re4.exe 读码给大多数成对数值起了语义化的键（`{center, spread}`、
`{min, max}`、`{min, maxExclusive}`、`{min, extra}`、`{inner, outer}`、`{start, span}`、
`{width, length}`），语义没核对过的还是 `{s, r}`（`via.Range` / `via.RangeI`，新版两个都是
`s` 在前）。**二进制首字段恒为主值**。面板、预览、`asset_link` 都靠
`model.sr_children_ordered()` / `typed_pair_info()` 定主值；旧版 vendor 的 `RangeI` 把 `r`
声明在前，当年就因为按 key 集合判形状把全部 `RangeI` 字段的两列标签画反过。

纯 Python 单测（`tests/test_sim_core.py`）在手搓的 dict 上盖住了同一套规则；这里验的是
**真实属性树**：键名和 `data_type` 由 `io_tree` 从 EfxBridge 的 JSON 填进来，能不能一路活到
面板层，只有在真 Blender 里跑一遍才知道。

## 检查项

1. 语义化成对数值的主值子节点是它那组键的第一个键。
2. `Life` 的四个 Frame 是 `{min, max}`；`Spawn.LoopNum` 是 `{min, extra}`、主值 min；
   `Velocity3D.SpeedCoef` 是 `{center, spread}`、主值 center；`EmitterShape3D` 的两个扫描角
   是 `{start, span}`。
3. 每个 `{s, r}` 节点都能被 `sr_children_ordered()` 定出主值，且主值是 `s`。
4. `{s, r}` 节点的语义谓词互斥：一个节点不会同时被判成 static/random 和 min/max。
5. `PartsStartNo` 的主值是 Min，且 Max > Min（`TypeMesh*` 上是语义化类型，`TypeGpuMesh`
   上还是 `{s, r}`，走 `is_sr_min_max_node()`）。
"""
from __future__ import annotations

import sys
from pathlib import Path

import bpy

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

_FAILED = 0


def _check(ok: bool, label: str) -> None:
    global _FAILED
    if ok:
        print(f"  PASS  {label}")
    else:
        _FAILED += 1
        print(f"  FAIL  {label}")


def _sample_paths() -> list[Path]:
    """命令行给了就用给的；否则从语料目录里挑几个。"""
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if "--sample" in argv:
        return [Path(argv[argv.index("--sample") + 1])]
    # 解包根换过一次（`MHWILDS_EXTRACT/EFX/natives/STM/...` -> `.../natives/STM/...`），两条都试。
    roots = [
        Path(r"E:\Program\Steam\steamapps\common\MonsterHunterWilds\MHWILDS_EXTRACT"
              r"\natives\STM\Art\VFX"),
        Path(r"E:\Program\Steam\steamapps\common\MonsterHunterWilds\MHWILDS_EXTRACT"
              r"\EFX\natives\STM\Art\VFX"),
    ]
    for root in roots:
        if root.is_dir():
            found = sorted(root.rglob("*.efx.5571972"))[:3]
            # 额外钉一个带 TypeMeshV2 的文件：`PartsStartNo` 只在 mesh 类 attribute 上出现，
            # 前 3 个文件里不一定有，少了它下面那条断言就等于没测。
            mesh_sample = root / "EffectEditor" / "Weapon" / "it13" / "11_it13_400.efx.5571972"
            if mesh_sample.is_file() and mesh_sample not in found:
                found.append(mesh_sample)
            if found:
                return found
    return []


def main() -> int:
    global _FAILED

    import blender_efx_re
    from blender_efx_re import bridge, io_tree, model

    blender_efx_re.register()

    samples = _sample_paths()
    if not samples:
        print("[ERROR] 找不到任何 .efx 样本——门禁不能因为没样本就算过")
        return 1

    seen_typed = 0
    seen_life = 0
    seen_start_span = 0
    seen_parts_start = 0
    seen_sr = 0
    checked_nodes = 0

    expected_typed = {
        ("Life", "AppearFrame"): ("min", "max"),
        ("Life", "KeepFrame"): ("min", "max"),
        ("Life", "VanishFrame"): ("min", "max"),
        ("Life", "KeepHoldFrame"): ("min", "max"),
        ("Spawn", "LoopNum"): ("min", "extra"),
        ("Velocity3D", "SpeedCoef"): ("center", "spread"),
        ("EmitterShape3D", "BoxScaleX"): ("start", "span"),
        ("EmitterShape3D", "BoxScaleZ"): ("start", "span"),
    }

    for sample in samples:
        print(f"=== {sample.name}")
        bpy.ops.wm.read_factory_settings(use_empty=True)
        try:
            # 走 Import 算子的数据路径（不含文件浏览器 UI），和 verify_blender_roundtrip 一致
            data = bridge.dump_efx(sample)
            io_tree.build_root_from_efxfile(data, bpy.context.scene.collection, sample.name)
        except Exception as exc:   # noqa: BLE001 —— 门禁要把失败原因打出来，不吞
            print(f"[ERROR] 导入失败: {exc}")
            return 1

        for obj in bpy.data.objects:
            if obj.get("~TYPE") != model.TYPE_ATTRIBUTE:
                continue
            attr_type = obj.efx_attr_type
            short = model.short_attr_name(attr_type)
            for node in obj.efx_fields:
                info = model.typed_pair_info(node)
                is_sr = model.is_sr_shaped(node)
                if info is None and not is_sr:
                    continue
                checked_nodes += 1
                ordered = model.sr_children_ordered(node)
                if ordered is None:
                    _check(False, f"{short}.{node.key} 定不出主值")
                    continue
                primary, secondary = ordered

                if info is not None:
                    # 1. 语义化类型：主值是这组键的第一个
                    seen_typed += 1
                    keys = info[3]
                    if primary.key != keys[0] or secondary.key != keys[1]:
                        _check(False, f"{short}.{node.key} {keys} 主/副值定成了 "
                                      f"{primary.key}/{secondary.key}")
                else:
                    # 3. `{s, r}`：主值是 s
                    seen_sr += 1
                    if primary.key != "s":
                        _check(False, f"{short}.{node.key}（{{s, r}}）主值应是 s，实得 {primary.key}")
                    # 4. 语义谓词互斥。⚠ 新增一类语义就要加进这个元组，漏了的话那个字段
                    #    会"一个谓词都不命中"，面板上什么都不画。
                    flags = (model.is_static_random_node(node, attr_type),
                             model.is_pair_min_max_node(node, attr_type),
                             model.is_sr_min_max_node(node),
                             model.is_sr_index_node(node),
                             model.is_sr_start_span_node(node, attr_type))
                    if sum(1 for f in flags if f) != 1:
                        _check(False, f"{short}.{node.key} 的语义谓词命中 {sum(flags)} 个，应恰好 1 个")

                # 2. 几个标杆字段的形状
                want = expected_typed.get((short, node.key))
                if want is not None:
                    got = info[3] if info is not None else None
                    if got != want:
                        _check(False, f"{short}.{node.key} 应是 {want}，实得 {got}")
                    if short == "Life":
                        seen_life += 1
                    if short == "EmitterShape3D":
                        seen_start_span += 1

                # 5. `PartsStartNo` 是 (Min, Max)，Max > Min。判错不会报任何错，只会让面板
                #    把两列标反、预览把区间读成"静态值+随机量"。
                if node.key == "PartsStartNo":
                    seen_parts_start += 1
                    if info is None:
                        _check(model.is_sr_min_max_node(node),
                               f"{short}.PartsStartNo（{{s, r}}）判成 min/max")
                        _check(not model.is_static_random_node(node, attr_type),
                               f"{short}.PartsStartNo 没被判成 static/random")
                    else:
                        _check(primary.key == "min", f"{short}.PartsStartNo 的主值是 min")
                    values = (model.node_to_value(primary), model.node_to_value(secondary))
                    _check(values[1] > values[0],
                           f"{short}.PartsStartNo 的 Max > Min（实得 {values}）")

    print()
    print(f"=== 扫过 {checked_nodes} 个成对数值节点（语义化 {seen_typed} / {{s, r}} {seen_sr}），"
          f"其中 Life 的 Frame 字段 {seen_life} 个、扫描角 {seen_start_span} 个")

    # 样本里必须真的出现过这几类，否则这个门禁什么也没验到
    _check(seen_typed > 0, "样本里出现过语义化成对数值")
    _check(seen_sr > 0, "样本里出现过 {s, r} 字段")
    _check(seen_life > 0, "样本里出现过 Life 的 Frame 字段")
    _check(seen_parts_start > 0, "样本里出现过 PartsStartNo（不然那几条断言等于没测）")
    _check(seen_start_span > 0, "样本里出现过 EmitterShape3D 的扫描角字段")

    if _FAILED:
        print(f"\n===== {_FAILED} FAILED")
        return 1
    print("\n===== ALL PASS")
    return 0


if __name__ == "__main__":
    # ⚠ 必须自己捕获异常再 sys.exit(1)：`blender --background --python x.py` 在脚本抛出
    # **未捕获异常**时**退出码仍然是 0**（实测），`sys.exit(main())` 那行根本轮不到执行——
    # 净效果是"门禁崩在第一行"和"门禁全过"对调用方长得一模一样，正是静默全绿。
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except BaseException:
        import traceback
        traceback.print_exc()
        sys.exit(1)
