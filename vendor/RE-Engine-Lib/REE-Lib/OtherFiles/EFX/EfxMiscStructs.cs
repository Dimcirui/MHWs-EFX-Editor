using System.Numerics;
using ReeLib.Efx.Enums;
using ReeLib.Efx.Structs.Common;
using ReeLib.InternalAttributes;
using ReeLib.via;

namespace ReeLib.Efx.Structs.Misc;

public enum DistortionType
{
	Blur = 0,
	Refract = 1,
	BlurTexture = 2
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.DepthOperator, EfxVersion.RE2, EfxVersion.DMC5, EfxVersion.RE3, EfxVersion.RE8, EfxVersion.RERT, EfxVersion.RE4, EfxVersion.DD2)]
public partial class EFXAttributeDepthOperator : ReeLib.Efx.EFXAttribute
{
    public EFXAttributeDepthOperator() : base(EfxAttributeType.DepthOperator) { }

    // 名字取自 re4.exe 文本解析器（slot 18），文件偏移由原生标记实验（加载器 slot 5 → 构建器 slot 15）对上；
    // 成对值的抽样方式没读，按 via.Range 声明。
    public uint Attribute;
    public float Distance;      // 解析器里 FrontDistance、StickDistance 写同一个位置
    public float YNormalRange;  // 度；构建器换算后写入（BackDistance 与它同位）
    // ReserveEmitOnSurface, TimeStuck: names from REasy (https://github.com/seifhassine/REasy, MIT).
    [RszVersion(EfxVersion.RE8)]
    public float ReserveEmitOnSurface;

    [RszVersion(EfxVersion.RE4, EndAt = nameof(DripSpeedCoef))]
    public via.Range TimeStuck;
    public via.Range DripSpeed;
    public via.Range DripLength;
    public float Parameters4;  // REasy: parameters4
    public via.Range DripSpeedCoef;
}

/// <summary>MHWilds and later. Layout and names from REasy (https://github.com/seifhassine/REasy, MIT): front and back
/// distance and the bounce rate come before Distance, and TimeStuck moved behind Parameter4.</summary>
[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.DepthOperator, EfxVersion.MHWilds)]
public partial class EFXAttributeDepthOperatorV2 : ReeLib.Efx.EFXAttribute
{
    public EFXAttributeDepthOperatorV2() : base(EfxAttributeType.DepthOperator) { }

    public uint Attribute;
    public float FrontDistance;
    public float BackDistance;
    public float BounceRate;
    public float Distance;
    public float YNormalRange;
    public float Parameter4;
    public via.Range TimeStuck;
    public via.Range DripSpeed;
    public via.Range DripLength;
    public via.Range DripSpeedCoef;
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.Distortion, EfxVersion.RE7, EfxVersion.RE2, EfxVersion.DMC5, EfxVersion.RE3, EfxVersion.RE8, EfxVersion.RERT, EfxVersion.RE4)]
public partial class EFXAttributeDistortion : EFXAttribute
{
	public EFXAttributeDistortion() : base(EfxAttributeType.Distortion) { }

	// 名字来自 re4.exe（加载器 3d28ad0 读 UniqueID + 0x14 字节）。MHWI 的 REFRACTION 就是这个属性，
	// MHWI 的 alphaBlend 实际是 Influence。
	public DistortionType DistortionType;
	// 公式读自 primitivevfx_2/_3 的像素着色器；Gpu* 类型的绘制着色器没有场景颜色贴图，放在 Gpu* 上无效。
	// 强度，先乘粒子 alpha α。Refract：偏移 = Influence·α·(2·贴图RG − 1)，视空间米；
	// Blur：水平 9 点高斯，间距 Influence·α 像素；BlurTexture：沿贴图 RG 方向单侧 9 点拖影，步长 Influence·α 像素。
	// 最终颜色 = 场景采样 × lerp(1, 顶点色.rgb + 高光, α)。
	public float Influence;
	// 高光 = SpecularColor.rgb·SpecularColor.a · 2^SpecularIntensity · B^(2.2·SpecularPower)，B = 贴图蓝通道；
	// SpecularPower < 1e-6 时关闭。三种类型都会加。

	[RszVersion(EfxVersion.RE3, EndAt = nameof(SpecularColor))]
	public float SpecularPower;
	public float SpecularIntensity;
	[RszVersion(EfxVersion.RE8)]
	public via.Color SpecularColor;

	[RszVersion(EfxVersion.DD2, EndAt = nameof(FadeScreenEdge))]
	public float AlphaBlend;
	public bool FadeScreenEdge;
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.DistortionExpression, EfxVersion.DD2)]
public partial class EFXAttributeDistortionExpression : EFXAttribute, IExpressionAttribute
{
	public EFXExpressionList? Expression { get => expressions; set => expressions = value; }
	public BitSet ExpressionBits => expressionBits;

	public EFXAttributeDistortionExpression() : base(EfxAttributeType.DistortionExpression) { }

	[RszClassInstance] public BitSet expressionBits = new BitSet(5);
	public ExpressionAssignType Influence;
	public ExpressionAssignType SpecularPower;
	public ExpressionAssignType SpecularIntensity;
	public ExpressionAssignType SpecularColor;
	public ExpressionAssignType SpecularAlpha;
	[RszClassInstance, RszConstructorParams(nameof(Version))] public EFXExpressionList? expressions;
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.ProceduralDistortion, EfxVersion.RE4, EfxVersion.DD2)]
public partial class EFXAttributeProceduralDistortion : ReeLib.Efx.EFXAttribute
{
    public EFXAttributeProceduralDistortion() : base(EfxAttributeType.ProceduralDistortion) { }

    [RszVersion(EfxVersion.RE8)]//TODO Verify older versions
	public uint Flags;
	public float UScale;
	public float VScale;
	public float VerticalFrequency;
	public float VerticalAmplitude;
	public float VerticalTimer;

