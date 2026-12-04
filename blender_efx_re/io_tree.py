"""
blender_efx_re/io_tree.py —— ~TYPE 对象树 ↔ EfxFile JSON dict 互转

对齐姊妹项目 EFX-Editor 的 io_tree.py 角色：Entry/Attribute 是独立 Blender Object，Attribute 靠
parent 关系挂在 Entry/Action 下（不是 PropertyGroup 集合）。

**EFX_ROOT 是 Collection 本身，不是 Empty 对象**（结构上对齐姊妹项目的
`root_col["~TYPE"]="EFX_ROOT"`，但取值改成了 `model.TYPE_ROOT`="EFX_RE_ROOT"——两个插件的
`"~TYPE"` key 相同，取值如果也相同，同装两个插件时选中对方建的对象会被误判成自己的，
见 model.py 里 TYPE_ROOT 的说明）：
文件级数据挂在集合上，Entry/Action 的归属靠"在哪个 `*_Entries` / `*_Actions` 子集合里"表达，
它们没有父对象。Collection 没有 parent 属性、挂不到 Object 下面，所以 PlayEmitter 内嵌的那个
完整 EfxFile 反过来由 attribute 上的 `efx_nested_root` 指针指向，见 model.py 的说明。命名跟随
RE-Engine-Lib（`EfxFile.Entries: List<EFXEntry>`）叫 Entry，不叫 EFX-Editor（MHWI）习惯用的
Body——同一层概念，两个项目各自的命名习惯不同。与 EFX-Editor 不同的两点，见 PLAN.md
"Blender 对象模型草案"：

1. Action 是与 Entry 同级的顶层类型（不是 Entry 的子级），承载 PlayEmitter/PlayEfx。
2. PlayEmitter 的 efxrData 是完整内嵌的 EfxFile 对象图（组合，不是引用）——识别方式是"这个
   attribute 的字典里有没有 efxrData 键"这个结构信号，不按 $type 类名单列举，命中时递归调用
   build_root_from_efxfile 本身，建一个嵌套的子 EFX_ROOT。

顶层字段（Header/Strings/Bones/BoneRelations/FieldParameterValues/ExpressionParameters/
UvarGroups）以及 Entry/Action 里没有单独建 UI 的字段（name/nameHash/index/Version/actionUnkn0
等），一律原样存进 model.save_opaque()/load_opaque() 管理的文本块——当前阶段只对
Groups（EffectGroups 标签）、entryAssignment 和 Attribute 内容字段建了编辑 UI，其余的
"不碰"就是最安全的处理（决策 9 的精神：没能力/没打算编辑的东西，原样透传好过自作主张改写）。

Attribute 对象名带 `[父对象名]` 前缀（如 `[Emitter] Life`）：同一个 Entry/Action 下常有多个
同类型 attribute（不同 Entry 也大量共享同一批常见 attribute 类型，比如几乎每个 Entry 都有
ParentOptions），如果只用 `short_attr_name()` 裸类型名当对象名，Blender 全局对象名唯一性会
把它们批量改成 `.001`/`.002`，Outliner 里分不清谁是谁。带上父对象名前缀后碰撞概率大幅降低
（虽然理论上同一父对象下两个"同类型+同名"attribute 仍可能撞，这种情况交给 Blender 的
`.001` 后备机制兜底，纯展示，不影响导出——导出靠 parent 链和 efx_index，不靠对象名）。
"""

from __future__ import annotations

import base64
import binascii
import json

import bpy
from bpy.types import Collection, Object

from . import model
from . import name_hash
# transform3d_view 只在模块级 import model/coords，不 import io_tree（它对 io_tree 的调用是
# 函数内延迟 import），所以这里正着 import 不成环。
from . import transform3d_view

try:
    from ..efx_sim import expr as _expr
except ImportError:  # pragma: no cover - 门禁/单测的顶层包布局
    from efx_sim import expr as _expr

_EMPTY_DISPLAY_SIZE = 0.1


def _new_empty(name: str, collection: Collection) -> Object:
    obj = bpy.data.objects.new(name, None)
    obj.empty_display_size = _EMPTY_DISPLAY_SIZE
    collection.objects.link(obj)
    return obj


# 重导出：定义已搬到 model.py（`_sync_object_name()`/`entry_display_suffix()` 也要用它，
# 而 model.py 是 io_tree.py 的依赖方向上游，不能反过来 import io_tree），这里留一个别名，
# panels.py 里现成的 `io_tree.short_attr_name(...)` 调用不用跟着改。
short_attr_name = model.short_attr_name


# ---------------------------------------------------------------------------
# Import：EfxFile dict -> ~TYPE 对象树
# ---------------------------------------------------------------------------

_CLIP_HEADER_SIZE = 8  # EfxClipHeader: int frameCount + int(enum) valueType
_CLIP_FRAME_SIZE = 12  # EfxClipFrame: float frameTime + int(enum) type + float value
_CLIP_TANGENT_SIZE = 16  # EfxClipInterpolationTangents: 4 个 float
_CLIP_HERMITE_TYPE = 5  # FrameInterpolationType.Hermite——不是字面 Bezier，见 clip_fcurve.py 模块文档


def _populate_clip_attribute(obj: Object, attr_dict: dict) -> None:
    """把一个 IClipAttribute 的 clipData/clipBits 展开成 obj.efx_clip_* 系列属性——不依赖
    vendor 算好的 ParsedClip 只读便利视图，直接照抄 EfxClipData.ParseClip() 的分组逻辑：
    按 clips[] 每一项的 frameCount 依次切 frames[]，type==Hermite(5) 的帧再顺带从
    interpolationData[] 里取一个——两个并行数组都是"遇到顺序"消费，不按下标对齐，见
    docs/TOPLEVEL_STRUCTURE.md "Clip 结构调研"。子曲线数组下标和排序后的置位 bit 下标一一
    对应（vendor BitSet.GetBitInsertIndex() 就是算这个映射用的），所以按 sorted(bits) 和
    clips[] 一起 zip 消费。

    每条曲线切出来的关键帧数据直接交给 `clip_fcurve.import_curve()` 建成原生 fcurve——不再
    经过任何 `EFXClipKeyframeItem` 中转，fcurve 是关键帧的唯一权威，见 clip_fcurve.py 模块
    文档。"""
    from . import clip_fcurve

    clip_data = attr_dict.get("clipData") or {}
    clip_bits = attr_dict.get("clipBits") or {}

    obj.efx_is_clip_attribute = True
    obj.efx_clip_bit_count = int(clip_bits.get("bitCount", 0) or 0)
    obj.efx_clip_loop_type = str(int(clip_data.get("loopType", 0) or 0))

    bit_names = clip_bits.get("bitNames") or []
    sorted_bits = sorted(clip_bits.get("bits") or [])

    frames = clip_data.get("frames") or []
    tangents = clip_data.get("interpolationData") or []
    frame_i = 0
    tangent_i = 0

    for bit_index, header in zip(sorted_bits, clip_data.get("clips") or []):
        curve = obj.efx_clip_curves.add()
        curve.bit_index = bit_index
        # 这个文件自己 dump 出来的 bitNames 优先（vendor 对这份具体数据算出的名字）；没覆盖到
        # 这一位时退到静态反射表（见 model.resolve_clip_bit_name()），两边都没有就是真的没有。
        name = bit_names[bit_index] if bit_index < len(bit_names) else None
        curve.bit_name = name or model.resolve_clip_bit_name(attr_dict.get("$type", ""), bit_index)
        value_type = int(header.get("valueType", 5) or 5)
        curve.value_type = str(value_type)

        entries = []
        for _ in range(int(header.get("frameCount", 0) or 0)):
            frame = frames[frame_i]
            frame_i += 1
            frame_time = model.json_float_in(frame.get("frameTime", 0.0))
            interp_type = int(frame.get("type", 2) or 2)
            if value_type == 3:  # Int：IntValue 的 getter 没问题，直接读
                value = float(int(frame.get("IntValue", 0) or 0))
            else:
                value = model.json_float_in(frame.get("FloatValue", 0.0))
            entry = {"frame_time": frame_time, "interp_type": interp_type, "value": value}
            if interp_type == _CLIP_HERMITE_TYPE:
                tangent = tangents[tangent_i]
                tangent_i += 1
                entry["tangent"] = {
                    "out_x": model.json_float_in(tangent.get("out_x", 0.0)),
                    "out_y": model.json_float_in(tangent.get("out_y", 0.0)),
                    "in_x": model.json_float_in(tangent.get("in_x", 0.0)),
                    "in_y": model.json_float_in(tangent.get("in_y", 0.0)),
                }
            entries.append(entry)

        # 标准（{1,2,3,5}）走原生 fcurve；非标准（clip_fcurve._NONSTANDARD_TYPE_NAMES 里的
        # 9 个值）整条曲线当一段不透明的 frame_time/value 序列存，不进 Blender 的 Animation
        # 系统（2026-09-19 用户拍板："标准/非标准"是两个地位平等的顶层分类，见
        # model._CLIP_CURVE_CATEGORY_ITEMS 的说明）。一条曲线内混标准+非标准、或者混了
        # 多个不同的非标准值，现在没有 UI 能忠实表示，按铁律 #1 拒绝导入，不猜一个代表值。
        raw_types = {e["interp_type"] for e in entries}
        category = clip_fcurve.classify_raw_types(raw_types)
        if category == "STANDARD":
            clip_fcurve.add_channel(obj, curve)
            clip_fcurve.import_curve(obj, curve, entries)
        elif category == "NONSTANDARD":
            plain_entries = [{"frame_time": e["frame_time"], "value": e["value"]} for e in entries]
            clip_fcurve.import_nonstandard_curve(curve, plain_entries, next(iter(raw_types)))
        else:
            raise clip_fcurve.ClipFcurveError(
                f"{obj.name}: bit{bit_index} 的关键帧插值类型混了标准和非标准、或者混了"
                f"多个不同的非标准值（{sorted(raw_types)}）——没有 UI 能忠实表示这种情况，"
                f"拒绝导入，不猜一个代表值顶上去。"
            )


