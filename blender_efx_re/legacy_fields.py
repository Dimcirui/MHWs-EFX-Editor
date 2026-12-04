"""
blender_efx_re/legacy_fields.py —— 旧字段名的 JSON 迁移

0.4 起 EFX 结构换成 RE-MotionVfxStudio 维护的版本，字段名改用 REasy 的引擎名，成对数值也按含义
命名（`center/spread`、`min/max` 等，不再统一叫 `s/r`）。旧版插件存下的 .blend 树、Entry 预设和
剪贴板内容仍是旧名；不迁移的话，C# 反序列化会把认不出的键静默丢掉。

映射表 `semantics/mhws_field_renames.json` 按 attribute 的 `$type` 记录"旧叶子路径 → 新叶子路径"
（数组下标写成 `[*]`）。`migrate()` 原地改写传入的 dict（递归处理 PlayEmitter 内嵌的 efxrData），
返回丢弃了哪些旧路径，调用方据此提示用户。已经是新名的 JSON 走一遍不会有变化。
"""

from __future__ import annotations

import json
import re
import struct
from pathlib import Path

_MAP_PATH = Path(__file__).parent / "semantics" / "mhws_field_renames.json"
_classes: dict | None = None
_INDEX = re.compile(r"\[(\d+)\]")
# 丢了也没关系、不提示的旧字段：bitNames 是不进二进制的派生字段；re4_unkn* 和 UseSpawnFrameInt
# 只在 RE4 / DD2 之前的文件里有，荒野的旧 JSON 里只是默认值。
_QUIET_DROPS = ("bitNames", "re4_unkn", "UseSpawnFrameInt")


def _load() -> dict:
    global _classes
    if _classes is None:
        try:
            _classes = json.loads(_MAP_PATH.read_text(encoding="utf-8")).get("classes", {})
        except (OSError, json.JSONDecodeError):
            _classes = {}
    return _classes


def _leaves(node, path=""):
    """按 C# 端生成映射表时同样的规则展开叶子：对象用 `.`，数组用 `[i]`。"""
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _leaves(v, f"{path}.{k}" if path else k)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _leaves(v, f"{path}[{i}]")
    else:
        yield path, node


def _tokens(path: str) -> list:
    out = []
    for part in path.split("."):
        name, _, rest = part.partition("[")
        if name:
            out.append(name)
        for idx in _INDEX.findall("[" + rest if rest else ""):
            out.append(int(idx))
    return out


def _get(root, toks):
    node = root
    for t in toks:
        node = node[t]
    return node


def _delete(root, toks) -> None:
    parent = _get(root, toks[:-1])
    if isinstance(parent, dict):
        parent.pop(toks[-1], None)
    # 数组元素不删：只会和兄弟元素一起整体改名，删了会挪动下标。


def _set(root, toks, value) -> None:
    node = root
    for i, t in enumerate(toks[:-1]):
        nxt = toks[i + 1]
        if isinstance(t, int):
            while len(node) <= t:
                node.append({} if isinstance(nxt, str) else [])
            node = node[t]
        else:
            if t not in node or not isinstance(node[t], (dict, list)):
                node[t] = [] if isinstance(nxt, int) else {}
            node = node[t]
    last = toks[-1]
    if isinstance(last, int):
        while len(node) <= last:
            node.append(None)
    node[last] = value


def _prune_empty(node) -> None:
    if isinstance(node, dict):
        for k in list(node):
            _prune_empty(node[k])
            if node[k] == {}:
                del node[k]
    elif isinstance(node, list):
        for v in node:
            _prune_empty(v)


def _substitute(new_gen: str, indices: list[str]) -> str:
    it = iter(indices)
    return re.sub(r"\[\*\]", lambda _m: f"[{next(it, '0')}]", new_gen)


def _bits_to_float(v):
    if isinstance(v, bool) or not isinstance(v, int):
        return v
    return struct.unpack("<f", struct.pack("<I", v & 0xFFFFFFFF))[0]