    [RszVersion(EfxVersion.RE8, EndAt = nameof(RadialOscillationAmplitudeNoiseAmplitude))]
	public float HorizontalFrequency;
	public float HorizontalAmplitude;
	public float HorizontalTimer;
	public float SpinMax;
	public float SpinTimer;
	public float SpinTimerCoef;
	public float RadialOscillationFrequency;
	public float RadialOscillationAmplitude;
	public float RadialOscillationFrequencyNoiseFrequency;
	public float RadialOscillationFrequencyNoiseAmplitude;
	public float RadialOscillationAmplitudeNoiseFrequency;
	public float RadialOscillationAmplitudeNoiseAmplitude;
	public float RadialOscillationTimer;
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.ProceduralDistortionDelayFrame, EfxVersion.RE4)]
public partial class EFXAttributeProceduralDistortionDelayFrame : EFXAttribute
{
	public EFXAttributeProceduralDistortionDelayFrame() : base(EfxAttributeType.ProceduralDistortionDelayFrame) { }

	public int DelayFrameS;
	public int DelayFrameR;
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.ProceduralDistortionClip, EfxVersion.RE4, EfxVersion.DD2)]
public partial class EFXAttributeProceduralDistortionClip : EFXAttribute, IClipAttribute
{
    public EfxClipData Clip => clipData;
    public BitSet ClipBits => clipBits;

    public EFXAttributeProceduralDistortionClip() : base(EfxAttributeType.ProceduralDistortionClip) { }

	[RszClassInstance] public BitSet clipBits = new BitSet(7);
    public uint UserData;
	[RszClassInstance] public EfxClipData clipData = new();
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.ProceduralDistortionExpression, EfxVersion.DD2)]
public partial class EFXAttributeProceduralDistortionExpression : EFXAttribute, IExpressionAttribute
{
	public EFXExpressionList? Expression { get => expressions; set => expressions = value; }
	public BitSet ExpressionBits => expressionBits;

	public EFXAttributeProceduralDistortionExpression() : base(EfxAttributeType.ProceduralDistortionExpression) { }

	[RszClassInstance] public BitSet expressionBits = new BitSet(18);
	public ExpressionAssignType UScale;
	public ExpressionAssignType VScale;
	public ExpressionAssignType VerticalFrequency;
	public ExpressionAssignType VerticalAmplitude;
	public ExpressionAssignType VerticalTimer;
	public ExpressionAssignType HorizontalFrequency;
	public ExpressionAssignType HorizontalAmplitude;
	public ExpressionAssignType HorizontalTimer;
	public ExpressionAssignType SpinMax;
	public ExpressionAssignType SpinTimer;
	public ExpressionAssignType SpinTimerCoef;
	public ExpressionAssignType RadialOscillationFrequency;
	public ExpressionAssignType RadialOscillationAmplitude;
	public ExpressionAssignType RadialOscillationFrequencyNoiseFrequency;
	public ExpressionAssignType RadialOscillationFrequencyNoiseAmplitude;
	public ExpressionAssignType RadialOscillationAmplitudeNoiseFrequency;
	public ExpressionAssignType RadialOscillationAmplitudeNoiseAmplitude;
	public ExpressionAssignType RadialOscillationTimer;

	[RszClassInstance, RszConstructorParams(nameof(Version))] public EFXExpressionList? expressions;
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.FakeDoF, EfxVersion.DMC5)]
public partial class EFXAttributeFakeDoF : ReeLib.Efx.EFXAttribute
{
    public EFXAttributeFakeDoF() : base(EfxAttributeType.FakeDoF) { }

    // 名字取自 MonsterHunterWilds.exe 文本解析器（vtable e0ff6e0）；五个字段由构建器实跑确认逐字原样拷贝。
    public float Near;
    public float MaxScale;
    public float MinAlpha;
    public uint UsingMipLevel;
    public float VanishDistance;
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.WindInfluence3D, EfxVersion.RE8, EfxVersion.RE4)]
public partial class EFXAttributeWindInfluence3D : EFXAttribute
{
	public EFXAttributeWindInfluence3D() : base(EfxAttributeType.WindInfluence3D) { }

	public via.Range InfluenceRate;
	public via.Range InfluenceCoef;
	public via.RangeI InfluenceFrame;
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.WindInfluence3DDelayFrame, EfxVersion.DD2)]
public partial class EFXAttributeWindInfluence3DDelayFrame : EFXAttribute
{
	public EFXAttributeWindInfluence3DDelayFrame() : base(EfxAttributeType.WindInfluence3DDelayFrame) { }

	public int DelayFrameS;
	public int DelayFrameR;
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.DepthOcclusion, EfxVersion.RE8)]
public partial class EFXAttributeDepthOcclusion : EFXAttribute
{
	public EFXAttributeDepthOcclusion() : base(EfxAttributeType.DepthOcclusion) { }

	public uint Attribute;
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.PlaneCollider, EfxVersion.RE8, EfxVersion.RE4)]
public partial class EFXAttributePlaneCollider : EFXAttribute
{
	public EFXAttributePlaneCollider() : base(EfxAttributeType.PlaneCollider) { }

    // MonsterHunterWilds.exe 文本解析器（vtable e102cc0）把 RotationOrder 写进这个字；语料取值（264、650、810 等）
    // 是位域，所以保留 Flags，RotationOrder 应只占其中几位（哪几位没读）。其余字段名与解析器一致。
    public uint Flags;
	public Vector3 Position;
    public Vector3 Rotation;
    public via.RangeI BounceNum;
    public via.Range BounceRate;
    public Vector3 FaceNormalRotation;
    public via.RangeI IdleTime;

}


[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.FixRandomGenerator, EfxVersion.DMC5, EfxVersion.RE4)]
public partial class EFXAttributeFixRandomGenerator : EFXAttribute
{
	public EFXAttributeFixRandomGenerator() : base(EfxAttributeType.FixRandomGenerator) { }