def _populate_expression_attribute(obj: Object, attr_dict: dict) -> None:
    """把一个 IExpressionAttribute 的 Expression/ExpressionBits 展开成 obj.efx_expression_*
    系列属性——同 _populate_clip_attribute()，子曲线（这里是"子公式"）数组下标和排序后的置位
    bit 下标一一对应，按 sorted(bits) 和 parsedExpressions[] 一起 zip 消费。公式内容直接读
    EfxBridge（`efx.ParseExpressions()`，见 tools/EfxBridge/Program.cs）算好的
    `parsedExpressions[].expression` 文本，不在这里重新解析后缀栈 `components`——见
    EFXExpressionCurveItem 的说明。"""
    expression = attr_dict.get("Expression") or {}
    expression_bits = attr_dict.get("ExpressionBits") or {}

    obj.efx_is_expression_attribute = True
    obj.efx_expression_bit_count = int(expression_bits.get("bitCount", 0) or 0)

    bit_names = expression_bits.get("bitNames") or []
    sorted_bits = sorted(expression_bits.get("bits") or [])
    parsed = expression.get("parsedExpressions") or []

    for bit_index, entry in zip(sorted_bits, parsed):
        curve = obj.efx_expression_curves.add()
        curve.bit_index = bit_index
        # 同 _populate_clip_attribute()：这份文件自己 dump 出来的 bitNames 优先，没覆盖到
        # 这一位（vendor 没给它塞进 BitNameDict，如 RotateAnimExpression 的 ukn1_7..12）时
        # 退到 model.resolve_expression_bit_name() 的静态反射表。
        name = bit_names[bit_index] if bit_index < len(bit_names) else None
        curve.bit_name = name or model.resolve_expression_bit_name(attr_dict.get("$type", ""), bit_index)
        curve.formula = entry.get("expression", "0") or "0"
        # 参数表原样存住。公式文本看不出一个标识符是外部变量还是文件里的具名常量，
        # 只有这张表的 source/constantValue 知道——丢了就静默把 `PI` 从 π 变成 0。
        curve.tree_parameters = json.dumps(entry.get("parameters") or [])
        # 显式建一次结构化视图，不指望 `formula` 的 update 回调——回调在"赋的值和原值
        # 相同"时会不会触发是 RNA 的实现细节，导入路径不能押在那上面（默认值恰好是 "0"，
        # 语料里 `formula == "0"` 的公式真实存在）。视图是派生量，重建一次不花钱。
        from . import expr_edit
        expr_edit.rebuild_rows(curve)


def _populate_material_expression_attribute(obj: Object, attr_dict: dict) -> None:
    """把一个 IMaterialExpressionAttribute 的 MaterialExpressions 展开成
    obj.efx_material_expression_* 系列属性——同 `_populate_expression_attribute()`，公式
    内容直接读 `parsedExpressions[].expression` 文本；没有 bits，条目按数组原始顺序
    (`expressions[]`/`parsedExpressions[]` 同一个下标)一一对应，不重排。

    只处理 `model.MATERIAL_EXPRESSION_VERIFIED_TYPES` 里的两个类型（调用方已经用
    `model.is_material_expression_attribute_dict()` 判过），字段固定齐全，不用像 Clip/
    Expression 那样防"这个类型缺某个键"。
    """
    container = attr_dict.get("MaterialExpressions") or {}
    entries = container.get("expressions") or []
    parsed = container.get("parsedExpressions") or []

    obj.efx_is_material_expression_attribute = True
    obj.efx_material_expression_indices = json.dumps(container.get("indices") or [])

    for i, entry_dict in enumerate(entries):
        item = obj.efx_material_expression_entries.add()
        item.mdf_property_hash = str(int(entry_dict.get("mdfPropertyHash", 0) or 0))
        item.component_index = int(entry_dict.get("propertyComponentIndex", 0) or 0)
        # assign_type/is_color 原名 unkn1/unkn2——2026-09-18 全语料排查拟的名字，
        # 见 model.EFXMaterialExpressionItem 里两者的说明（不把猜测当事实：拟名不等于坐实语义）。
        item.assign_type_raw = int(entry_dict.get("unkn1", 0) or 0)
        item.is_color = bool(int(entry_dict.get("unkn2", 0) or 0))
        item.struct3_count = int(entry_dict.get("struct3Count", 0) or 0)
        # is_single_param 原名 unkn5：`[RszVersion(EfxVersion.RE4)]`，翻译成
        # `Version >= RE4`——MHWs 落在这个范围内，是真实字段，不是"RE4 专属用不到"，见
        # model.EFXMaterialExpressionItem.is_single_param 的说明。字段本身是
        # `{"value": <int>}`，不存在时（理论上不会，MHWs 版本号必然满足条件）退到 0。
        item.is_single_param = bool(int((entry_dict.get("unkn5") or {}).get("value", 0) or 0))
        parsed_entry = parsed[i] if i < len(parsed) else {}
        item.formula = parsed_entry.get("expression", "0") or "0"
        item.tree_parameters = json.dumps(parsed_entry.get("parameters") or [])
        from . import expr_edit
        expr_edit.rebuild_rows(item)


def apply_attribute_content(obj: Object, attr_dict: dict) -> None:
    """把 attr_dict 的"内容"字段（Fields 通用树 + Clip/Expression 曲线）套到 obj 上。

    只碰内容，不碰身份（$type/UniqueID/Version/type/IsTypeAttribute/efx_index/parent）和嵌套
    efxrData 子树——后者是独立的子对象图（PlayEmitter 内嵌完整 EfxFile），不算"属性"，调用方
    若要建全新对象请在这个函数之外自己处理（见 build_attribute_object()）。

    只 `add()`，不 `clear()`：对一个已经有内容的现有对象重复调用（如
    `EFX_RE_OT_properties_paste`）之前，调用方必须自己先清空
    `obj.efx_fields`/`efx_clip_curves`/`efx_expression_curves`。
    """
    content = {
        key: value for key, value in attr_dict.items()
        if key not in model.ATTRIBUTE_BOOKKEEPING_KEYS
        and key not in model.ATTRIBUTE_NESTED_ROOT_KEYS
        and key not in model.ATTRIBUTE_CLIP_VIEW_KEYS
    }
    if content.get("ParentBone") is None and "ParentBone" in content:
        # C# 侧 ParentBone 是 string?，无绑定时可能是 null，也可能压根不存在（老结构体没有
        # 这个属性）——只在真的存在这个键时才规整。规整成 "" 而不是保留 null：C# 写出逻辑用
        # string.IsNullOrEmpty(ParentBone) 判断"无父骨骼"，null 和 "" 语义完全等价
        # （EfxFile.cs:984），但 EFXValueNode 的 NULL data_type 没有可编辑的 slot，画不出
        # prop_search 控件，所以统一存成空字符串，导出行为不变。见
        # model.is_bone_reference_field()/panels.py 的骨骼搜索控件。
        content["ParentBone"] = ""
    if model.is_clip_attribute_dict(attr_dict):
        # clipData/clipBits 走专属的 efx_clip_* 结构（见 _populate_clip_attribute()），不进
        # 通用树——IMaterialClipAttribute 实现类（is_clip_attribute_dict() 为 False）不受
        # 影响，仍然原样进通用树，本轮不处理它们额外的 mdfProperties 关联。
        content.pop("clipData", None)
        content.pop("clipBits", None)
        _populate_clip_attribute(obj, attr_dict)
    if model.is_expression_attribute_dict(attr_dict):
        # Expression/ExpressionBits 走专属的 efx_expression_* 结构（见
        # _populate_expression_attribute()）,不进通用树——IMaterialExpressionAttribute
        # 暴露的是不同的键名 MaterialExpressions，独立判断（见下面这个 if 块），两者可以在
        # 同一个 attribute 上同时命中（TypeBillboard3DMaterialExpression/
        # TypeRibbonLengthMaterialExpression 两者都实现）。
        #
        # 和 Clip 同一个模式：小写的 expressions/expressionBits 才是真字段，大写的
        # Expression/ExpressionBits 是类上的属性别名（`Expression` 带 setter，
        # `ExpressionBits` 是 `=> expressionBits` 的只读属性）。两者在 JSON 里内容完全相同
        # （已用真实样本核对：attr["Expression"] == attr["expressions"]、
        # attr["ExpressionBits"] == attr["expressionBits"]），只是 System.Text.Json 把公开
        # 字段和公开属性都当成独立成员各序列化一份。四个键都要从通用树里剔除，否则 Fields
        # 列表里会重复显示一遍一模一样的内容；导出时只写小写的那两个，见
        # export_attribute_object()。
        content.pop("Expression", None)
        content.pop("ExpressionBits", None)
        content.pop("expressions", None)
        content.pop("expressionBits", None)
        _populate_expression_attribute(obj, attr_dict)
    if model.is_material_expression_attribute_dict(attr_dict):
        # MaterialExpressions 走专属的 efx_material_expression_* 结构（见
        # _populate_material_expression_attribute()），只覆盖
        # model.MATERIAL_EXPRESSION_VERIFIED_TYPES 里语料验证过的几个类型——其余
        # IMaterialExpressionAttribute 实现类继续原样进通用树，不受影响。同 Expression：
        # 大写 `MaterialExpressions`（属性别名，带 setter）和小写 `materialExpressions`
        # （真字段）内容相同，两个键都要从通用树里剔除，避免重复显示；导出时只写小写那个，
        # 见 export_attribute_object()。`materialExpressionCount` 不在这个剔除列表里——它
        # 留在通用树里原样透传，v1 不支持增删条目，这个数永远等于导入时的条目数，不需要重算。
        content.pop("MaterialExpressions", None)
        content.pop("materialExpressions", None)
        _populate_material_expression_attribute(obj, attr_dict)
    model.populate_dict_as_children(obj.efx_fields, content)
    collapse_mdf_properties(obj)
    # 批量填充期间 update 回调是关掉的（见 model.suppress_field_updates()），所以在这里补一次：
    # 导入/粘贴/从预设新建出来的 Entry 立刻就摆在它 Transform3D 声明的位置上，不用手动去点
    # Refresh Transform3D View。不是 Transform3D 形状的 attribute 这里是无操作。
    transform3d_view.apply_transform3d(obj)


def collapse_mdf_properties(obj: Object) -> None:
    """把材质参数覆盖表（`properties`）的每一条折起来。

    `EFXValueNode.ui_expand` 全局默认展开（通用树的其它地方都靠展开才看得见内容），但这张表
    每条只有一个值得看的值，面板已经把它压成一行了（见 panels._draw_mdf_property）——一进来
    十几条全摊开只会把整个 attribute 挤出屏幕。不改全局默认，只在这一处收起来。
    """
    for node in obj.efx_fields:
        if node.key == "properties" and node.data_type == "ARRAY":
            for child in node.children:
                child.ui_expand = False


