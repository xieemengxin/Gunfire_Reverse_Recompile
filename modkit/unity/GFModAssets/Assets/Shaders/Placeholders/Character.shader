// 由 gfassets.shaderinfo placeholder 按游戏资源包里的同名 shader 生成（属性表照抄）：只用来在作者工程里建材质，
// 打包时进单独的包并丢弃，游戏加载时按名字换回真 shader。不要手改，重新生成：
//   python3 -m gfassets.shaderinfo placeholder "Lightweight Render Pipeline/M1/Character" -o <本文件>
Shader "Lightweight Render Pipeline/M1/Character"
{
    Properties
    {
        [HideInInspector] _WorkflowMode ("WorkflowMode", Float) = 1
        _RenderQueueOffset ("RenderQueueOffset", Float) = 0
        _Color ("Color", Color) = (1,1,1,1)
        _MainTex ("Albedo", 2D) = "white" {}
        _OverlayColor ("OverlayColor", Color) = (0,0,0,0)
        _Cutoff ("Alpha Cutoff", Range(0, 1)) = 0.5
        [Toggle] _DitherClip ("Dither Clip", Float) = 0
        _DitherScale ("Dither Scale", Range(0, 1)) = 0
        _Glossiness ("Smoothness", Range(0, 1)) = 0.5
        _GlossMapScale ("Smoothness Scale", Range(0, 1)) = 1
        _SmoothnessTextureChannel ("Smoothness texture channel", Float) = 0
        [Gamma] _Metallic ("Metallic", Range(0, 1)) = 0
        _MetallicGlossMap ("Metallic", 2D) = "white" {}
        _SpecColor ("Specular", Color) = (0.2,0.2,0.2,1)
        _SpecGlossMap ("Specular", 2D) = "white" {}
        [ToggleOff] _SpecularHighlights ("Specular Highlights", Float) = 1
        [ToggleOff] _GlossyReflections ("Glossy Reflections", Float) = 1
        _ReflectionRatio ("Reflection Ratio", Float) = 1
        _MainLightIntensity ("MainLight Intensity", Float) = 1
        _AdditionLightIntensity ("AdditionLight Intensity", Float) = 1
        _OcclusionStrength ("Strength", Range(0, 1)) = 1
        _OcclusionMap ("Occlusion", 2D) = "white" {}
        _EmissionColor ("Color", Color) = (0,0,0,1)
        _EmissionMap ("Emission", 2D) = "white" {}
        _FogFactor ("FogFactor", Range(0, 1)) = 1
        [HideInInspector] _Surface ("__surface", Float) = 0
        [HideInInspector] _Blend ("__blend", Float) = 0
        [HideInInspector] _AlphaClip ("__clip", Float) = 0
        [HideInInspector] _SrcBlend ("__src", Float) = 1
        [HideInInspector] _DstBlend ("__dst", Float) = 0
        [HideInInspector] _ZWrite ("__zw", Float) = 1
        [HideInInspector] _Cull ("__cull", Float) = 2
        [HideInInspector] _StencilZfail ("__stencilzfail", Float) = 0
        _ReceiveShadows ("Receive Shadows", Float) = 1
        [Toggle(ENABLE_OUTLINE)] _ENABLE_OUTLINE ("Outline", Float) = 1
        [HDR] _OutlineColor ("OutlineColor", Color) = (0,0,0,1)
        _OutlineWidth ("OutlineWidth", Range(0, 1)) = 0.015
        _OutLineRef ("OutLineRef(1~255)", Float) = 65
        _HideOutLineRef ("HideOutLineRef(1~255)", Float) = 65
        _OutLineReadMask ("OutLineReadMask(1~255)", Float) = 127
        _OutLineWriteMask ("OutLineWriteMask(1~255)", Float) = 127
        _HideOutLineComp ("HideOutLineComp", Float) = 6
        _InfluenceByViewDis ("_InfluenceByViewDis", Float) = 0
        [Toggle(ENABLE_HIDE_OUTLINE)] _ENABLE_HIDE_OUTLINE ("HideOutline", Float) = 0
        [HDR] _HideOutlineColor ("HideOutlineColor", Color) = (1,0,0,1)
        [Toggle(ENABLE_DISSOLVE)] _ENABLE_DISSOLVE ("Dissovle", Float) = 0
        [Toggle(ENABLE_DIR_DISSOLVE)] _EnableDirectionalDissolve ("DirectionalDissolve", Float) = 0
        _DissolveNoise ("Dissolve Noise", 2D) = "white" {}
        [HDR] _DissolveEdgeAlbedo ("Dissolve Edge Albedo", Color) = (1,1,1,1)
        _DissolveEdgeWidth ("Dissolve Edge Width", Range(0, 0.5)) = 0.1
        [NoScaleOffset] _DissolveEdgeTex ("Dissolve Edge Tex", 2D) = "black" {}
        _DissolveAmount ("Dissolve Amount", Range(0, 1)) = 0.3
        _DissolveStart ("Dissolve Start", Vector) = (1,0,0,1)
        _DissolveEnd ("Dissolve End", Vector) = (0,0,0,1)
        _DissolveBand ("Dissolve Band", Float) = 0.3
        [Toggle(ENABLE_DIR_CHANGE)] _DirChange ("DirChange", Float) = 0
        [NoScaleOffset] _DirChangeTex ("DirChangeTex", 2D) = "white" {}
        _DirChangeColor ("DirChangeColor", Color) = (1,1,1,1)
        [ToggleOff] _EnableShield ("EnableShield", Float) = 0
        [HDR] _EdgeColor ("Edge Color", Color) = (0,1.2,6,0)
        _EdgeRatio ("Edge Ratio", Float) = 2
        _FresnelAniDir ("Shield Dir", Vector) = (0,0.2,0,1)
        _FresnelAniTex ("Shield Tex", 2D) = "white" {}
        _FresnelAniRatio ("Shield Ani Ratio", Range(0, 1)) = 1
        [Toggle(ENABLE_SMOOTH_FRESNEL)] _EnableSmoothFresnel ("EnableSmoothFresnel", Float) = 0
        _FresnelMap1 ("FresnelMap1", 2D) = "black" {}
        _FresnelScale1 ("FresnelScale1", Float) = 1
        _FresnelMap2 ("FresnelMap2", 2D) = "black" {}
        _FresnelScale2 ("FresnelScale2", Float) = 1
        _FresnelDissolveNoise ("FresnelDissolveNoise", 2D) = "white" {}
        _Frozen ("Frozen", Float) = 0
        [Toggle(ENABLE_FRESNEL_ANIMATION)] _EnableFresnelAnimation ("EnableFresnelAnimation", Float) = 0
        _FresnelAnimationTex ("FresnelAnimationTex", 2D) = "white" {}
        _FresnelAnimationDir ("FresnelAnimationDir", Vector) = (0,0,0,0)
        _FresnelAnimationColor ("FresnelAnimationColor", Color) = (1,1,1,1)
        [Toggle(ENABLE_UV_ANIMATION)] _ENABLE_UV_ANIMATION ("EnableUVAnimation", Float) = 0
        _AnimationDir ("AnimationDir", Vector) = (0,0,0,0)
        _AnimationMask ("AnimationMask", 2D) = "black" {}
        _AnimationTex ("AnimationTex", 2D) = "white" {}
        _AnimationTex2 ("AnimationTex2", 2D) = "white" {}
        _AnimationRatio ("AnimationRatio", Float) = 1
        _AnimationColor ("AnimationColor", Color) = (1,1,1,1)
        [ToggleOff] _Use2UV ("Use 2UV", Float) = 0
        [Enum(Addtive, 0, AlphaBlend, 1)] _AnimationBlendFunc ("AnimationBlendFunc", Float) = 0
        [Enum(On,4, Off,8)] _ZTest ("ZTest", Float) = 4
    }
    SubShader
    {
        Tags { "RenderType"="Opaque" }
        Pass
        {
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #include "UnityCG.cginc"
            sampler2D _MainTex; float4 _MainTex_ST; fixed4 _Color;
            struct v2f { float4 pos : SV_POSITION; float2 uv : TEXCOORD0; };
            v2f vert (appdata_base v) { v2f o; o.pos = UnityObjectToClipPos(v.vertex); o.uv = TRANSFORM_TEX(v.texcoord, _MainTex); return o; }
            fixed4 frag (v2f i) : SV_Target { return tex2D(_MainTex, i.uv) * _Color; }
            ENDCG
        }
    }
}