	// re4.exe 里没有这个属性的字段名字符串（vtable 7a12670，加载器 3d88390 读 UniqueID + 0x28 字节，构建器 3d88440），
	// 名字是按作用起的。发射器构建时从种子表里挑一个当发射器的随机种子（E+0x110）：
	// 槽位 = hash % useRandomSeedTableCount；种子为 -1 表示改用新的随机种子。
	// 候选槽位数（不是抽取次数）。count > 1 且没有分组时，各发射器独立挑槽，层与层可能对不上。
	public int useRandomSeedTableCount;
	public int randomSeedTable0;//TODO Make this into a fixed array of 8?
	public int randomSeedTable1;
	public int randomSeedTable2;
	public int randomSeedTable3;
	[RszVersion(EfxVersion.RE3, EndAt = nameof(tableSelectionGroup))]
	public int randomSeedTable4;
	[RszVersion(">", EfxVersion.RE3, EndAt = nameof(tableSelectionGroup))]
	public int randomSeedTable5;
	public int randomSeedTable6;
	public int randomSeedTable7;
	// 分组哈希键（-1 = 不分组），引擎把它加进挑槽用的哈希；同组的发射器挑到同一槽位。不是位掩码。
	public int tableSelectionGroup;//This value may be incorrect for older games, could be in a different spot
}

/// <summary>Layout from REasy (https://github.com/seifhassine/REasy, MIT): three tables of shader variant hashes
/// (default, stereo, stereo with FSR), 7 entries each up to DD2, 8 in MHWilds and 10 after it; DD2 and later put
/// the shader name hash and four group ids first.</summary>
[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.EffectShader, EfxVersion.SF6, EfxVersion.DD2)]
public partial class EFXAttributeEffectOptimizeShader : EFXAttribute
{
	public EFXAttributeEffectOptimizeShader() : base(EfxAttributeType.EffectShader) { }

	[RszVersion(EfxVersion.DD2, EndAt = nameof(GroupIds))]
	public uint ShaderNameHash;
	public ByteSet GroupIds;
	[RszFixedSizeArray(nameof(HashTableLength))] public uint[]? DefaultHashes;
	[RszFixedSizeArray(nameof(HashTableLength))] public uint[]? StereoHashes;
	[RszFixedSizeArray(nameof(HashTableLength))] public uint[]? StereoFsrHashes;

	[RszInlineWString(ByteSize = true)] public string? shaderPath;

	private int HashTableLength => Version > EfxVersion.MHWilds ? 10 : Version == EfxVersion.MHWilds ? 8 : 7;

    public override string ToString() => !string.IsNullOrEmpty(shaderPath) ? shaderPath : type.ToString();
}

// RE-MotionVfxStudio：RE7RT / RE4 布局。字段名取自 re4.exe 的 AttractorExpression 槽位；
// 块构建 0x3dc81c0、GPU 上传 0x3dc8690 原样拷贝这些值。GPU 每帧（billboardcompute UpdateAttractor）：
//   k = |目标 − 位置| > ReversalDistance ? 1 : −ReversalForceScale
//   v += normalize(目标 − 位置) · ForceScale · k · dt          大小恒定，与距离无关
//   v −= 0.5 · ForceResist · v² · min(dt, 1/60)                二次阻力
// ForceScale 为 0 时没有吸引。DD2 起在 AttractPosition 后插入局部偏移 vec3、在 ForceScale 后插入
// ForceScaleRandom 等随机量，并追加尾部字段（见 EFXAttributeAttractor）。
// 详见 RE-MotionVfxStudio 的 docs/development/RE4-EFX-GPU-BILLBOARD.zh-CN.md §4.2。
[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.Attractor, EfxVersion.RERT, EfxVersion.RE4)]
public partial class EFXAttributeAttractorRE4 : EFXAttribute, IBoneRelationAttribute
{
	public EFXAttributeAttractorRE4() : base(EfxAttributeType.Attractor) { }

	/// <summary>低 2 位为目标模式：2 = AttractPosition 是世界坐标点；0、1、3 = 发射器空间的偏移。位 2–4 在 CPU 路径上无作用。</summary>
	public uint Flags;
	/// <summary>吸引目标。模式 2 为世界坐标，其余模式为相对发射器的偏移。</summary>
	public Vector3 AttractPosition;
	/// <summary>吸引加速度。GPU 路径为 m/s²；CPU 路径的单位未读。</summary>
	public float ForceScale;
	/// <summary>进入 ReversalDistance 以内后，吸引反向为推出，推力 = ForceScale × 本值。官方文件几乎都是 1。</summary>
	public float ReversalForceScale;
	/// <summary>反向半径，米；0 = 不反向。</summary>
	public float ReversalDistance;
	/// <summary>与速度平方成正比的阻力系数。</summary>
	public float ForceResist;

	[RszInlineWString(ByteSize = true)] public string? boneName;

    public string? ParentBone { get; set; }

    public override string ToString() => !string.IsNullOrEmpty(boneName) ? boneName : type.ToString();
}

// DD2 及之后（含 MHWilds）。RE7RT / RE4 用 EFXAttributeAttractorRE4。
// 字段名取 REasy（resources/data/efx）的引擎名，字节布局与 RE4 相比是在每个量后面插入了随机量，
// 并在末尾追加了作用半径、衰减区、延迟和吸引形状。行为说明来自 MHWs-EFX-Editor 的实机测试，
// 与 RE4 exe 读出的公式（见 EFXAttributeAttractorRE4 的注释）一致。
// Flags（REasy）：位 0–1 attractPosType（0 Offset、1 Joint、2 World、3 SpawnPos），位 2 bindJoint，
// 位 3–4 attractShapeType，位 5 attractShapeInheritRotation。语料里的 8 / 24 / 26 是形状类型 1 / 3 / 3，
// 26 另带 World 模式。不开位 5 时形状不随角色旋转（实测看到始终正对相机的方框）。
[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.Attractor, EfxVersion.DD2)]
public partial class EFXAttributeAttractor : EFXAttribute, IBoneRelationAttribute
{
	public EFXAttributeAttractor() : base(EfxAttributeType.Attractor) { }

	public uint Flags;
	/// <summary>吸引目标点，attractPosType 为 World（2）时使用，是世界坐标。实测 0（Offset）和 3（SpawnPos）时改它没有效果；1（Joint）未测。</summary>
	public Vector3 AttractPosition;
	/// <summary>目标点的局部偏移，跟随发射器变换，恒生效，与 AttractPosition 叠加。</summary>
	public Vector3 AttractOffset;
	/// <summary>吸引加速度（RE4 exe：大小恒定，不随距离变化）。值越大，粒子绕目标往返越快。</summary>
	public float ForceScale;