def build_attribute_object(attr_dict: dict, index: int, parent_obj: Object, collection: Collection) -> Object:
    attr_type = attr_dict.get("$type", "")
    obj = _new_empty(f"[{parent_obj.name}] {short_attr_name(attr_type)}", collection)
    obj.parent = parent_obj
    obj["~TYPE"] = model.TYPE_ATTRIBUTE
    obj.efx_index = index
    obj.efx_attr_type = attr_type
    obj.efx_unique_id = attr_dict.get("UniqueID", 0)
    obj.efx_version = attr_dict.get("Version", 0)
    obj.efx_type_id = attr_dict.get("type", 0)
    obj.efx_is_type_attribute = bool(attr_dict.get("IsTypeAttribute", False))

    apply_attribute_content(obj, attr_dict)

    leftover = {key: attr_dict[key] for key in ("StreamSize",) if key in attr_dict}
    if leftover:
        model.save_opaque(obj, leftover)

    if "efxrData" in attr_dict:
        build_root_from_efxfile(attr_dict["efxrData"], collection, f"{obj.name}_efxrData", parent_obj=obj)

    return obj


def apply_entry_content(obj: Object, entry_dict: dict) -> None:
    """把 entry_dict 的"内容"字段（Groups/entryAssignment/未建 UI 的 opaque 字段）套到 obj 上。

    只碰内容，不碰身份（name/efx_index/子 Attribute 对象）——`entry_dict` 就算是从
    `export_entry_object()` 原样拿来的完整字典也没关系，`name`/`Attributes` 键会被
    ENTRY_STRUCTURAL_KEYS 过滤掉，这个函数根本不会碰它们。

    会先 `obj.efx_groups.clear()` 再重建——对全新对象是空操作，对已有内容的现有对象（如
    `EFX_RE_OT_properties_paste`）则是必须的，否则标签会不断累积重复项。
    """
    obj.efx_groups.clear()
    for group_name in entry_dict.get("Groups", []) or []:
        tag = obj.efx_groups.add()
        tag.name = group_name
    obj.efx_entry_assignment = str(int(entry_dict.get("entryAssignment", 0) or 0))

    leftover = {k: v for k, v in entry_dict.items() if k not in model.ENTRY_STRUCTURAL_KEYS}
    model.save_opaque(obj, leftover)


def build_entry_object(entry_dict: dict, index: int, collection: Collection) -> Object:
    """Entry 不再 parent 到任何对象——EFX_ROOT 是集合，归属靠"在哪个 *_Entries 集合里"表达。"""
    # 这里给的只是个临时占位名（在 obj.efx_index/efx_name 都赋值完之前，Blender 对象总得先有
    # 个名字）——函数末尾会调 model.refresh_entry_display_name() 按序号+名字重算一次真正的
    # 显示名，两种情况（有名字/没名字）都覆盖，这里不用费心拼对格式。
    obj = _new_empty(entry_dict.get("name") or f"Entry_{index}", collection)
    obj["~TYPE"] = model.TYPE_ENTRY
    obj.efx_index = index

    apply_entry_content(obj, entry_dict)

    for attr_index, attr_dict in enumerate(entry_dict.get("Attributes", []) or []):
        build_attribute_object(attr_dict, attr_index, obj, collection)

    # efx_name 故意放在 attribute 建完之后才赋值：它的 update 回调 model._sync_object_name()
    # 会顺带算上 entry_display_suffix()（TypeAttribute/PtLife/PtColliderAction 那个后缀，
    # " (Mesh, PtLife)" 这种），而那个回调是现场扫 `~TYPE == EFX_ATTRIBUTE` 子对象算的——提前
    # 赋值的话子对象还没建出来，算出来的后缀永远是空的（实测踩过：display_name 里手动拼好的
    # 后缀，会被这行赋值触发的回调用"当时还没有子对象"算出的空后缀覆盖掉）。
    obj.efx_name = entry_dict.get("name") or ""
    # `efx_name` 的 update 回调只在非空时才会重算显示名（见 model._sync_object_name()）——
    # 没名字的 entry 需要这里补一刀，把占位名换成带 `[{efx_index:03d}] ` 前缀的正式格式。
    model.refresh_entry_display_name(obj)

    return obj


def build_action_object(action_dict: dict, index: int, collection: Collection) -> Object:
    """同 build_entry_object()：归属靠所在的 *_Actions 集合，不靠 parent。"""
    display_name = action_dict.get("name") or f"Action_{index}"
    obj = _new_empty(display_name, collection)
    obj["~TYPE"] = model.TYPE_ACTION
    obj.efx_index = index
    obj.efx_name = action_dict.get("name") or ""

    leftover = {k: v for k, v in action_dict.items() if k not in model.ACTION_STRUCTURAL_KEYS}
    model.save_opaque(obj, leftover)

    for attr_index, attr_dict in enumerate(action_dict.get("Attributes", []) or []):
        build_attribute_object(attr_dict, attr_index, obj, collection)

    return obj


def build_root_from_efxfile(
    efxfile_dict: dict,
    parent_collection: Collection,
    name: str,
    parent_obj: Object | None = None,
) -> Collection:
    """把一个 EfxFile JSON dict 建成一棵 ~TYPE 对象树，返回 **EFX_ROOT 集合**。

    EFX_ROOT 就是这个紫色集合本身，没有根 Empty——结构上对齐姊妹项目 EFX-Editor 的做法
    （`root_col["~TYPE"] = "EFX_ROOT"`，见其 root_collection.py），但 `"~TYPE"` 的取值用的是
    `model.TYPE_ROOT`（"EFX_RE_ROOT"），不是裸的 "EFX_ROOT"——避免同装两个插件时把姊妹项目
    建的 Collection 误判成自己的（见 model.py 里 TYPE_ROOT 的说明）。文件级数据
    （Bones / FieldParameterValues / UvarGroups / ExpressionParameters / 剩余 opaque）
    全部挂在集合上，见 model.py 的属性注册。

    parent_collection：新建的这一层 Collection 挂在哪个 Collection 下面（顶层文件传
    context.scene.collection；PlayEmitter 递归时传外层 attribute 所在的 collection）。
    parent_obj：仅递归场景使用。Collection 没有 parent 属性、挂不到 Object 下面，所以反过来
    在那个 PlayEmitter attribute 上记一个 `efx_nested_root` 指针指向这里，导出时靠它找回来。
    """
    own_collection = bpy.data.collections.new(name)
    parent_collection.children.link(own_collection)
    # 紫色（COLOR_06）：对齐姊妹项目 EFX-Editor 的约定（见其 CLAUDE.md §4，mrl3 用 COLOR_05 蓝、
    # EFX 用紫区分）。Outliner 里一眼能认出哪些集合是 EFX 文件——尤其是同时导入好几个、或者
    # 场景里还有别的资产的时候。子集合（Entries/Actions）不染色，留给顶层集合当唯一标识。
    own_collection.color_tag = "COLOR_06"
    entries_collection = bpy.data.collections.new(f"{name}_Entries")
    own_collection.children.link(entries_collection)
    actions_collection = bpy.data.collections.new(f"{name}_Actions")
    own_collection.children.link(actions_collection)

    own_collection["~TYPE"] = model.TYPE_ROOT
    stamp_expression_notation(own_collection)
    stamp_field_schema(own_collection)
    root_obj = own_collection  # 下面这一大段原样沿用，只是承载体从 Empty 换成了集合
    if parent_obj is not None:
        parent_obj.efx_nested_root = own_collection

    leftover = {k: v for k, v in efxfile_dict.items() if k not in model.ROOT_STRUCTURAL_KEYS}
    model.save_opaque(root_obj, leftover)

    for bone_dict in efxfile_dict.get("Bones", []) or []:
        item = root_obj.efx_bones.add()
        item.name = bone_dict.get("name", "") or ""
        item.value = str(int(bone_dict.get("value", 0) or 0))

    for fp_dict in efxfile_dict.get("FieldParameterValues", []) or []:
        item = root_obj.efx_field_parameters.add()
        item.name = fp_dict.get("name", "") or ""
        content = {key: value for key, value in fp_dict.items() if key != "name"}
        if content.get("filePath") is None and "filePath" in content:
            # 同 build_attribute_object() 里 ParentBone 的规整：C# 侧 filePath 是 string?，
            # 无效 type 时是 null，写出时也是 filePath ??= "" 兜底（EfxFile.cs:556/571）——
            # null 和 "" 语义等价，规整成 "" 是为了让 EFXValueNode 有可编辑的 STRING slot
            # （NULL data_type 没有对应控件）。
            content["filePath"] = ""
        model.populate_dict_as_children(item.fields, content)

    for uvar_dict in efxfile_dict.get("UvarGroups", []) or []:
        item = root_obj.efx_uvar_groups.add()
        item.uvar_type = str(int(uvar_dict.get("uvarType", 2) or 2))
        item.path = uvar_dict.get("path") or ""
        item.group = uvar_dict.get("group") or ""

    for expr_dict in efxfile_dict.get("ExpressionParameters", []) or []:
        item = root_obj.efx_expression_parameters.add()
        item.name = expr_dict.get("name", "") or ""
        item.param_type = expr_dict.get("type") or "Float"
        value = expr_dict.get("value")
        if item.param_type == "Float":
            item.value1 = model.json_float_in(value if value is not None else 0.0)
        elif item.param_type == "Float2":
            value = value or {}
            item.value1 = model.json_float_in(value.get("X", 0.0))
            item.value2 = model.json_float_in(value.get("Y", 0.0))
        elif item.param_type == "Range":
            value = value or {}
            item.value1 = model.json_float_in(value.get("X", 0.0))
            item.value2 = model.json_float_in(value.get("Y", 0.0))
            item.value3 = model.json_float_in(value.get("Z", 0.0))
        elif item.param_type == "Color":
            value = value or {}
            item.rgba_str = str(int(value.get("rgba", 0) or 0))

    for index, entry_dict in enumerate(efxfile_dict.get("Entries", []) or []):
        _record_name_hash(build_entry_object(entry_dict, index, entries_collection), entry_dict)

    for index, action_dict in enumerate(efxfile_dict.get("Actions", []) or []):
        _record_name_hash(build_action_object(action_dict, index, actions_collection), action_dict)

    return own_collection


