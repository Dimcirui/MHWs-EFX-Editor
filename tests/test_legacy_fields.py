# -*- coding: utf-8 -*-
"""
tests/test_legacy_fields.py —— `blender_efx_re/legacy_fields.py` 的旧字段名迁移

    python -m unittest discover -s tests

旧版插件存下的 Entry 预设、剪贴板和 .blend 树在面板和导出前都要过一遍 `migrate()`。这里钉住
映射表里按荒野布局核对过的几处：Spawn 的 Revival 范围、MaterialClip 的 valueComponent、
PtPathTranslate 的逐条路径参数，以及新结构里没有的旧字段要从 dict 里删掉。
"""

import importlib.util
import os
import struct
import unittest

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location(
    "legacy_fields", os.path.join(_REPO_ROOT, "blender_efx_re", "legacy_fields.py"))
legacy_fields = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(legacy_fields)

_SPAWN = "ReeLib.Efx.Structs.Basic.EFXAttributeSpawn"
_MESH_CLIP = "ReeLib.Efx.Structs.Main.EFXAttributeTypeMeshClip"
_PATH = "ReeLib.Efx.Structs.Pt.EFXAttributePtPathTranslate"


class SpawnTests(unittest.TestCase):
    def _old_spawn(self):
        return {
            "$type": _SPAWN,
            "UseSpawnFrameInt": 0,
            "UseRevival": True,
            "RevivalNum": {"r": 2, "s": 3},
            "RevivalInterval": {"r": 10, "s": 5},
            **{f"re4_unkn{i}": 0 for i in range(5)},
        }

    def test_revival_ranges_keep_both_values(self):
        attr = self._old_spawn()
        legacy_fields.migrate(attr)
        self.assertEqual(attr["RevivalNum"], {"min": 2, "extra": 3})
        self.assertEqual(attr["RevivalInterval"], {"min": 10, "extra": 5})

    def test_fields_missing_from_wilds_are_removed_quietly(self):
        attr = self._old_spawn()
        dropped = legacy_fields.migrate(attr)
        for key in ["UseSpawnFrameInt"] + [f"re4_unkn{i}" for i in range(5)]:
            self.assertNotIn(key, attr)
        self.assertEqual(dropped, [])

    def test_new_names_are_left_alone(self):
        attr = {"$type": _SPAWN, "RevivalNum": {"min": 2, "extra": 3},
                "RevivalInterval": {"min": 10, "extra": 5}}
        before = {k: dict(v) if isinstance(v, dict) else v for k, v in attr.items()}
        legacy_fields.migrate(attr)
        self.assertEqual(attr, before)


class MaterialClipTests(unittest.TestCase):
    def test_value_component_is_kept(self):
        attr = {"$type": _MESH_CLIP, "clipData": {"mdfProperties": [
            {"mdfPropertyHash": 1, "unkn1": 2, "unkn2": 0, "unkn3": 5},
            {"mdfPropertyHash": 7, "unkn1": 3, "unkn2": 0, "unkn3": 5},
        ]}}
        dropped = legacy_fields.migrate(attr)
        props = attr["clipData"]["mdfProperties"]
        self.assertEqual([p["valueComponent"] for p in props], [2, 3])
        self.assertTrue(all("unkn1" not in p for p in props))
        self.assertEqual(dropped, [])


class PathTranslateTests(unittest.TestCase):
    def test_per_path_parameters_are_renamed(self):
        type_as_float = struct.unpack("<f", struct.pack("<i", 2))[0]
        attr = {"$type": _PATH, "substruct2": [{
            "unkn0": 0.0, "unkn1": 1.0, "unkn2": type_as_float,
            "unkn3": 4.5, "unkn4": 0.25, "unkn5": 0.5, "unkn6": 0.75,
        }]}
        dropped = legacy_fields.migrate(attr)
        self.assertEqual(attr["substruct2"][0], {
            "unkn0": 0.0, "Flags": 1.0, "PathTranslateType": 2, "PathLength": 4.5,
            "SpeedX": 0.25, "SpeedY": 0.5, "CoefX": 0.75,
        })
        self.assertEqual(dropped, [])


class RepairTests(unittest.TestCase):
    """0.4.0 草稿版升级过、已标成新版本号的数据。"""

    def test_half_migrated_spawn_is_fixed(self):
        attr = {"$type": _SPAWN, "UseSpawnFrameInt": 0, "re4_unkn0": 0, "re4_unkn1": 0,
                "re4_unkn3": 0, "IgnoreParentExternParameters": True,
                "RevivalNum": {"s": 3, "min": 2, "extra": 0},
                "RevivalInterval": {"r": 10, "s": 5, "extra": 0}}
        legacy_fields.repair(attr)
        self.assertEqual(attr, {"$type": _SPAWN, "IgnoreParentExternParameters": True,
                                "RevivalNum": {"min": 2, "extra": 3},
                                "RevivalInterval": {"min": 10, "extra": 5}})

    def test_clean_data_is_unchanged(self):
        attr = {"$type": _SPAWN, "LoopNumDmc5": {"s": 1, "r": 2},
                "RevivalNum": {"min": 2, "extra": 3}}
        legacy_fields.repair(attr)
        self.assertEqual(attr, {"$type": _SPAWN, "LoopNumDmc5": {"s": 1, "r": 2},
                                "RevivalNum": {"min": 2, "extra": 3}})


if __name__ == "__main__":
    unittest.main()