	[RszVersion(EfxVersion.DD2, EndAt = nameof(ReversalForceScaleRandom))]
	/// <summary>ForceScale 的随机量，实测按 ForceScale ± 本值对称取值（正负效果相同）。</summary>
	public float ForceScaleRandom;
	/// <summary>进入 ReversalDistance 以内后吸引变为推出，推力 = ForceScale × 本值。语料多为 1。</summary>
	public float ReversalForceScale;
	/// <summary>ReversalForceScale 的随机量。语料 1104 / 1105 为 0。</summary>
	public float ReversalForceScaleRandom;

	[RszVersion(EfxVersion.MHWilds, EndAt = nameof(AttractShapeRotation))]
	/// <summary>反向半径（米），0 = 不反向。实测 0.5 时粒子显得变慢、1.0 时几乎停住，是粒子停在了这层壳附近。</summary>
	public float ReversalDistance;
	/// <summary>ReversalDistance 的随机量。</summary>
	public float ReversalDistanceRandom;
	/// <summary>阻力，与速度平方成正比、逐分量计算（RE4 exe）。实测会把粒子群从球壳压成正八面体再压成十字；负值时粒子沿坐标轴高速飞出。</summary>
	public float ForceResist;
	/// <summary>吸引的最大作用距离，超出不受力；-1 = 不限（语料 84%）。</summary>
	public float InfluenceRadius;
	/// <summary>衰减区半径：与目标点的距离在此以内时，按 AttenuationRate 逐帧乘速度。</summary>
	public float AttenuationRadius;
	/// <summary>衰减区内每帧的速度乘数：约 1 时无效果，小于 1 减速，大于 1 加速。</summary>
	public via.Range AttenuationRate;
	/// <summary>吸引开始前的延迟帧数。</summary>
	public via.Range DelayFrame;
	/// <summary>吸引形状的尺寸，形状类型见 Flags 位 3–4。</summary>
	public via.Range AttractShapeSizeX;
	public via.Range AttractShapeSizeY;
	public via.Range AttractShapeSizeZ;
	/// <summary>吸引形状的旋转（弧度），Y 分量绕全局 Y。</summary>
	public Vector3 AttractShapeRotation;

	[RszInlineWString(ByteSize = true)] public string? boneName;

    public string? ParentBone { get; set; }

    public override string ToString() => !string.IsNullOrEmpty(boneName) ? boneName : type.ToString();
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.AttractorClip, EfxVersion.RE8)]
public partial class EFXAttributeAttractorClip : EFXAttribute, IClipAttribute
{
    public EfxClipData Clip => clipData;
    public BitSet ClipBits => clipBits;

	public EFXAttributeAttractorClip() : base(EfxAttributeType.AttractorClip) { }

	[RszClassInstance] public BitSet clipBits = new BitSet(7);
	public uint UserData;
	[RszClassInstance] public EfxClipData clipData = new();
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.AttractorExpression, EfxVersion.RE4, EfxVersion.DD2)]
public partial class EFXAttributeAttractorExpression : EFXAttribute, IExpressionAttribute
{
	public EFXExpressionList? Expression { get => expressions; set => expressions = value; }
	public BitSet ExpressionBits => expressionBits;

	public EFXAttributeAttractorExpression() : base(EfxAttributeType.AttractorExpression) { }

	// re4.exe 槽位（A 类：引擎没有槽位名，按 applier 写回的宿主字段命名，bit i = 槽位 i）。运算 = op(文件原值, 表达式)，每帧重算；宿主模式 2 用 AttractPosition 槽，模式 0 用 AttractOffset 槽。
	[RszClassInstance] public BitSet expressionBits = new BitSet(11) { BitNames = [ nameof(AttractPositionX), nameof(AttractPositionY), nameof(AttractPositionZ), nameof(AttractOffsetX), nameof(AttractOffsetY), nameof(AttractOffsetZ), nameof(ForceScale), nameof(ReversalForceScale), nameof(ReversalDistance), nameof(ForceResist), nameof(InfluenceRadius) ] };
	public ExpressionAssignType AttractPositionX;
	public ExpressionAssignType AttractPositionY;
	public ExpressionAssignType AttractPositionZ;
	public ExpressionAssignType AttractOffsetX;
	public ExpressionAssignType AttractOffsetY;
	public ExpressionAssignType AttractOffsetZ;
	public ExpressionAssignType ForceScale;
	public ExpressionAssignType ReversalForceScale;
	public ExpressionAssignType ReversalDistance;
	public ExpressionAssignType ForceResist;

	[RszVersion(EfxVersion.MHWilds)]
	public ExpressionAssignType InfluenceRadius;
	[RszClassInstance, RszConstructorParams(nameof(Version))] public EFXExpressionList? expressions;
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.Blink, EfxVersion.RE4, EfxVersion.DD2)]
public partial class EFXAttributeBlink : EFXAttribute
{
	public EFXAttributeBlink() : base(EfxAttributeType.Blink) { }

	// 名字来自 re4.exe（vtable 7a16c68，加载器读 UniqueID + 0x28 字节，RE4 没有 Flags；逐粒子函数 3dc7a20）。
	// 两个通道都是三角波（0 → 宽度 → 0，永不为负），不是正弦。结果 = clamp(低频 + 高频, MinRate, MaxRate)，
	// 乘进粒子最终 alpha（与 Life 渐隐相乘，不逐帧累积）。初相位每粒子随机 [0,1) 周期。四个区间对都在出生时按
	// center + (2u-1)·spread 抽一次。
	[RszVersion(EfxVersion.DD2)]
	public uint Flags;
	public float MinRate;
	public float MaxRate;
	// 每秒周期数（按真实时间 dt 推进，没有 60fps 假设）。0 = 冻结在随机初相位（alpha 恒定，不是 0）。
	public CenterSpread LowFrequency;
	// 低频通道峰值幅度；0 关闭该通道。
	public CenterSpread LowFrequencyWidth;
	// 不是时间频率：每个低频周期里的波纹数（高频相位 = fract(HighFrequency · 低频相位)）。0 = 该通道恒为 0。
	public CenterSpread HighFrequency;
	// 高频通道峰值幅度。
	public CenterSpread HighFrequencyWidth;

}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.ColorGrading, EfxVersion.RE4, EfxVersion.DD2)]
public partial class EFXAttributeColorGrading : EFXAttribute
{
	public EFXAttributeColorGrading() : base(EfxAttributeType.ColorGrading) { }