def _record_name_hash(obj: Object, item_dict: dict) -> None:
    """文件里存的 nameHash 和 name 对不上时记到 `efx_orig_name_hash`，见 model.py 那个属性的
    说明。只在建整棵树（导入文件、嵌套 efxrData）时调，不放进 build_entry/action_object()：
    新建的 Entry/Action 从 bridge 拿到的空白模板 nameHash 是 0、名字是后填的，放进去就是
    必然的误报。复制/粘贴、预设带进来的字典由 _export_name() 保证一致，不会误报。"""
    stored = item_dict.get("nameHash")
    if stored is None or int(stored) == name_hash.utf8_hash(item_dict.get("name") or ""):
        obj.efx_orig_name_hash = ""
    else:
        obj.efx_orig_name_hash = str(int(stored))


# ---------------------------------------------------------------------------
# Export：~TYPE 对象树 -> EfxFile dict
# ---------------------------------------------------------------------------

def next_sibling_index(siblings) -> int:
    """"新对象该排第几"的统一算法：当前同类型兄弟对象里 efx_index 最大值 + 1（没有兄弟就是
    0）——不影响原有对象的顺序，新对象永远排在最后。copy_paste.py 的 Paste Object、
    entry_presets.py 的"从预设新建 Entry"共用这条逻辑。"""
    return max((o.efx_index for o in siblings), default=-1) + 1


def typed_children(obj: Object, type_tag: str) -> list[Object]:
    """obj 的直接子对象里 ~TYPE 等于 type_tag 的那些，按 efx_index 排序（见 model.py 里的说明，
    不依赖 Blender children/collection 的迭代顺序）。公开给 copy_paste.py 复用（找兄弟对象、
    算新粘贴对象该排的 efx_index）。

    **只接受 Object**（找一个 Entry/Action 下的 Attribute）。传集合进来会当场报错，不静默返回
    空列表——Collection 也有 `.children`（那是子集合），拿它当参数会一条不匹配、安静地返回 []，
    调用方看到的是"这个 efx 没有 entry"而不是"你用错函数了"。EFX_ROOT 现在是集合，找它下面的
    Entry/Action 请用 root_entries() / root_actions()。
    """
    if isinstance(obj, Collection):
        raise TypeError(
            "typed_children() 只接受 Object。EFX_ROOT 是集合，"
            "找它下面的 Entry/Action 请用 root_entries() / root_actions()。"
        )
    matched = [child for child in obj.children if child.get("~TYPE") == type_tag]
    matched.sort(key=lambda o: o.efx_index)
    return matched


def collection_parent(col: Collection) -> Collection | None:
    """一个 Collection 的父集合。Blender 的 Collection 没有 `parent` 属性，只能反向找——
    扫一遍谁的 children 里有它。集合数量是场景级的（几十上百），这个代价可以忽略。"""
    for candidate in bpy.data.collections:
        if col.name in candidate.children:
            return candidate
    for scene in bpy.data.scenes:
        if col.name in scene.collection.children:
            return scene.collection
    return None


def find_root(obj: Object | None) -> Collection | None:
    """从任意一个 ~TYPE 对象找到它所属的 EFX_ROOT **集合**，找不到返回 None。

    EFX_ROOT 是集合不是对象，所以走法是两段：先沿 parent 链爬到最外层的对象（Attribute →
    Entry/Action），再从它所在的集合沿父集合链往上找带 `~TYPE == EFX_ROOT` 标记的那个。

    嵌套的 efxrData 子树也能正确解析：它的集合就 link 在外层 attribute 所在的集合下面，
    沿父集合链往上第一个撞到的 EFX_ROOT 就是这个嵌套根本身（不是外层文件），符合预期——
    "这个对象属于哪个 efx 文件"要的就是最近的那一层。
    """
    while obj is not None and obj.parent is not None:
        obj = obj.parent
    if obj is None:
        return None
    for col in obj.users_collection:
        found = _root_of_collection(col)
        if found is not None:
            return found
    return None


def _root_of_collection(col: Collection | None) -> Collection | None:
    """从一个集合沿父集合链往上找第一个 EFX_ROOT（含它自己）。"""
    seen = set()
    while col is not None and col.name not in seen:
        seen.add(col.name)
        if col.get("~TYPE") == model.TYPE_ROOT:
            return col
        col = collection_parent(col)
    return None


def resolve_root(context) -> Collection | None:
    """当前操作该落在哪个 EFX_ROOT 集合上：先看活动对象所在的树，再看活动集合，
    最后退到场景级的"当前 EFX"选择器（`Scene.efx_re_active_root`，见 panels.py register()）。

    对齐姊妹项目 EFX-Editor 主面板顶部的 Active EFX 选择器：那边所有"往某个 efx 里加东西"
    的算子都以它为目标，用户不必先在 Outliner 里点中树里的某个对象。这里保留"活动对象优先"
    是因为本项目的导出/粘贴一直是这么用的，同时开着两棵树时按选中的那棵走更符合直觉。

    中间多了一档"活动集合"：EFX_ROOT 现在就是集合，用户在 Outliner 里点中那个紫色集合是
    最自然的"我要操作这个文件"的表达，不该还要求他再点一个里面的对象。

    选择器指向的集合可能已经被删掉或者被改成别的东西了（PointerProperty 只保证指向仍存在的
    数据块，不保证它还带 EFX_ROOT 标记），所以这里再验一次 ~TYPE。"""
    root = find_root(getattr(context, "object", None))
    if root is not None:
        return root
    active_col = getattr(context, "collection", None)
    root = _root_of_collection(active_col)
    if root is not None:
        return root
    active = getattr(context.scene, "efx_re_active_root", None)
    if active is not None and active.get("~TYPE") == model.TYPE_ROOT:
        return active
    return None


def root_collections(root_col: Collection) -> tuple[Collection, Collection]:
    """返回一个 EFX_ROOT 集合的 (entries_collection, actions_collection)。按
    build_root_from_efxfile() 里固定的链接顺序取（先 link entries_collection 再 link
    actions_collection），不靠名字匹配——集合撞名时 Blender 会加 `.001` 后缀，按
    `f"{name}_Entries"` 去查会落空。"""
    return root_col.children[0], root_col.children[1]


def root_entries(root_col: Collection) -> list[Object]:
    """一个 EFX_ROOT 集合下的全部 Entry 对象，按 efx_index 排序。

    Entry 没有父对象（EFX_ROOT 是集合），归属靠"在哪个 *_Entries 子集合里"表达，
    所以这里按集合成员筛，不是按 children 筛。"""
    entries_collection, _ = root_collections(root_col)
    matched = [o for o in entries_collection.objects if o.get("~TYPE") == model.TYPE_ENTRY]
    matched.sort(key=lambda o: o.efx_index)
    return matched


def root_actions(root_col: Collection) -> list[Object]:
    """同 root_entries()，取 *_Actions 集合里的 Action 对象。"""
    _, actions_collection = root_collections(root_col)
    matched = [o for o in actions_collection.objects if o.get("~TYPE") == model.TYPE_ACTION]
    matched.sort(key=lambda o: o.efx_index)
    return matched


def _export_clip_attribute(obj: Object) -> tuple[dict, dict]:
    """_populate_clip_attribute() 的反函数——按 bit_index 升序重建扁平并行数组，复刻
    EfxClipData.SetFromClipList()/AssignFromList() 的重算逻辑。三个 *Size 字节长度字段
    vendor 写出时不会重算（不像 clipCount/frameCount/interpolationDataCount 那样能从数组
    长度自愈），必须自己算对，见 docs/TOPLEVEL_STRUCTURE.md "Clip 结构调研"。

    每条曲线的关键帧数据从它的原生 fcurve 读回（`clip_fcurve.export_curve()`），不是从
    `EFXClipCurveItem` 自己的字段——fcurve 才是关键帧的权威，见 clip_fcurve.py 模块文档。"""
    from . import clip_fcurve

    curves = sorted(obj.efx_clip_curves, key=lambda c: c.bit_index)

    clip_headers = []
    frames = []
    tangents = []
    max_frame_time = 0.0
    for curve in curves:
        if curve.curve_category == "NONSTANDARD":
            header, frame_part, tangent_part = clip_fcurve.export_nonstandard_curve(curve)
        else:
            header, frame_part, tangent_part = clip_fcurve.export_curve(obj, curve)
        clip_headers.append(header)
        frames.extend(frame_part)
        tangents.extend(tangent_part)
        for f in frame_part:
            if f["frameTime"] > max_frame_time:
                max_frame_time = f["frameTime"]

    clip_data = {
        "loopType": int(obj.efx_clip_loop_type),
        "clipDuration": max_frame_time,
        "clipCount": len(clip_headers),
        "frameCount": len(frames),
        "interpolationDataCount": len(tangents),
        "clipDataSize": len(clip_headers) * _CLIP_HEADER_SIZE,
        "frameDataSize": len(frames) * _CLIP_FRAME_SIZE,
        "interpolationDataSize": len(tangents) * _CLIP_TANGENT_SIZE,
        "clips": clip_headers,
        "frames": frames,
        "interpolationData": tangents,
    }
    clip_bits = {"bitCount": obj.efx_clip_bit_count, "bits": [c.bit_index for c in curves]}
    return clip_data, clip_bits


def _expression_tree_parameters(curve) -> list:
    """一条公式要写回 JSON 的树参数表。

    两部分：

    1. **导入时存下来的原表原样带回去**（`curve.tree_parameters`）。公式文本看不出一个
       标识符是外部变量还是文件里的具名常量，这张表是唯一的真相来源。
    2. **补上公式里引用了、但表里没有的具名常量**（`expr.NAMED_CONSTANTS`）。用户在
       界面上新打一个 `PI` 时表里当然没有它，不补的话解析器按名字回退成 External，
       引擎没有东西绑给它、实机读成 0 —— 用户实测踩过这一脚。

    只补、不改：表里已经有那个哈希就不动它（文件里写的值优先于我们的默认值）。
    """
    try:
        params = json.loads(curve.tree_parameters or "[]")
    except (TypeError, ValueError):
        params = []
    if not isinstance(params, list):
        params = []
    present = {p.get("parameterNameHash") for p in params if isinstance(p, dict)}
    names = {(n.name or "").strip() for n in curve.nodes if n.kind == "VAR"}
    for name, (name_hash, value) in _expr.NAMED_CONSTANTS.items():
        if name in names and name_hash not in present:
            params.append({"parameterNameHash": name_hash,
                           "constantValue": value,
                           "source": 1})   # ExpressionParameterSource.Constant
    return params