def _float_to_bits(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return v
    return struct.unpack("<I", struct.pack("<f", float(v)))[0]


def _migrate_attribute(attr: dict, entry: dict, dropped: list[str]) -> None:
    fields = entry.get("fields", {})
    bits = set(entry.get("bitsToFloat", ()))
    to_bits = set(entry.get("floatToBits", ()))
    unsigned = set(entry.get("toUnsigned", ()))
    drop = set(entry.get("dropped", ()))
    moves = []
    gone = []
    for path, value in list(_leaves(attr)):
        gen = _INDEX.sub("[*]", path)
        if gen in fields:
            if gen in bits:
                value = _bits_to_float(value)
            elif gen in to_bits:
                value = _float_to_bits(value)
            elif gen in unsigned and isinstance(value, int) and value < 0:
                value += 1 << 32
            moves.append((path, _substitute(fields[gen], _INDEX.findall(path)), value))
        elif gen in drop:
            gone.append(path)
            if not any(q in gen for q in _QUIET_DROPS):
                dropped.append(gen)
    # 先全部删掉再写，旧名和新名互换（比如 RangeI 的 r/s 对调）时才不会互相覆盖。
    # 新结构里没有的旧字段也删掉，免得留在面板里、被当成新字段显示。
    for old in [m[0] for m in moves] + gone:
        _delete(attr, _tokens(old))
    for _old, new, v in moves:
        _set(attr, _tokens(new), v)
    if moves or gone:
        _prune_empty(attr)
    if entry.get("newType"):
        attr["$type"] = entry["newType"]


# PtBehavior 参数的 variable 类按 dataType 选。旧版几种类型名字不对（14 当 Int、19 当 Float2、
# 11 叫 Float3），3 / 4 / 10 / 20 / 21 / 22 干脆没有类、整块存成 `_unknown` 的字节。新版按引擎
# 类型库命名（见 vendor EfxPtBehavior.cs 的 PtBehaviorPropType）。
_PTB_RENAMED = {
    "PropPrefabpath": "PropPrefab",
    "PropWstringName": "PropString",
    "PropFloat3": "PropVec3",
}


def _b64(data: bytes) -> str:
    import base64
    return base64.b64encode(data).decode("ascii")


def migrate_ptbehavior_variable(var: dict, data_type) -> None:
    """原地把一个旧版 PtBehavior variable dict 改成新版的形状。"""
    import base64
    kind = var.get("$type")
    if kind in _PTB_RENAMED:
        var["$type"] = _PTB_RENAMED[kind]
    elif kind == "PropInt" and data_type == 14:
        var["$type"] = "PropBool"
    elif kind == "PropFloat2":
        vec = var.pop("Vec", None) or {}
        var["$type"] = "PropRange"
        var["range"] = {"s": vec.get("X", 0.0), "r": vec.get("Y", 0.0)}
    elif kind == "_unknown" and isinstance(var.get("data"), str):
        raw = base64.b64decode(var["data"])

        def take(fmt, n):
            vals = struct.unpack("<" + fmt, raw[:n].ljust(n, b"\0"))
            var.pop("data", None)
            var["restData"] = _b64(raw[n:])
            return vals

        if data_type == 3:
            var["$type"] = "PropInt"; var["value"], = take("i", 4)
        elif data_type == 4:
            var["$type"] = "PropUint"; var["value"], = take("I", 4)
        elif data_type == 22:
            var["$type"] = "PropNativeEnum"; var["value"], = take("i", 4)
        elif data_type == 10:
            x, y = take("ff", 8)
            var["$type"] = "PropVec2"; var["vec"] = {"X": x, "Y": y}
        elif data_type == 20:
            s, r = take("ii", 8)
            var["$type"] = "PropRangeI"; var["range"] = {"s": s, "r": r}
        elif data_type == 21:
            var.pop("data", None)
            var["$type"] = "PropTexture"
            var["str"] = raw.decode("utf-16-le", errors="replace").split("\0", 1)[0]


def _migrate_ptbehavior(attr: dict) -> None:
    for prop in attr.get("properties") or ():
        if isinstance(prop, dict) and isinstance(prop.get("variable"), dict):
            migrate_ptbehavior_variable(prop["variable"], prop.get("dataType"))


# 0.4.0 草稿版按错的映射表升级过的数据（已标成新版本号）：这几处旧名当时没改过来，留在了
# dict 里。它们都不是新结构的字段名，对新数据再跑一遍也不会误改。
_REPAIRED = {
    "ReeLib.Efx.Structs.Basic.EFXAttributeSpawn": (
        "RevivalNum.s", "RevivalInterval.r", "RevivalInterval.s"),
    **{f"ReeLib.Efx.Structs.Main.EFXAttribute{c}": (
        "MaterialClip.mdfProperties[*].unkn1", "clipData.mdfProperties[*].unkn1")
       for c in ("TypeBillboard3DMaterialClip", "TypeGpuMeshClip", "TypeMeshClip",
                 "TypeRibbonLengthMaterialClip")},
    "ReeLib.Efx.Structs.Pt.EFXAttributePtPathTranslate": tuple(
        f"substruct2[*].unkn{i}" for i in range(1, 7)),
}


def repair(data) -> None:
    """原地修好已经是新版本号、但当时没升级干净的数据：补上 `_REPAIRED` 里的改名，删掉映射表
    里标为丢弃的旧字段。干净的新数据不受影响。"""
    classes = _load()

    def walk(node):
        if isinstance(node, dict):
            entry = classes.get(node.get("$type", ""))
            if entry:
                keep = _REPAIRED.get(node["$type"], ())
                sub = {
                    "fields": {k: v for k, v in entry.get("fields", {}).items() if k in keep},
                    "floatToBits": [k for k in entry.get("floatToBits", ()) if k in keep],
                    "dropped": entry.get("dropped", ()),
                }
                _migrate_attribute(node, sub, [])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(data)


def migrate(data) -> list[str]:
    """原地把旧字段名改成新字段名，返回被丢弃的旧路径（`类型名.路径`，去重排序）。"""
    classes = _load()
    dropped: list[str] = []

    def walk(node):
        if isinstance(node, dict):
            entry = classes.get(node.get("$type", ""))
            if entry:
                local: list[str] = []
                _migrate_attribute(node, entry, local)
                if node["$type"].endswith(".EFXAttributePtBehavior"):
                    _migrate_ptbehavior(node)
                short = node["$type"].rsplit(".", 1)[-1].removeprefix("EFXAttribute")
                dropped.extend(f"{short}.{p}" for p in local)
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(data)
    return sorted(set(dropped))