	public via.Color HighBrightnessColor;
	public via.Color LowBrightnessColor;
	public float HighBrightnessIntensity;
	public float LowBrightnessIntensity;
	public float HighGradingBorder;
	public float LowGradingBorder;

}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.ContrastHighlighter, EfxVersion.RE4)]
public partial class EFXAttributeContrastHighlighter : EFXAttribute
{
	public EFXAttributeContrastHighlighter() : base(EfxAttributeType.ContrastHighlighter) { }

	public float Threshold;
	public float PeakMultiplier;
	public float EdgeLimiter;
	public float LuminanceScale;
	public uint HighlightColor;
	public float HighlightIntensity;
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.DrawOverlay, EfxVersion.DMC5, EfxVersion.RERT, EfxVersion.RE4, EfxVersion.MHWilds)]
public partial class EFXAttributeDrawOverlay : EFXAttribute
{
	public EFXAttributeDrawOverlay() : base(EfxAttributeType.DrawOverlay) { }

	public uint Segment;
	public uint Priority;
	public uint CameraID;

	[RszVersion(EfxVersion.MHWilds)]
	public int RenderTargetID;
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.EmitMask, EfxVersion.RE4)]
public partial class EFXAttributeEmitMask : EFXAttribute
{
	public EFXAttributeEmitMask() : base(EfxAttributeType.EmitMask) { }

	public uint MaskBit;
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.IgnorePlayerColor, EfxVersion.RE2, EfxVersion.DMC5, EfxVersion.RERT)]
public partial class EFXAttributeIgnorePlayerColor : EFXAttribute
{
	public EFXAttributeIgnorePlayerColor() : base(EfxAttributeType.IgnorePlayerColor) { }
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.LuminanceBleed, EfxVersion.RERT, EfxVersion.RE4)]
public partial class EFXAttributeLuminanceBleed : EFXAttribute
{
	public EFXAttributeLuminanceBleed() : base(EfxAttributeType.LuminanceBleed) { }

    public LuminanceBleedType Type;
	[RszVersion(EfxVersion.RE3)]
    public LuminanceBleedSamplingType SamplingType;
    public float Bleed;

    public float Slide;
    public float ColorScaler;
    public float ColorBias;
    public float TexelScaler;
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.Noise, EfxVersion.RE4, EfxVersion.DD2)]
public partial class EFXAttributeNoise : EFXAttribute
{
	public EFXAttributeNoise() : base(EfxAttributeType.Noise) { }

	// re4.exe 3dc7050（出生抽取、相位推进）与 3dc6d50（偏移）；MonsterHunterWilds.exe 同式。四个区间对的用法都是
	// center + spread·k，k ∈ [−1, 1) 每粒子出生时抽一次后固定（docs/development/RE4-EFX-RUNTIME.zh-CN.md §3.8）。
	// 每帧偏移 = 低频 + 高频两路正弦，加到粒子的独立偏移字段，位置本身不动。
	// 低频相位的速度，周 / 秒（按 dt 秒推进）。
	public CenterSpread LowFrequency;
	// 低频分量的幅度，米。
	public CenterSpread LowFrequencyWidth;
	// 高频相位的速度，周 / 秒。
	public CenterSpread HighFrequency;
	// 高频分量的幅度，米。
	public CenterSpread HighFrequencyWidth;

}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.NoiseExpression, EfxVersion.RE4)]
public partial class EFXAttributeNoiseExpression : EFXAttribute, IExpressionAttribute
{
	public EFXExpressionList? Expression { get => expressions; set => expressions = value; }
	public BitSet ExpressionBits => expressionBits;

	public EFXAttributeNoiseExpression() : base(EfxAttributeType.NoiseExpression) { }

	// re4.exe 槽位（A 类：引擎没有槽位名，按 applier 写回的宿主字段命名，bit i = 槽位 i）。运算 = op(文件原值, 表达式)，每帧重算；
	[RszClassInstance] public BitSet expressionBits = new BitSet(8) { BitNames = [ nameof(LowFrequency), nameof(LowFrequencyRange), nameof(LowFrequencyWidth), nameof(LowFrequencyWidthRange), nameof(HighFrequency), nameof(HighFrequencyRange), nameof(HighFrequencyWidth), nameof(HighFrequencyWidthRange) ] };
    public ExpressionAssignType LowFrequency;
    public ExpressionAssignType LowFrequencyRange;
    public ExpressionAssignType LowFrequencyWidth;
    public ExpressionAssignType LowFrequencyWidthRange;
    public ExpressionAssignType HighFrequency;
    public ExpressionAssignType HighFrequencyRange;
    public ExpressionAssignType HighFrequencyWidth;
    public ExpressionAssignType HighFrequencyWidthRange;
	[RszClassInstance, RszConstructorParams(nameof(Version))] public EFXExpressionList? expressions;
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.StretchBlur, EfxVersion.RE4)]
public partial class EFXAttributeStretchBlur : EFXAttribute, IBoneRelationAttribute
{
	public EFXAttributeStretchBlur() : base(EfxAttributeType.StretchBlur) { }

    public uint Flags;
    public uint TargetStencil;//<comment="Doesn't seem to work when this value isn't two">;
    public float StrengthBlur;
    public Vector2 ScreenFadeRange;

    public Vector2 SamplingSize;
    public float AlphaIntensity;
    public float AdjustRotationBySpeed;
    public Vector3 SamplingOffset;

    // RE-MotionVfxStudio：RE4 下 StretchBlur 也按出现顺序消费一个 BoneRelations 槽位。
    // 证据（EfxCorpusGate bonealign，RE4 3946 个文件）：不加时 27 个作用域数量对不上、110 处骨骼名不一致，加上后都是 0。
    // 不带 Rsz 标注，不参与读写，字节布局不变。
    public string? ParentBone { get; set; }
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.TexelChannelOperator, EfxVersion.RE4)]
public partial class EFXAttributeTexelChannelOperator : EFXAttribute
{
	public EFXAttributeTexelChannelOperator() : base(EfxAttributeType.TexelChannelOperator) { }