def _export_expression_attribute(obj: Object) -> tuple[dict, dict]:
    """_populate_expression_attribute() 的反函数。只写 parsedExpressions（文本公式），把
    expressions（真正参与二进制写出的后缀栈）留空——EfxBridge 的 load 会在反序列化后调用
    CompileExpressions()（tools/EfxBridge/Program.cs，逐个把公式文本摊平回 expressions，
    同时规避三个 vendor bug，见 docs/TOPLEVEL_STRUCTURE.md）。

    ⚠ **parameters 必须原样带回去，不能留空数组。** 这里原来写的是"具名标识符不需要预先
    提供，v1 不处理"——那个判断是错的：公式文本区分不了"引擎喂的外部变量"和"值存在文件里
    的具名常量"（两者都只是一个名字），只有这张表的 `source`/`constantValue` 知道。留空的
    后果实测过：导入用了 `PI` 的官方特效再导出，`source` 从 1(Constant) 退成 2(External)、
    值从 3.1415927 变成 0，效果静默改掉（铁律 #1）。"""
    curves = sorted(obj.efx_expression_curves, key=lambda c: c.bit_index)
    expression_dict = {
        "version": obj.efx_version,
        "parsedExpressions": [
            {"expression": c.formula, "parameters": _expression_tree_parameters(c)}
            for c in curves
        ],
        "expressions": [],
    }
    expression_bits = {"bitCount": obj.efx_expression_bit_count, "bits": [c.bit_index for c in curves]}
    return expression_dict, expression_bits


def _export_material_expression_attribute(obj: Object) -> dict:
    """_populate_material_expression_attribute() 的反函数。同 `_export_expression_attribute()`：
    只写 `parsedExpressions`（文本公式），`expressions` 里每条带 v1 真正可编辑的结构字段
    （`mdfPropertyHash`/`propertyComponentIndex`/`unkn1`(`assign_type_raw`)/
    `unkn2`(`is_color`)/`struct3Count`/`unkn5`(`is_single_param`)），不带
    `components`/`parameters`（留给 C# 默认值——`EfxBridge` 的 `load` 会在反序列化后把
    每条 `parsedExpressions[i]` 摊平回同一条 `expressions[i]` 的 `components`/`parameters`，
    就地覆盖，见 `tools/EfxBridge/Program.cs` 的 `CompileExpressions()` 里
    `IMaterialExpressionAttribute` 分支；结构字段不会被摊平覆盖）。

    `struct3Count`/`unkn5` **必须写**，不能省：两者都是 `FlattenExpressionTree()` 造新对象时
    会被默认值 0 覆盖的字段（见 `model.EFXMaterialExpressionItem` 里两者各自的说明）——
    `unkn5`(`is_single_param`) 尤其容易漏，第一版实现按 `[RszVersion(EfxVersion.RE4)]` 的
    字面意思误判成"MHWs 用不到"，实测样本（`11_sfc_052.efx.5571972`）原始值是 1，漏写会
    导致编辑任意一条公式就把同一个 attribute 上其它条目的这个字段静默清零。

    条目顺序固定：`efx_material_expression_entries` 的下标就是导出后 `expressions[i]`/
    `parsedExpressions[i]` 的下标，两边一一对应，不重排、不增删——见
    `model.EFXMaterialExpressionItem` 的说明。`indices` 原样带回去（语义未证实，不把猜测当事实）。
    """
    entries = list(obj.efx_material_expression_entries)
    return {
        "version": obj.efx_version,
        "parsedExpressions": [
            {"expression": e.formula, "parameters": _expression_tree_parameters(e)}
            for e in entries
        ],
        "expressions": [
            {
                "unkn1": e.assign_type_raw,
                "unkn2": int(e.is_color),
                "mdfPropertyHash": int(e.mdf_property_hash or 0),
                "propertyComponentIndex": e.component_index,
                "struct3Count": e.struct3_count,
                "unkn5": {"value": int(e.is_single_param)},
            }
            for e in entries
        ],
        "indices": json.loads(obj.efx_material_expression_indices or "[]"),
    }


# `MdfProperty.GetSize()`（vendor EfxCommon.cs:81）：RE3 起每条 32 字节，更早的 28。
_MDF_PROPERTY_SIZE_RE3 = 32
_MDF_PROPERTY_SIZE_LEGACY = 28
_EFX_VERSION_RE3 = 2228526


def _refresh_derived_sizes(attr_dict: dict, version: int) -> None:
    """重算那几个"vendor 自己不管、但确实是从别的字段推出来的"字节长度字段。

    `RszByteSizeField` 标的字段一律不进代码生成器的重算分支（`ReeLibGenerator.cs:412` 那个
    `if` 里只有 `RszArraySizeField`），各个类要么在手写的 `DoWrite()` 里自己补、要么就没人补。
    没人补的这两个必须我们算，否则写出的字节和实际内容对不上：

    - `propertiesDataSize`（TypeMesh 系列）= `properties` 条数 × 每条字节数。实测过：加一条
      property 而不改这个值，写出的文件整个读不回来（解析在这里错位之后后面全乱）。
    - `unknDataSize`（TypeGpuMesh）= `unknData` 那个字节块的长度。语料 392/392 个实例都严格
      满足这个等式，所以它是长度前缀而不是独立数据；vendor 写出时按它决定写多少字节
      （`[RszFixedSizeArray(nameof(unknDataSize))]`），和实际块长不一致就会多写/少写字节。

    只在字典里**本来就有**对应字段时才动，不给没有这些字段的 attribute 凭空加一个。
    """
    properties = attr_dict.get("properties")
    if "propertiesDataSize" in attr_dict and isinstance(properties, list):
        size = _MDF_PROPERTY_SIZE_RE3 if version >= _EFX_VERSION_RE3 else _MDF_PROPERTY_SIZE_LEGACY
        attr_dict["propertiesDataSize"] = len(properties) * size

    if "unknDataSize" in attr_dict:
        blob = attr_dict.get("unknData")
        # System.Text.Json 把 `byte[]` 序列化成 base64 字符串（不是数字数组），空块是 null。
        if blob is None:
            attr_dict["unknDataSize"] = 0
        elif isinstance(blob, str):
            try:
                attr_dict["unknDataSize"] = len(base64.b64decode(blob))
            except (ValueError, binascii.Error):
                # 解不开就别动那个数——用户把 base64 改坏了是另一回事，这里瞎算一个 0
                # 反而会把原本还能救的块长也抹掉。
                pass


def export_attribute_object(obj: Object) -> dict:
    # $type 必须是字典的第一个键：C# 侧 EfxJsonTypeResolver 是流式读取多态判别字段来选定具体
    # EFXAttribute 子类的 JsonTypeInfo，不像 System.Text.Json 内置的 [JsonPolymorphic] 那样会
    # 缓冲整个对象再重放——$type 出现在其他字段之后会导致反序列化直接退回基类 EFXAttribute
    # （抽象/无无参构造函数），抛 NotSupportedException。已在 Blender 5.1 实测复现确认。
    attr_dict = {"$type": obj.efx_attr_type}
    attr_dict.update(model.children_to_dict(obj.efx_fields))
    _refresh_derived_sizes(attr_dict, obj.efx_version)
    attr_dict.update(model.load_opaque(obj))  # 目前只可能有 StreamSize
    attr_dict["UniqueID"] = obj.efx_unique_id
    attr_dict["Version"] = obj.efx_version
    attr_dict["type"] = obj.efx_type_id
    attr_dict["IsTypeAttribute"] = obj.efx_is_type_attribute

    if obj.efx_is_clip_attribute:
        clip_data, clip_bits = _export_clip_attribute(obj)
        attr_dict["clipData"] = clip_data
        attr_dict["clipBits"] = clip_bits

    if obj.efx_is_expression_attribute:
        expression_dict, expression_bits = _export_expression_attribute(obj)
        # 必须写小写的后备字段名，不能写 Expression/ExpressionBits：`ExpressionBits` 在每个
        # IExpressionAttribute 实现类上都是 `=> expressionBits` 这种无 setter 的只读属性，
        # System.Text.Json 反序列化时直接跳过（PreferredPropertyObjectCreationHandling
        # =Populate 只在 EfxJsonTypeResolver 里给 EFXAttribute 基类和 EfxFile/EFXEntry/
        # EFXAction 挂了，具体 attribute 子类的 JsonTypeInfo 走不到那个分支），置位信息会被
        # 静默丢掉、按 BitSet 默认值（全 0）写出。`Expression` 恰好带 setter
        # （`{ get => expressions; set => expressions = value; }`）所以能进去，但同一处用两套
        # 命名只会让下一个人再踩一次——两个都统一写小写，和 clipData/clipBits 那条路对齐。
        attr_dict["expressions"] = expression_dict
        attr_dict["expressionBits"] = expression_bits

    if obj.efx_is_material_expression_attribute:
        # 同上：写小写的真字段名 `materialExpressions`，不写 `MaterialExpressions`——这个
        # 属性虽然带 setter（不像 `ExpressionBits` 那样只读），但和 `expressions`/`expressionBits`
        # 统一走同一条约定，不给这一个字段开特例。
        attr_dict["materialExpressions"] = _export_material_expression_attribute(obj)

    # 嵌套的 efxrData：Collection 挂不到 Object 下面，所以由 attribute 拿指针指向它，
    # 见 model.py `Object.efx_nested_root` 的说明。
    nested_root = obj.efx_nested_root
    if nested_root is not None and nested_root.get("~TYPE") == model.TYPE_ROOT:
        attr_dict["efxrData"] = export_root_to_efxfile(nested_root)

    return attr_dict


def _apply_name(target: dict, obj: Object) -> None:
    """把 efx_name 写回导出字典，nameHash 按写出去的名字现算。

    `efx_name` 为空时**保留 opaque 里原有的 name 不动**：`name` 是这一版才从 opaque 挪进
    专属属性的，早先导入、存在 .blend 里的对象没有 efx_name，直接覆盖会把它们的名字清空。
    新导入的对象一定有值（build_* 里赋的），所以这条兼容分支只影响老场景。

    nameHash 写不写对 .efx 字节没有影响（vendor 写出时自己按 name 重算），现算是为了这份
    字典被复制/粘贴、存成预设再建回来的时候，不带着改名之前那个过期的哈希——否则
    _record_name_hash() 会把"用户在 Blender 里改过名"误当成"文件本身名字和哈希对不上"。
    """
    if obj.efx_name:
        target["name"] = obj.efx_name
    target["nameHash"] = name_hash.utf8_hash(target.get("name") or "")


