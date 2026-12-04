"""把 REasy 的位名和枚举值写进 semantics/mhws_field_labels.json 的 `bits`。

REasy（https://github.com/seifhassine/REasy，MIT，Copyright (c) 2025 Battlezone）的
resources/data/efx 按 EFX 版本给出每个属性的字段布局、位组和枚举。这里取 MHWilds（5571972）
那一版，按字节偏移对到本插件的字段上，生成面板用的位段表：

- 位组 → 一段 `{"mask", "label_zh", "label_en", "items"}`。`label_en` 是引擎名，中文取自
  tools/reasy_bit_names_zh.json；1 位开关的选项是关闭/开启，带枚举的位组列出枚举成员。
  不带枚举、宽度超过 4 位的数值位组不出段，面板上留在"其余位"里原样编辑。
- 整个字段是一个枚举 → 一段占满整个字段，面板画成内联下拉。
- 已经声明成 C# 枚举的字段（mhws_attribute_types.json 的 fieldEnums）跳过，面板直接用 C# 的成员表。
- expressionBits / clipBits 跳过：位名就是字段名，由 mhws_bit_names.json 提供。
- TypeRibbonTrail 跳过：它的颜色头和 REasy 的布局对不上。

REasy 给了位段的字段整条替换原来的 `bits`；REasy 没有的字段保留原表。

偏移对照（join）用 RE-MotionVfxStudio 的 tools/EfxNames：先 `CsDump -- <out> MHWilds`，再
`reasy_join.py <REasy> <cs dump> <join>`。

用法：python -X utf8 tools/apply_reasy_bits.py <REasy checkout> <join json>
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEM = ROOT / "blender_efx_re" / "semantics"
LABELS = SEM / "mhws_field_labels.json"
TYPES = SEM / "mhws_attribute_types.json"
ZH = Path(__file__).with_name("reasy_bit_names_zh.json")

VERSION = 5571972
MAX_NUMERIC_WIDTH = 4
SKIP_FIELDS = {"expressionBits", "clipBits"}
SKIP_CLASSES = {"EFXAttributeTypeRibbonTrail"}
ON_OFF = [[0, "关闭", "Off"], [1, "开启", "On"]]


def main(reasy: Path, join_path: Path) -> None:
    data = reasy / "resources" / "data"
    efx_enums = json.loads((data / "efx" / "enums.json").read_text(encoding="utf-8"))["enums"]
    game_enums = json.loads((data / "enums" / "mhws_enums.json").read_text(encoding="utf-8"))
    join = json.loads(join_path.read_text(encoding="utf-8"))["MHWilds"]
    types = json.loads(TYPES.read_text(encoding="utf-8"))
    zh = json.loads(ZH.read_text(encoding="utf-8"))
    labels = json.loads(LABELS.read_text(encoding="utf-8"))

    by_cls = {t["type"].split(".")[-1]: t for t in types["types"] if t.get("type")}
    missing: set[str] = set()

    def members(enum: str):
        for spec in efx_enums.get(enum, {}).values():
            if VERSION in spec["versions"]:
                return spec["members"]
        return game_enums.get(enum)

    def bit_zh(name: str) -> str:
        key = name.split(".")[-1]
        if key not in zh["bits"]:
            missing.add("bit " + key)
        return zh["bits"].get(key, key)

    def member_items(enum: str, values: list, limit: int) -> list:
        short = enum.split(".")[-1]
        items = []
        for m in values:
            if not 0 <= m["value"] < limit or m["value"] == limit - 1 and m["name"] == "ForceWord":
                continue  # ForceWord 之类的占位成员
            key = f"{short}.{m['name']}"
            if key not in zh["members"]:
                missing.add("member " + key)
            items.append([m["value"], zh["members"].get(key, m["name"]), m["name"]])
        return items

    written = 0
    for row in join:
        if row["cls"] in SKIP_CLASSES:
            continue
        t = by_cls.get(row["cls"])
        if not t:
            continue
        field_enums = t.get("fieldEnums") or {}
        for f in row["fields"]:
            name = f["name"]
            if name in SKIP_FIELDS or name in field_enums or name not in t["fields"]:
                continue
            if f.get("at") is None or len(f["reasy"]) != 1:
                continue
            hit = f["reasy"][0]
            if hit["at"] != f["at"] or hit.get("size") != f["size"]:
                continue
            full = (1 << (8 * f["size"])) - 1
            segs = []
            bits = hit.get("bits") or []
            # 颜色按 r/g/b/a 字节拆开的"位组"不是位域，颜色控件已经在画
            if bits and not all(re.search(r"\.[rgba]$", b[2]) for b in bits):
                enums = hit.get("enums") or {}
                for shift, width, bname in bits:
                    if re.match(r"unused|reserved|reserve$|pad", bname.split(".")[-1], re.I):
                        continue
                    seg = {"mask": ((1 << width) - 1) << shift, "label_zh": bit_zh(bname),
                           "label_en": bname.split(".")[-1]}
                    enum = enums.get(bname)
                    values = members(enum) if enum else None
                    if values:
                        seg["items"] = member_items(enum, values, 1 << width)
                    elif width == 1:
                        seg["items"] = ON_OFF
                    elif width <= MAX_NUMERIC_WIDTH:
                        seg["items"] = [[v, str(v), str(v)] for v in range(1 << width)]
                    else:
                        continue
                    segs.append(seg)
            elif hit.get("enum") and (values := members(hit["enum"])):
                segs.append({"mask": full, "label_zh": bit_zh(hit["name"]),
                             "label_en": hit["name"].split(".")[-1],
                             "items": member_items(hit["enum"], values, 1 << (8 * f["size"]))})
            if not segs:
                continue
            entry = labels["fields"].setdefault(t["type"], {}).setdefault(name, {})
            entry["bits"] = segs
            written += 1

    LABELS.write_text(json.dumps(labels, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    print(f"wrote bits for {written} fields")
    if missing:
        print("no Chinese name:", ", ".join(sorted(missing)))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