	public float HueShift;
	public float HueIntensity;
	public via.Color ShadeColor;
	public float ShadeAlphaBlendRate;
	public float Desaturate;
	public float AmbientColorIntensity;
	public float EmissiveRate;
	// 引擎名（re4.exe 与 MonsterHunterWilds.exe 的文本解析器）是 EmissionPower。
	public float EmissivePower;
	public float Opacity;
	public float HueIntensityCurve;
	public uint UseIntEnvelope;
	public via.RangeI Appear;
    public via.RangeI Keep;
    public via.RangeI Vanish;

}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.VanishArea3D, EfxVersion.RE4)]
public partial class EFXAttributeVanishArea3D : EFXAttribute, IBoneRelationAttribute
{
	public EFXAttributeVanishArea3D() : base(EfxAttributeType.VanishArea3D) { }

	public uint Flags;
    public Vector3 AreaPosition;
    // MHWilds：REasy 名 areaOffset（https://github.com/seifhassine/REasy，MIT）。
    [RszVersion(EfxVersion.MHWilds)]
    public Vector3 AreaOffset;
    public Vector3 AreaScale;
    public Vector3 AreaAngle;
	public via.Range VanishFrame;
	[RszInlineWString(ByteSize = true)] public string? JointName;

    public string? ParentBone { get; set; }

    public override string ToString() => !string.IsNullOrEmpty(JointName) ? JointName : type.ToString();
}
[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.VanishArea3DExpression, EfxVersion.RE4)]
public partial class EFXAttributeVanishArea3DExpression : EFXAttribute, IExpressionAttribute
{
	public EFXExpressionList? Expression { get => expressions; set => expressions = value; }
	public BitSet ExpressionBits => expressionBits;

	public EFXAttributeVanishArea3DExpression() : base(EfxAttributeType.VanishArea3DExpression) { }

	// re4.exe 槽位（A 类：引擎没有槽位名，按 applier 写回的宿主字段命名，bit i = 槽位 i）。运算 = op(文件原值, 表达式)，每帧重算；AreaAngle 按角度。
	[RszClassInstance] public BitSet expressionBits = new BitSet(14) { BitNames = [ nameof(AreaOffsetX), nameof(AreaOffsetY), nameof(AreaOffsetZ), nameof(AreaPosX), nameof(AreaPosY), nameof(AreaPosZ), nameof(AreaScaleX), nameof(AreaScaleY), nameof(AreaScaleZ), nameof(AreaAngleX), nameof(AreaAngleY), nameof(AreaAngleZ), nameof(VanishFrame), nameof(VanishFrameRange) ] };
	public ExpressionAssignType AreaOffsetX;
	public ExpressionAssignType AreaOffsetY;
	public ExpressionAssignType AreaOffsetZ;
	public ExpressionAssignType AreaPosX;
	public ExpressionAssignType AreaPosY;
	public ExpressionAssignType AreaPosZ;
	public ExpressionAssignType AreaScaleX;
	public ExpressionAssignType AreaScaleY;
	public ExpressionAssignType AreaScaleZ;
	public ExpressionAssignType AreaAngleX;
	public ExpressionAssignType AreaAngleY;
	public ExpressionAssignType AreaAngleZ;
	public ExpressionAssignType VanishFrame;
	public ExpressionAssignType VanishFrameRange;
	[RszClassInstance, RszConstructorParams(nameof(Version))] public EFXExpressionList? expressions;
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.TexelChannelOperatorClip, EfxVersion.RE4)]
public partial class EFXAttributeTexelChannelOperatorClip : EFXAttribute, IClipAttribute
{
    public EfxClipData Clip => clipData;
    public BitSet ClipBits => clipBits;

    public EFXAttributeTexelChannelOperatorClip() : base(EfxAttributeType.TexelChannelOperatorClip) { }

	[RszClassInstance] public BitSet clipBits = new BitSet(2);
    uint UserData;
	[RszClassInstance] public EfxClipData clipData = new();
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.RgbCommon, EfxVersion.RE4, EfxVersion.DD2, EfxVersion.MHWilds)]
public partial class EFXAttributeRgbCommon : EFXAttribute
{
	public EFXAttributeRgbCommon() : base(EfxAttributeType.RgbCommon) { }

	// re4.exe：vtable 7a1a7d8，加载器 3dec7d0 读 UniqueID + 0x68 字节；名字与引擎反射名一致。CPU 只跑生命包络、
	// 打包每粒子 12 字节 RgbItem；颜色计算在 primitivevfx 像素着色器（Polygon3DConstant.cbParamRgbItem3D）。
	// 贴图 G 通道 → GreenCh 层：M = pow(G·greenLife, GreenChCurve)，Ig = GreenChColor.a·M，
	//   颜色 = Ig·GreenChIntensity·lerp(色, 白, saturate(Ig·Intensity / GreenChSaturate)²)（越接近 Saturate 越白）。
	// 贴图 R 通道 → RedCh 层：颜色 = lerp(R, B, RedChAlphaToB)·RedChIntensity·RedChColor.rgb，覆盖 = lerp(A, B, RedChAlphaToB)·RedChColor.a。
	// 最终 alpha = saturate((Ig + 红层覆盖)·Alpha)。*Lighting：该层进"受光"累加（只在 Physical/EdgeBlend 混合下有区别）。
	// 无引擎名的位：bit0 / bit1 = 绿 / 红颜色在 Color 与 ColorRange 之间随机；bit2 = AlphaToB 只影响覆盖不影响颜色。
	public uint Flags;
	public via.Color GreenChColor;
	public via.Color GreenChColorRange;
	public float GreenChIntensity;
	public float GreenChSaturate;
	public float GreenChCurve;
	public via.Color RedChColor;
	public via.Color RedChColorRange;

	public float RedChIntensity;
	public float RedChAlphaToB;
	public float Alpha;

	// 三个通道的生命包络（官方数据全部未开）：*Frame 都是 min + rand % (extra+1) 帧。LifeType：1 = 只淡入然后保持，
	// 2 = 保持到粒子死亡；绿层乘 G 通道，红层的"生命"是让 RedChAlphaToB 在 1 和设定值之间变化（不改红层亮度）。
	// 注意：开启生命但三段都是 0 时第一帧就进入结束状态，该层直接没了。
	public bool UseGreenChLife;
    public MinExtraI GreenChAppearFrame;
    public MinExtraI GreenChKeepFrame;
    public MinExtraI GreenChVanishFrame;