def export_entry_object(obj: Object) -> dict:
    entry_dict = model.load_opaque(obj)  # index 已随其余 opaque 字段原样透传，见 model.py 说明。
    _apply_name(entry_dict, obj)
    entry_dict["Groups"] = [tag.name for tag in obj.efx_groups]
    entry_dict["entryAssignment"] = int(obj.efx_entry_assignment)
    entry_dict["Attributes"] = [
        export_attribute_object(attr_obj) for attr_obj in typed_children(obj, model.TYPE_ATTRIBUTE)
    ]
    return entry_dict


def export_action_object(obj: Object) -> dict:
    action_dict = model.load_opaque(obj)
    _apply_name(action_dict, obj)
    action_dict["Attributes"] = [
        export_attribute_object(attr_obj) for attr_obj in typed_children(obj, model.TYPE_ATTRIBUTE)
    ]
    return action_dict


def export_root_to_efxfile(root_col: Collection, reorder_effect_groups: bool = False) -> dict:
    """`reorder_effect_groups`：`EffectGroups` 数组的顺序处理方式。

    默认 False——保留导入时的原始顺序（`model.load_opaque()` 已经把它当普通字段带出来了）。
    C# 后端 `DoWrite()` 里的 `UpdateEffectGroups()`（EfxFile.cs:1302）仍然会按当前
    Entry.Groups 标签更新每个已匹配组的 `efxEntryIndexes`、把新增的组追加到末尾、把不再被
    引用的组清空成员但保留原位置——这些都是"数组顺序不变、内容跟着当前状态更新"，安全。

    True——传空数组，让 `UpdateEffectGroups()` 从 Entry 下标扫描顺序整个重新生成数组本身
    （老行为）。**2026-09-09 游戏内实测证实这个顺序对游戏有意义**（武器动作表大概率按数组
    下标而不是按名字/哈希引用 EffectGroups 组），默认关掉；只有明确需要把 EffectGroups 组
    重新排列时才勾 `EFX_RE_OT_export.reorder_effect_groups`。见 model.ROOT_STRUCTURAL_KEYS
    的说明。
    """
    root_obj = root_col  # 下面沿用旧名字，承载体是集合
    efxfile_dict = model.load_opaque(root_obj)
    efxfile_dict["Entries"] = [export_entry_object(obj) for obj in root_entries(root_col)]
    efxfile_dict["Actions"] = [export_action_object(obj) for obj in root_actions(root_col)]
    if reorder_effect_groups:
        efxfile_dict["EffectGroups"] = []
    else:
        efxfile_dict.setdefault("EffectGroups", [])
    efxfile_dict["Bones"] = [
        {"name": item.name, "value": int(item.value or "0")} for item in root_obj.efx_bones
    ]
    # BoneRelations 和 EffectGroups 同一个模式：C# 后端 DoWrite() 按每个 attribute 当前的
    # ParentBone 对 Bones 表重新 FindIndex，完整重算下标数组，传空数组即可，见
    # docs/TOPLEVEL_STRUCTURE.md "Bones / BoneRelations 结构调研"（EfxFile.cs:982-989）。
    efxfile_dict["BoneRelations"] = []
    efxfile_dict["FieldParameterValues"] = [
        {"name": item.name, **model.children_to_dict(item.fields)}
        for item in root_obj.efx_field_parameters
    ]
    # UvarGroups 最多 2 项，超出的会在 vendor 写出逻辑里被静默忽略（只处理下标 0/1，见
    # docs/TOPLEVEL_STRUCTURE.md "UvarGroups 结构调研"）——UI 侧的 Add 按钮已经拦住了超过
    # 2 项的情况（EFX_RE_OT_uvar_group_add），这里不需要重复校验。
    efxfile_dict["UvarGroups"] = [
        {"uvarType": int(item.uvar_type), "path": item.path, "group": item.group}
        for item in root_obj.efx_uvar_groups
    ]
    # 新版本 JSON 形状只有 3 个键（type/name/value），两个具名哈希字段 vendor 自定义的
    # JsonConverter 读 name 时就地算好，写的时候压根不输出，不需要 Python 侧提供，见
    # EFXExpressionParamItem 的说明。
    efxfile_dict["ExpressionParameters"] = [
        _export_expression_param(item) for item in root_obj.efx_expression_parameters
    ]
    return efxfile_dict


def _export_expression_param(item) -> dict:
    if item.param_type == "Float":
        value = model.json_float_out(item.value1)
    elif item.param_type == "Float2":
        value = {"X": model.json_float_out(item.value1), "Y": model.json_float_out(item.value2)}
    elif item.param_type == "Range":
        value = {
            "X": model.json_float_out(item.value1),
            "Y": model.json_float_out(item.value2),
            "Z": model.json_float_out(item.value3),
        }
    else:  # "Color"
        value = {"rgba": int(item.rgba_str or "0")}
    return {"type": item.param_type, "name": item.name, "value": value}


class BoneReferenceError(Exception):
    """check_bone_references() 校验失败时抛出：某个 attribute 的 ParentBone 引用了不在
    efx_bones 列表里的名字。不在这里静默放行——见 check_bone_references() 的说明。"""


def _missing_bone_refs(parent_obj: Object, known_names: set) -> list:
    missing = []
    for attr_obj in typed_children(parent_obj, model.TYPE_ATTRIBUTE):
        for node in attr_obj.efx_fields:
            if (
                node.key == "ParentBone"
                and node.data_type == "STRING"
                and node.string_value
                and node.string_value not in known_names
            ):
                missing.append(f'{attr_obj.name}: "{node.string_value}"')
    return missing


def check_bone_references(root_col: Collection) -> None:
    """导出前校验：任何 attribute 的 ParentBone 字段只要非空，必须能在 root_col.efx_bones
    里找到同名条目。C# 后端写出时用 Bones.FindIndex(name) 反查下标，找不到会静默写成 -1
    （"无父骨骼"），不报任何异常或警告（见 docs/TOPLEVEL_STRUCTURE.md "风险 2"）——这正是
    架构决策 9 想避免的"错误结构骗过用户"，只是这次是我们自己的 Python 胶水层要对齐这个纪律，
    不是 C# 解析失败那种情况。找到不一致就直接拒绝导出，不做自动同步/静默降级——用户没有
    确认过"骨骼在游戏里到底怎么工作"之前，宁可让用户手动维护 efx_bones 列表。

    只检查顶层文件自己的 Entries/Actions，不递归进嵌套 PlayEmitter.efxrData 子树：vendor 源码
    读时用 `parentFile?.Bones ?? Bones` 解析嵌套文件里的骨骼引用（用外层文件的 Bones 表），
    但写时用的是当前文件自己的 `Bones`（不查 parentFile），读写不对称——嵌套树的骨骼引用重新
    导出后大概率会失效，这是 vendor 自身的行为、不是这个校验函数能堵上的，范围先收在顶层，
    等有真实带嵌套骨骼绑定的样本确认这条路径实际行为后再决定要不要处理。
    """
    known_names = {item.name for item in root_col.efx_bones}
    missing = []
    for entry_obj in root_entries(root_col):
        missing.extend(_missing_bone_refs(entry_obj, known_names))
    for action_obj in root_actions(root_col):
        missing.extend(_missing_bone_refs(action_obj, known_names))
    if missing:
        raise BoneReferenceError(
            "以下 attribute 的 ParentBone 引用了不在 Bones 列表里的骨骼名字，"
            "导出会静默丢失绑定，请先在 Root 面板的 Bones 列表里添加对应名字：\n"
            + "\n".join(f"  {m}" for m in missing)
        )


class BoneRelationAlignmentError(Exception):
    """check_bone_relation_alignment() 校验失败时抛出：文件声明的 BoneRelations 槽位数和
    vendor 认出来的骨骼引用 attribute 数量对不上。整文件拒绝导入，见该函数的说明。"""


def _bone_relation_scopes(efxfile_dict: dict, path: str):
    """枚举 (作用域路径, EfxFile 字典)。一个"作用域"= 一个独立的 BoneRelations 索引流：顶层
    文件一个，每个内嵌 `PlayEmitter.efxrData` 各一个（vendor `SetupBoneReferences()` 对嵌套
    文件是递归调用、各消费各自的数组）。识别嵌套同 build_root_from_efxfile()：看 attribute
    字典里有没有 `efxrData` 键，不按 $type 类名列举。"""
    yield path, efxfile_dict
    for key in ("Entries", "Actions"):
        for i, container in enumerate(efxfile_dict.get(key) or []):
            for attr in container.get("Attributes") or []:
                nested = attr.get("efxrData")
                if isinstance(nested, dict):
                    yield from _bone_relation_scopes(nested, f"{path}/{key}[{i}].efxrData")


def _bone_relation_consumers(scope: dict) -> int:
    """一个作用域里"会消费 BoneRelations 槽位"的 attribute 个数。判据是 JSON 里有没有
    `ParentBone` 键——这个键只由 vendor 的 `IBoneRelationAttribute` 实现类产生，所以这个计数
    恰好等于 vendor 读文件时实际消费掉的槽位数。只数 Entries，不数 Actions：
    `SetupBoneReferences()` 本身就只遍历 Entries。"""
    return sum(
        1
        for entry in scope.get("Entries") or []
        for attr in entry.get("Attributes") or []
        if "ParentBone" in attr
    )


def bone_relation_alignment_problems(efxfile_dict: dict) -> list[str]:
    """收集所有作用域里 `BoneRelations` 长度和消费者个数对不上的问题，一行一条；空 = 对齐正常。

    给 `check_bone_relation_alignment()` 和"首选项里勾了绕过"的导入路径共用：前者拿它拼异常，
    后者拿它拼放行警告，两边判据是同一份，不会出现"校验说错位、放行说没问题"。
    """
    problems = []
    for path, scope in _bone_relation_scopes(efxfile_dict, ""):
        relations = scope.get("BoneRelations")
        if relations is None:
            continue          # 拿不到就不判（正常 MHWs 文件不会走到这里）
        consumers = _bone_relation_consumers(scope)
        if len(relations) != consumers:
            where = path or "顶层文件"
            problems.append(f"{where}: 文件声明 {len(relations)} 个骨骼绑定槽位，实际只认出 {consumers} 个")
    return problems