    public bool GreenChLighting;
	public LifeType GreenChLifeType;

	public byte UseRedChLife;
    public MinExtraI RedChAppearFrame;
    public MinExtraI RedChKeepFrame;
    public MinExtraI RedChVanishFrame;

    public bool RedChLighting;
	public LifeType RedChLifeType;
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.RgbCommonExpression, EfxVersion.DD2)]
public partial class EFXAttributeRgbCommonExpression : EFXAttribute, IExpressionAttribute
{
    public EFXExpressionList? Expression { get => expressions; set => expressions = value; }
	public BitSet ExpressionBits => expressionBits;

	public EFXAttributeRgbCommonExpression() : base(EfxAttributeType.RgbCommonExpression) { }

	[RszClassInstance] public BitSet expressionBits = new BitSet(22) { BitNameDict = new() {
		[1] = "GreenChColor",
		[3] = "GreenChIntensity",
		[4] = "GreenChSaturate",
		[6] = "RedChColor",
		[8] = "RedChIntensity",
		[9] = "Alpha1",
		[10] = "Alpha2",
	} };
	public ExpressionAssignType GreenChColor;
	public ExpressionAssignType GreenChAlpha;
	public ExpressionAssignType GreenChIntensity;
	public ExpressionAssignType GreenChSaturate;
	public ExpressionAssignType GreenChCurve;
	public ExpressionAssignType RedChColor;
	public ExpressionAssignType RedChAlpha;
	public ExpressionAssignType RedChIntensity;
	public ExpressionAssignType RedChAlphaToB;
	public ExpressionAssignType Alpha;
	public ExpressionAssignType GreenChAppearFrameMin;
	public ExpressionAssignType GreenChAppearFrameMax;
	public ExpressionAssignType GreenChKeepFrameMin;
	public ExpressionAssignType GreenChKeepFrameMax;
	public ExpressionAssignType GreenChVanishFrameMin;
	public ExpressionAssignType GreenChVanishFrameMax;
	public ExpressionAssignType RedChAppearFrameMin;
	public ExpressionAssignType RedChAppearFrameMax;
	public ExpressionAssignType RedChKeepFrameMin;
	public ExpressionAssignType RedChKeepFrameMax;
	public ExpressionAssignType RedChVanishFrameMin;
	public ExpressionAssignType RedChVanishFrameMax;

	[RszClassInstance, RszConstructorParams(nameof(Version))] public EFXExpressionList? expressions;
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.RgbWater, EfxVersion.RE4, EfxVersion.DD2, EfxVersion.MHWilds)]
public partial class EFXAttributeRgbWater : EFXAttribute
{
	public EFXAttributeRgbWater() : base(EfxAttributeType.RgbWater) { }

    // re4.exe：vtable 7a1aee8，加载器 3deefd0 读 UniqueID + 0x6f 字节；名字与引擎反射名一致。公式在 primitivevfx 像素着色器：
    // 贴图 R = 高光遮罩，mix = lerp(G, B, GtoB·gtobLife) = 水面层遮罩（0 取 G，1 取 B）。
    // rgb = (SpecularColor·R·SpecularIntensity + SheetColor·mix·SheetIntensity)/255（加法，不乘生命）；
    // alpha = saturate(A·Alpha·(SheetColor.a·sheetLife·mix + SpecularColor.a·specLife·R)/255)。总是受光，没有 Lighting 开关。
    public via.Color SpecularColor;
    public float SpecularIntensity;
    // MHWilds：REasy 名 specularCurve（https://github.com/seifhassine/REasy，MIT）。
    [RszVersion(EfxVersion.MHWilds)]
    public float SpecularCurve;

	public via.Color SheetColor;
	public float SheetIntensity;
	public float GtoB;
	public float Alpha;

	public bool UseSpecularLife;
	public MinExtraI SpecularAppearFrame;
    public MinExtraI SpecularKeepFrame;
    public MinExtraI SpecularVanishFrame;

    public LifeType SpecularLifeType;

    public byte UseSheetLife;
    public MinExtraI SheetAppearFrame;
    public MinExtraI SheetKeepFrame;
    public MinExtraI SheetVanishFrame;
    public LifeType SheetLifeType;

	public byte UseGtoBLife;
    public MinExtraI GtoBAppearFrame;
    public MinExtraI GtoBKeepFrame;
    public MinExtraI GtoBVanishFrame;
    public LifeType GtoBLifeType;
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.RgbWaterExpression, EfxVersion.MHWilds)]
public partial class EFXAttributeRgbWaterExpression : EFXAttribute, IExpressionAttribute
{
    public EFXExpressionList? Expression { get => expressions; set => expressions = value; }
	public BitSet ExpressionBits => expressionBits;

	public EFXAttributeRgbWaterExpression() : base(EfxAttributeType.RgbWaterExpression) { }

	[RszClassInstance] public BitSet expressionBits = new BitSet(13) { BitNameDict = new() {
		[1] = "GreenChColor",
		[3] = "GreenChIntensity",
		[4] = "GreenChSaturate",
		[6] = "RedChColor",
		[8] = "RedChIntensity",
		[9] = "Alpha1",
		[10] = "Alpha2",
	} };
	public ExpressionAssignType SpecularColor;
	public ExpressionAssignType SpecularAlpha;
	public ExpressionAssignType SpecularIntensity;
	public ExpressionAssignType SpecularCurve;
	public ExpressionAssignType SheetColor;
	public ExpressionAssignType SheetAlpha;
	public ExpressionAssignType SheetIntensity;
	public ExpressionAssignType GtoB;
	public ExpressionAssignType Alpha;
	public ExpressionAssignType SpecularAppearFrameMin;
	public ExpressionAssignType SpecularAppearFrameMax;
	public ExpressionAssignType SpecularKeepFrameMin;
	public ExpressionAssignType SpecularKeepFrameMax;
	public ExpressionAssignType SpecularVanishFrameMin;
	public ExpressionAssignType SpecularVanishFrameMax;
	public ExpressionAssignType SheetAppearFrameMin;
	public ExpressionAssignType SheetAppearFrameMax;
	public ExpressionAssignType SheetKeepFrameMin;
	public ExpressionAssignType SheetKeepFrameMax;
	public ExpressionAssignType SheetVanishFrameMin;
	public ExpressionAssignType SheetVanishFrameMax;
	public ExpressionAssignType GtoBAppearFrameMin;
	public ExpressionAssignType GtoBAppearFrameMax;
	public ExpressionAssignType GtoBKeepFrameMin;
	public ExpressionAssignType GtoBKeepFrameMax;
	public ExpressionAssignType GtoBVanishFrameMin;
	public ExpressionAssignType GtoBVanishFrameMax;