def check_bone_relation_alignment(efxfile_dict: dict) -> None:
    """导入前校验：每个作用域里，`BoneRelations` 的长度必须等于会消费它的 attribute 个数。

    `Bones`/`BoneRelations` 是**位置制**的——`BoneRelations` 是一个扁平下标数组，vendor 按
    "遇到顺序"给每个骨骼引用 attribute 分配下一个下标。这意味着"谁是消费者"这个集合必须和
    游戏侧完全一致：**差一个，整条流就从那里起全体错位**，后面每个 attribute 都被绑到别人的
    骨头上，而且导出时 `BoneRelations` 会按（更少的）消费者数量整体重建，静默少写若干个
    槽位、永久丢掉绑定关系。

    `BoneRelations` 的长度来自 `Header.boneAttributeEntryCount`，是游戏自己的导出器写进文件
    的数字，所以这个比对不依赖任何我们这边的猜测。历史上真的漏过两个类型
    （`TypeStrainRibbonV3` / `FluidParticle2DSimulator`，全语料 2.4% 的文件受影响，见
    KNOWN_UPSTREAM_ISSUES.md #9，已由 vendor-patches/0004-* 修复）——这道校验就是为了下次
    再冒出第三个时当场拒绝导入，而不是让用户拿着错位的绑定改完再导出。

    按"解析失败整文件拒绝"：错位是全局性的，没有"只坏了这一个 attribute"这种局部降级可言。
    唯一的放行路径是插件首选项里的「绕过骨骼绑定索引对齐校验」，那一步在导入算子里做，不在这里。
    """
    problems = bone_relation_alignment_problems(efxfile_dict)
    if problems:
        raise BoneRelationAlignmentError(
            "骨骼绑定索引表对不上，已拒绝导入整个文件——继续导入会把特效绑到错误的骨骼上，"
            "导出时还会丢掉绑定关系：\n"
            + "\n".join(f"  {m}" for m in problems)
            + "\n这说明有一类 attribute 会占用骨骼绑定槽位但当前还没被识别出来。"
        )


class ClipBitError(Exception):
    """check_clip_bits() 校验失败时抛出：某个 Clip attribute 的曲线 bit_index 越界（超出
    efx_clip_bit_count）或重复（两条曲线用了同一个 bit）。不在这里静默截断/去重——越界会让
    C# 侧 `BitSet.SetBit()` 在 load 阶段直接抛数组越界异常（不是理论风险，`Bits[bitIndex >>
    5]` 直接访问底层 int 数组），重复会让两条曲线的数据在写出时对同一个 bit 位互相覆盖，两种
    情况都是"看起来正常但实际出错/丢数据"，按架构决策 9 直接拒绝导出，不做自动修复。"""


def _clip_bit_issues(attr_obj: Object) -> list:
    if not attr_obj.efx_is_clip_attribute:
        return []
    bit_count = attr_obj.efx_clip_bit_count
    issues = []
    seen = set()
    for curve in attr_obj.efx_clip_curves:
        if not (0 <= curve.bit_index < bit_count):
            issues.append(f"{attr_obj.name}: bit_index {curve.bit_index} 超出范围 [0, {bit_count})")
        elif curve.bit_index in seen:
            issues.append(f"{attr_obj.name}: bit_index {curve.bit_index} 被多条曲线重复使用")
        seen.add(curve.bit_index)
    return issues


def _walk_clip_issues(obj: Object, leaf_check) -> list:
    """递归遍历一个 ~TYPE 对象树下所有 EFX_ATTRIBUTE（含嵌套 PlayEmitter.efxrData 子树里的），
    对每个 Clip attribute 跑 `leaf_check(attr_obj) -> list[str]` 收集问题。和
    check_bone_references() 不同，这里不需要排除嵌套子树——Clip 的校验都是纯粹局部的（不依赖
    任何文件级共享表，不像 Bones 那样有已知的嵌套读写不对称问题），直接沿 Blender
    parent-child 关系整棵树走一遍即可。`leaf_check` 参数化是因为 bit_index 校验
    （`_clip_bit_issues`）和插值类型校验（`_clip_interpolation_issues`）除了叶子检查逻辑外
    树遍历部分完全一样。"""
    issues = []
    if obj.get("~TYPE") == model.TYPE_ATTRIBUTE:
        issues.extend(leaf_check(obj))
        # 嵌套的 efxrData 是一个集合，不在 children 里，走指针下去
        nested = obj.efx_nested_root
        if nested is not None and nested.get("~TYPE") == model.TYPE_ROOT:
            issues.extend(_walk_clip_issues_root(nested, leaf_check))
    for child in obj.children:
        if child.get("~TYPE") in (model.TYPE_ENTRY, model.TYPE_ACTION, model.TYPE_ATTRIBUTE):
            issues.extend(_walk_clip_issues(child, leaf_check))
    return issues


def _walk_clip_issues_root(root_col: Collection, leaf_check) -> list:
    issues = []
    for obj in root_entries(root_col) + root_actions(root_col):
        issues.extend(_walk_clip_issues(obj, leaf_check))
    return issues


def check_clip_bits(root_col: Collection) -> None:
    """导出前校验：见 ClipBitError 的说明。"""
    issues = _walk_clip_issues_root(root_col, _clip_bit_issues)
    if issues:
        raise ClipBitError(
            "以下 Clip attribute 的曲线 bit_index 有问题（越界或重复），会导致导出出错或"
            "静默丢数据，请先修正：\n" + "\n".join(f"  {m}" for m in issues)
        )


class ClipInterpolationError(Exception):
    """check_clip_interpolations() 校验失败时抛出：某条 Clip 曲线的 fcurve 关键帧用了
    `clip_fcurve._STANDARD_EXPORT_INTERP`（Constant/Linear/Bezier）以外的插值类型——
    2026-09-19 用户拍板收紧到只有这三个 Blender 原生真实类型才能导出，Event 借用的 SINE
    占位名字也在拦截范围内（它不是真的正弦缓动）。按铁律 #1 直接拦截，不悄悄降级成某个
    凑合的邻近值。message 就是给用户看的原文，不额外拼位置信息——见下面的说明。"""


def _clip_interpolation_issues(attr_obj: Object) -> list:
    if not attr_obj.efx_is_clip_attribute:
        return []
    from . import clip_fcurve

    issues = []
    for curve in attr_obj.efx_clip_curves:
        issues.extend(clip_fcurve.curve_interpolation_issues(attr_obj, curve))
    return issues


def check_clip_interpolations(root_col: Collection) -> None:
    """导出前校验：见 ClipInterpolationError 的说明。

    ⚠ 2026-09-19 用户拍板：弹窗文案只保留这一句话本身，不额外拼"是哪个 attribute/哪个
    bit"这类位置信息，也不解释"为什么只认这三种"——按用户原话"就这么写，不要加多余的
    描述"。这跟仓库其它校验（`ClipBitError`/`BoneRelationAlignmentError` 等，都会拼具体
    出错位置）风格不一致，是这条校验专门要的效果，不是疏漏。"""
    bad_names = sorted(set(_walk_clip_issues_root(root_col, _clip_interpolation_issues)))
    if bad_names:
        raise ClipInterpolationError(
            "\n".join(f'不支持的插值类型{name}，请使用"常量"、"线性"或者"贝塞尔"其中一种'
                      for name in bad_names)
        )


class ExpressionBitError(Exception):
    """check_expression_bits() 校验失败时抛出：某个 Expression attribute 的公式 bit_index
    越界或重复。和 ClipBitError 是同一个 BitSet 家族的同一类风险（越界让 C# 侧
    `BitSet.SetBit()` 数组越界，重复让两条公式在写出时互相覆盖），按架构决策 9 直接拒绝导出，
    不做自动修复。"""


def _expression_bit_issues(attr_obj: Object) -> list:
    if not attr_obj.efx_is_expression_attribute:
        return []
    bit_count = attr_obj.efx_expression_bit_count
    issues = []
    seen = set()
    for curve in attr_obj.efx_expression_curves:
        if not (0 <= curve.bit_index < bit_count):
            issues.append(f"{attr_obj.name}: bit_index {curve.bit_index} 超出范围 [0, {bit_count})")
        elif curve.bit_index in seen:
            issues.append(f"{attr_obj.name}: bit_index {curve.bit_index} 被多条公式重复使用")
        seen.add(curve.bit_index)
    return issues


def _walk_expression_issues(obj: Object) -> list:
    """递归遍历一个 ~TYPE 对象树下所有 EFX_ATTRIBUTE（含嵌套 PlayEmitter.efxrData 子树里的），
    收集 Expression bit 校验问题。和 _walk_clip_issues() 一样是纯局部校验，直接沿 Blender
    parent-child 关系整棵树走一遍即可。"""
    issues = []
    if obj.get("~TYPE") == model.TYPE_ATTRIBUTE:
        issues.extend(_expression_bit_issues(obj))
        nested = obj.efx_nested_root
        if nested is not None and nested.get("~TYPE") == model.TYPE_ROOT:
            issues.extend(_walk_expression_issues_root(nested))
    for child in obj.children:
        if child.get("~TYPE") in (model.TYPE_ENTRY, model.TYPE_ACTION, model.TYPE_ATTRIBUTE):
            issues.extend(_walk_expression_issues(child))
    return issues


def _walk_expression_issues_root(root_col: Collection) -> list:
    issues = []
    for obj in root_entries(root_col) + root_actions(root_col):
        issues.extend(_walk_expression_issues(obj))
    return issues


def check_expression_bits(root_col: Collection) -> None:
    """导出前校验：见 ExpressionBitError 的说明。"""
    issues = _walk_expression_issues_root(root_col)
    if issues:
        raise ExpressionBitError(
            "以下 Expression attribute 的公式 bit_index 有问题（越界或重复），会导致导出出错或"
            "静默丢数据，请先修正：\n" + "\n".join(f"  {m}" for m in issues)
        )