	[RszClassInstance, RszConstructorParams(nameof(Version))] public EFXExpressionList? expressions;
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.FlowMap, EfxVersion.MHWilds)]
public partial class EFXAttributeFlowMap : EFXAttribute
{
	public EFXAttributeFlowMap() : base(EfxAttributeType.FlowMap) { }

	public via.Range Strength;
	public via.Range StrengthCoef;
    public via.Range Speed;
    public via.Range SpeedCoef;

    [RszInlineWString(ByteSize = true)] public string? flowmapMaskPath;

    public override string ToString() => !string.IsNullOrEmpty(flowmapMaskPath) ? flowmapMaskPath : type.ToString();
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.AssignCSV, EfxVersion.RE4)]
public partial class EFXAttributeAssignCSV : EFXAttribute
{
	public EFXAttributeAssignCSV() : base(EfxAttributeType.AssignCSV) { }

    public bool RandomizeIndexOrder;
    public bool UseTableRange;
    public via.RangeI TableRange;
    [RszInlineWString(ByteSize = true)] public string? efcsvPostionListPath;
    [RszInlineWString(ByteSize = true)] public string? efcsvRotationListPath;
    [RszInlineWString(ByteSize = true)] public string? efcsvVelocityListPath;
    [RszInlineWString(ByteSize = true)] public string? efcsvColorListPath;

    public override string ToString() => !string.IsNullOrEmpty(efcsvPostionListPath) ? efcsvPostionListPath : type.ToString();
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.DestinationCSV, EfxVersion.DD2)]
public partial class EFXAttributeDestinationCSV : EFXAttribute
{
	public EFXAttributeDestinationCSV() : base(EfxAttributeType.DestinationCSV) { }

	public uint Data;
	public int TableRangeS;
	public int TableRangeR;
	public int InterpolateFrameS;
	public int InterpolateFrameR;
	public int InterpolateDelayFrameS;
	public int InterpolateDelayFrameR;
	[RszInlineWString(ByteSize = true)] public string? efcsvPath;
	[RszInlineWString(ByteSize = true)] public string? unknPath2;
	[RszInlineWString(ByteSize = true)] public string? unknPath3;
	[RszInlineWString(ByteSize = true)] public string? unknPath4;

    public override string ToString() => !string.IsNullOrEmpty(efcsvPath) ? efcsvPath : type.ToString();
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.TerrainSnap, EfxVersion.DD2, EfxVersion.MHWilds)]
public partial class EFXAttributeTerrainSnap : EFXAttribute
{
	public EFXAttributeTerrainSnap() : base(EfxAttributeType.TerrainSnap) { }

	public TerrainSnapType SnapType;
	public bool InitSnap;
	public via.Range HorizontalBounceRate;
    public via.Range VerticalBounceRate;
    public via.Range Offset;
    public bool IgnoreScale;
    public bool FinishParticleAngleApplyEmitterAngle;
    public float FinishParticleAngleMaxRad;
	public float FinishParticleAngleMinRad;
    public via.Range FinishParticleAngleFrame;
    public float KillParticleHeight;
	[RszVersionExact(EfxVersion.MHWilds)]
	public byte KillOnSnapFailure;
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.Trigger, EfxVersion.DD2)]
public partial class EFXAttributeTrigger : EFXAttribute
{
	public EFXAttributeTrigger() : base(EfxAttributeType.Trigger) { }

	public uint Flags;
	public uint MaxTriggerNum;
	public float SpeedThreshold;
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.DrawSubscene, EfxVersion.MHWilds)]
public partial class EFXAttributeDrawSubscene : EFXAttribute
{
	public EFXAttributeDrawSubscene() : base(EfxAttributeType.DrawSubscene) { }
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.IgnoreSettings, EfxVersion.MHWilds)]
public partial class EFXAttributeIgnoreSettings : EFXAttribute
{
	public EFXAttributeIgnoreSettings() : base(EfxAttributeType.IgnoreSettings) { }

	public uint Flags;
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.RepeatArea, EfxVersion.MHWilds)]
public partial class EFXAttributeRepeatArea : EFXAttribute
{
	public EFXAttributeRepeatArea() : base(EfxAttributeType.RepeatArea) { }

	// 名字取自 MonsterHunterWilds.exe 文本解析器（vtable e106ba0）。
	public uint Pack;
	public Vector3 Size;
	public float FadeoutStart;
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.Listener, EfxVersion.MHWilds)]
public partial class EFXAttributeListener : EFXAttribute
{
	public EFXAttributeListener() : base(EfxAttributeType.Listener) { }

	public uint Flags;
	public int EmitterIndex;
}

[RszGenerate, RszAutoReadWrite, RszVersionedObject(typeof(EfxVersion)), EfxStruct(EfxAttributeType.Layout, EfxVersion.MHWilds)]
public partial class EFXAttributeLayout : EFXAttribute
{
	public EFXAttributeLayout() : base(EfxAttributeType.Layout) { }

	public uint Flags;
	public uint ParticleLength;
	public int RibbonControlPointMaxNum;

	// note: not 100% on the flag bits but most Wilds files seem to work with this
	[RszConditional("((Flags & (8 | 4 | 16)) != 0)", EndAt = nameof(layoutDataFloats))]
	[RszInlineWString(ByteSize = true)]
	public string? layoutName;
	[RszFixedSizeArray]
	public byte[]? layoutDataFloats;
}