# ---------------------------------------------------------------------------
# 公式记法版本
# ---------------------------------------------------------------------------
# vendor `1c2f92d` 起，引擎记法的操作数顺序和多参函数的参数顺序整体翻了过来（见
# efx_sim/expr.py 模块 docstring）。公式在 .blend 里存的就是引擎文本（`formula`），旧版插件
# 存下的 `(a / b)` 原意是 `b / a`——新版照样能解析、不报错，导出就静默变成 `a / b`。
#
# 所以每个 EFX_ROOT 建出来时打一个记法版本号；没有这个版本号、而且带公式的树一律拒绝导出
# （铁律 #1）。用户重新导入原始 .efx 就行。2026-09-24 用户拍板选"拒绝"，不做自动迁移。
#
# 同一条公式还能经 Copy/Paste 和 Entry 预设从旧树流进新树，那两条路在 copy_paste.py /
# entry_presets.py 里用同一个判据拦住，否则旧写法会被"洗"进一棵打了新版本号的树。
EXPR_NOTATION_KEY = "efx_re_expr_notation"
EXPR_NOTATION_VERSION = 2

EXPR_NOTATION_STALE_MESSAGE = (
    "这里的公式是旧版插件按旧写法存的，新版会读错它们的含义。"
    "请重新导入原始 .efx 文件后再操作。"
)


class ExpressionNotationError(Exception):
    """check_expression_notation() 校验失败时抛出：见上面这一节的说明。"""


def stamp_expression_notation(root_col: Collection) -> None:
    root_col[EXPR_NOTATION_KEY] = EXPR_NOTATION_VERSION


def has_current_expression_notation(root_col: Collection | None) -> bool:
    return root_col is not None and root_col.get(EXPR_NOTATION_KEY) == EXPR_NOTATION_VERSION


def dict_has_expressions(data) -> bool:
    """导出 dict 里有没有公式文本。公式树在 JSON 里的形状是 `{"expression": str, ...}`
    （`Program.cs` 的 `FixedExpressionTreeJsonConverter`），不管挂在哪种 attribute 上。
    按导出结果判而不是按 Blender 侧的存储位置判，这样以后新增的公式载体也漏不掉。"""
    stack = [data]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            if isinstance(item.get("expression"), str):
                return True
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
    return False


def _roots_in_tree(root_col: Collection) -> list:
    """`root_col` 自己 + 它下面所有 PlayEmitter 嵌套的 EFX_ROOT。"""
    out = [root_col]
    for parent_obj in root_entries(root_col) + root_actions(root_col):
        for attr_obj in typed_children(parent_obj, model.TYPE_ATTRIBUTE):
            nested = attr_obj.efx_nested_root
            if nested is not None and nested.get("~TYPE") == model.TYPE_ROOT:
                out.extend(_roots_in_tree(nested))
    return out


def check_expression_notation(root_col: Collection, data: dict) -> None:
    """导出前校验：`data` 是 `export_root_to_efxfile(root_col)` 的产物。"""
    stale = [r.name for r in _roots_in_tree(root_col) if not has_current_expression_notation(r)]
    if stale and dict_has_expressions(data):
        raise ExpressionNotationError(f"'{root_col.name}'：{EXPR_NOTATION_STALE_MESSAGE}")


# ---------------------------------------------------------------------------
# 字段名版本
# ---------------------------------------------------------------------------
# 0.4 起字段名换成 REasy 的引擎名（见 legacy_fields.py）。旧版插件建的树没有这个版本号，
# 树里的字段节点还是旧名：导出时整棵树按映射表改名再交给 EfxBridge；面板上显示的仍是旧名，
# 重新导入原始 .efx 才会换成新名。往旧树里粘贴新名内容会混出两套名字，直接拒绝。
FIELD_SCHEMA_KEY = "efx_re_field_schema"
FIELD_SCHEMA_VERSION = 2

FIELD_SCHEMA_STALE_MESSAGE = (
    "这棵树是旧版插件导入的，字段还是旧名，不能往里粘贴新版内容。"
    "请重新导入原始 .efx（或先导出一次再导入）后再操作。"
)


def stamp_field_schema(root_col: Collection) -> None:
    root_col[FIELD_SCHEMA_KEY] = FIELD_SCHEMA_VERSION


def has_current_field_schema(root_col: Collection | None) -> bool:
    return root_col is not None and root_col.get(FIELD_SCHEMA_KEY) == FIELD_SCHEMA_VERSION


def upgrade_exported_data(root_col: Collection | None, data) -> list[str]:
    """`data` 是从 `root_col` 这棵树导出的 dict。旧树就原地改成新名，返回丢弃的旧路径；
    新树只做 `legacy_fields.repair()`。"""
    from . import legacy_fields
    if has_current_field_schema(root_col):
        legacy_fields.repair(data)
        return []
    return legacy_fields.migrate(data)


def upgrade_payload_data(payload: dict) -> list[str]:
    """剪贴板 / 预设里存的 `{"data": ..., "field_schema": ...}`：没有版本号的是旧名，原地升级；
    已是新版本号的只做 `legacy_fields.repair()`。"""
    from . import legacy_fields
    if payload.get("field_schema") == FIELD_SCHEMA_VERSION:
        legacy_fields.repair(payload.get("data"))
        return []
    dropped = legacy_fields.migrate(payload.get("data"))
    payload["field_schema"] = FIELD_SCHEMA_VERSION
    return dropped


# 已知"能读进来、改得动、但 vendor 写不回去"的构造，登记在 KNOWN_UPSTREAM_ISSUES.md。
# 目前 #6（Func18/19/20 两参函数）、#7（material 字段反序列化）都已经修掉了——#7 在
# EfxBridge 自己的 JSON 多态配置里修（`MaterialPolymorphismResolver`，
# tools/EfxBridge/Program.cs），#6 是少见的、正式打了本地补丁的 vendor 例外
# （tools/vendor-patches/，CLAUDE.md 铁律 #2 的唯一例外）。两条都没剩下要在这里拦的构造，
# 下面这个函数暂时是空的——**空是因为已知问题都解决了，不是没做**，下次撞上新的"能导入、
# 改得动、但确定写不回去"的构造，就往 `_unwritable_in_attribute()` 里加一条分支。
#
# 这个清单本来就是**提前告知**用，不是拦截：真正的关卡还是导出时 `bridge.load_efx()` 抛
# BridgeError（响亮失败，不会静默写坏文件）。刻意不做成硬拦截——上游哪天修好了，硬拦截会
# 因为我们这份名单过期而继续挡着，而"先警告、照样试一次"在修好之后自动就通了。
def _unwritable_in_attribute(attr_obj: Object) -> list[str]:
    return []


def name_hash_drift(root_col: Collection) -> list[tuple[Object, int, str | None]]:
    """导入时 nameHash 就和名字对不上、**现在的名字也还没改到对上**的 Entry/Action：
    `[(对象, 原 nameHash, 原哈希能反查出的名字或 None), ...]`，含嵌套 efxrData。

    导出时 vendor 会按当前名字重算 nameHash，这些对象的哈希一定会变——游戏如果按原哈希找它
    （外部动作表之类），导出后就找不到了，看起来就像这个 Entry/Action 丢了。这里只报告、不拦：
    名字是用户能看见、能改的，改回反查出的名字（面板上一键）哈希就对上了。
    """
    from . import semantics

    drift = []

    def visit_root(col: Collection) -> None:
        for obj in root_entries(col) + root_actions(col):
            raw = obj.efx_orig_name_hash
            if raw and int(raw) != name_hash.utf8_hash(obj.efx_name or ""):
                drift.append((obj, int(raw), semantics.lookup_efx_name_hash(int(raw))))
            for attr_obj in typed_children(obj, model.TYPE_ATTRIBUTE):
                nested = attr_obj.efx_nested_root
                if nested is not None and nested.get("~TYPE") == model.TYPE_ROOT:
                    visit_root(nested)

    visit_root(root_col)
    return drift


def describe_name_hash_drift(drift: list) -> str:
    """name_hash_drift() 的结果拼成一行给 self.report() 用。"""
    parts = [
        f"'{obj.efx_name}'（原哈希 {orig}" + (f" = '{known}'" if known else "，名字未知") + "）"
        for obj, orig, known in drift[:3]
    ]
    return "、".join(parts) + ("……" if len(drift) > 3 else "")


def unwritable_constructs(root_col: Collection) -> list[str]:
    """整棵树里"注定导不出去"的构造，一行一条；空列表 = 没发现已知问题。

    **空列表不等于一定能导出**——只代表没撞上我们已知的那几个上游缺口。
    """
    issues: list[str] = []
    for parent_obj in root_entries(root_col) + root_actions(root_col):
        for attr_obj in typed_children(parent_obj, model.TYPE_ATTRIBUTE):
            issues.extend(_unwritable_in_attribute(attr_obj))
            nested = attr_obj.efx_nested_root
            if nested is not None and nested.get("~TYPE") == model.TYPE_ROOT:
                # PlayEmitter 内嵌的那个完整 EfxFile 也要查——它和外层一起写出，
                # 里面有一个写不回去，整个文件就出不去。
                issues.extend(unwritable_constructs(nested))
    return issues


def collect_issues(root_col: Collection) -> list[str]:
    """把导出前那三项校验各跑一遍，收集**全部**问题，返回人类可读的一行一条；空列表 = 没问题。

    和上面三个 check_*() 的分工：那三个是导出路径上的关卡，发现问题直接抛异常拦下导出（架构
    决策 9，不静默降级）；这个是给面板 Validate 按钮用的，用户主动点一下想知道"现在这棵树能
    不能导出"，所以要一次把所有问题都列出来，不能第一条就中断。判据完全复用，不另写一套——
    两边结论不一致的话，Validate 说"没问题"、导出却失败，比没有 Validate 更糟。
    """
    known_names = {item.name for item in root_col.efx_bones}
    issues: list[str] = []
    for entry_obj in root_entries(root_col):
        issues.extend(f"ParentBone 不在骨骼表里 — {m}" for m in _missing_bone_refs(entry_obj, known_names))
    for action_obj in root_actions(root_col):
        issues.extend(f"ParentBone 不在骨骼表里 — {m}" for m in _missing_bone_refs(action_obj, known_names))
    issues.extend(f"Clip bit — {m}" for m in _walk_clip_issues_root(root_col))
    issues.extend(f"Expression bit — {m}" for m in _walk_expression_issues_root(root_col))
    # 上游写不回去的构造：和上面几项性质不同（不是用户编辑出来的问题，是这个文件本来就
    # 导不出去），但对"我现在这棵树能不能导出"这个问题同样是答案的一部分，一起列出来。
    issues.extend(f"上游缺口 — {m}" for m in unwritable_constructs(root_col))
    return issues
