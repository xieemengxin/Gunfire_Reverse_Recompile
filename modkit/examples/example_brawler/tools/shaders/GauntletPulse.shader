// 拳师拳套的发光条脉动（原创示例：mod 自带 shader 的注册流程，见 modkit/docs/hero_from_scratch.md 第 7 节）。
//
// 在游戏角色 shader 的接口之上（modkit/docs/character_shader_interface.md）：属性表照抄 Lightweight Render Pipeline/M1/Character，
// 游戏角色特效会写的参数 / 关键字都在、按同样的意思用上，于是受击边缘光、元素状态、溶解、半透明、描边照常生效；
// 自己多出的只有 _PulseSpeed / _PulseMin / _PulseMax：自发光（_EmissionMap × _EmissionColor）按时间在两档亮度之间脉动。
//
// 写法要点（与游戏的渲染管线配套，gfmod build 的匹配检查会查）：
//   - 不 include 任何渲染管线包（工程里没有，游戏的 LWRP 是改过的 4.x）；只用游戏管线每帧设的全局量
//     （_MainLightPosition / _MainLightColor、unity_SH*、unity_Fog*，以及 UnityCG 里的矩阵与 _Time）；
//   - 画角色本身的 pass 的 LightMode 是 LightweightForward；描边 pass 是 OutLine，被遮挡时的轮廓是 HideOutLine；
//   - Blend / ZWrite / ZTest / Cull / Stencil 绑在与游戏同名的属性上（半透明、描边靠改这些属性）；
//   - 特效的开关关键字用 multi_compile（shader_feature 没有材质用到的变体在打包时会被剥掉，游戏运行时再开就没有变体可用）；
//   - 没有 ShadowCaster pass：第一人称手臂本来就不投影（匹配检查对它只给提示）。
Shader "GFMod/example_brawler/GauntletPulse"
{
    Properties
    {
        // ---- 照抄 Lightweight Render Pipeline/M1/Character 的属性表（名字、类型、缺省值一致）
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
        _ReflectionRatio ("ReflectionRatio", Float) = 1
        _MainLightIntensity ("MainLightIntensity", Float) = 1
        _AdditionLightIntensity ("AdditionLightIntensity", Float) = 1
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
        [Toggle(ENABLE_OUTLINE)] _ENABLE_OUTLINE ("Enable Outline", Float) = 1
        [HDR] _OutlineColor ("OutlineColor", Color) = (0,0,0,1)
        _OutlineWidth ("OutlineWidth", Range(0, 1)) = 0.015
        _OutLineRef ("OutLineRef", Float) = 65
        _HideOutLineRef ("HideOutLineRef", Float) = 65
        _OutLineReadMask ("OutLineReadMask", Float) = 127
        _OutLineWriteMask ("OutLineWriteMask", Float) = 127
        _HideOutLineComp ("HideOutLineComp", Float) = 6
        _InfluenceByViewDis ("InfluenceByViewDis", Float) = 0
        [Toggle(ENABLE_HIDE_OUTLINE)] _ENABLE_HIDE_OUTLINE ("Enable Hide Outline", Float) = 0
        [HDR] _HideOutlineColor ("HideOutlineColor", Color) = (1,0,0,1)
        [Toggle(ENABLE_DISSOLVE)] _ENABLE_DISSOLVE ("Enable Dissolve", Float) = 0
        [Toggle(ENABLE_DIR_DISSOLVE)] _EnableDirectionalDissolve ("Directional Dissolve", Float) = 0
        _DissolveNoise ("DissolveNoise", 2D) = "white" {}
        [HDR] _DissolveEdgeAlbedo ("DissolveEdgeAlbedo", Color) = (1,1,1,1)
        _DissolveEdgeWidth ("DissolveEdgeWidth", Range(0, 0.5)) = 0.1
        [NoScaleOffset] _DissolveEdgeTex ("DissolveEdgeTex", 2D) = "black" {}
        _DissolveAmount ("DissolveAmount", Range(0, 1)) = 0.3
        _DissolveStart ("DissolveStart", Vector) = (1,0,0,1)
        _DissolveEnd ("DissolveEnd", Vector) = (0,0,0,1)
        _DissolveBand ("DissolveBand", Float) = 0.3
        [Toggle(ENABLE_DIR_CHANGE)] _DirChange ("DirChange", Float) = 0
        [NoScaleOffset] _DirChangeTex ("DirChangeTex", 2D) = "white" {}
        _DirChangeColor ("DirChangeColor", Color) = (1,1,1,1)
        [ToggleOff] _EnableShield ("EnableShield", Float) = 0
        [HDR] _EdgeColor ("EdgeColor", Color) = (0,1.2,6,0)
        _EdgeRatio ("EdgeRatio", Float) = 2
        _FresnelAniDir ("FresnelAniDir", Vector) = (0,0.2,0,1)
        _FresnelAniTex ("FresnelAniTex", 2D) = "white" {}
        _FresnelAniRatio ("FresnelAniRatio", Range(0, 1)) = 1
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
        [Toggle(ENABLE_UV_ANIMATION)] _ENABLE_UV_ANIMATION ("Enable UV Animation", Float) = 0
        _AnimationDir ("AnimationDir", Vector) = (0,0,0,0)
        _AnimationMask ("AnimationMask", 2D) = "black" {}
        _AnimationTex ("AnimationTex", 2D) = "white" {}
        _AnimationTex2 ("AnimationTex2", 2D) = "white" {}
        _AnimationRatio ("AnimationRatio", Float) = 1
        _AnimationColor ("AnimationColor", Color) = (1,1,1,1)
        [ToggleOff] _Use2UV ("Use2UV", Float) = 0
        [Enum(Addtive, 0, AlphaBlend, 1)] _AnimationBlendFunc ("AnimationBlendFunc", Float) = 0
        [Enum(On,4, Off,8)] _ZTest ("ZTest", Float) = 4

        // ---- 本 shader 自己的：自发光脉动
        _PulseSpeed ("Pulse Speed (cycles/s)", Float) = 2.2
        _PulseMin ("Pulse Min", Float) = 0.35
        _PulseMax ("Pulse Max", Float) = 2.2
    }

    CGINCLUDE
    #include "UnityCG.cginc"

    // 游戏渲染管线（LWRP）每帧设的全局量
    float4 _MainLightPosition;
    half4 _MainLightColor;

    sampler2D _MainTex; float4 _MainTex_ST;
    sampler2D _EmissionMap;
    sampler2D _DissolveNoise; float4 _DissolveNoise_ST;
    sampler2D _DissolveEdgeTex;
    sampler2D _DirChangeTex;
    sampler2D _FresnelAniTex; float4 _FresnelAniTex_ST;
    sampler2D _FresnelMap1; sampler2D _FresnelMap2;
    sampler2D _FresnelDissolveNoise;
    sampler2D _FresnelAnimationTex; float4 _FresnelAnimationTex_ST;
    sampler2D _AnimationMask; float4 _AnimationMask_ST;
    sampler2D _AnimationTex; float4 _AnimationTex_ST;
    sampler2D _AnimationTex2; float4 _AnimationTex2_ST;

    half4 _Color, _OverlayColor, _EmissionColor, _OutlineColor, _HideOutlineColor, _DissolveEdgeAlbedo, _DirChangeColor;
    half4 _EdgeColor, _FresnelAnimationColor, _AnimationColor;
    float4 _FresnelAniDir, _FresnelAnimationDir, _AnimationDir, _DissolveStart, _DissolveEnd;
    half _Cutoff, _MainLightIntensity, _OutlineWidth, _InfluenceByViewDis, _DissolveEdgeWidth, _DissolveAmount, _DissolveBand;
    half _EnableShield, _EdgeRatio, _FresnelAniRatio, _FresnelScale1, _FresnelScale2, _Frozen, _AnimationRatio, _AnimationBlendFunc;
    half _FogFactor, _Use2UV, _PulseSpeed, _PulseMin, _PulseMax;

    // 溶解的裁剪量（> 0 保留）：噪声 - _DissolveAmount；方向溶解时按物体空间里 _DissolveStart -> _DissolveEnd 的位置混进去。
    // 角色本身、描边、深度三个 pass 用同一个式子（游戏的 M1/Character 也是三个 pass 都编了溶解关键字），溶掉的部分描边一起没
    half DissolveValue(float2 uv, float3 opos)
    {
        half noise = tex2D(_DissolveNoise, TRANSFORM_TEX(uv, _DissolveNoise)).r;
        #if ENABLE_DIR_DISSOLVE
        float3 dir = _DissolveEnd.xyz - _DissolveStart.xyz;
        half t = saturate(dot(opos - _DissolveStart.xyz, dir) / max(dot(dir, dir), 1e-4));
        noise = lerp(noise, t, saturate(_DissolveBand));
        #endif
        return noise - _DissolveAmount;
    }
    ENDCG

    SubShader
    {
        Tags { "RenderType"="Opaque" "RenderPipeline"="LightweightPipeline" "Queue"="Geometry+1" "IgnoreProjector"="True" }

        // 角色本身：写模板值 _OutLineRef，描边 pass 只画在模板值不同的地方（角色外沿）
        Pass
        {
            Name "ForwardLit"
            Tags { "LightMode"="LightweightForward" }
            Blend [_SrcBlend] [_DstBlend]
            ZWrite [_ZWrite]
            ZTest [_ZTest]
            Cull [_Cull]
            Stencil
            {
                Ref [_OutLineRef]
                ReadMask [_OutLineReadMask]
                WriteMask [_OutLineWriteMask]
                Comp Always
                Pass Replace
                ZFail [_StencilZfail]
            }

            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma target 3.0
            #pragma multi_compile __ ENABLE_DISSOLVE
            #pragma multi_compile __ ENABLE_DIR_DISSOLVE
            #pragma multi_compile __ ENABLE_DIR_CHANGE
            #pragma multi_compile __ ENABLE_SMOOTH_FRESNEL
            #pragma multi_compile __ ENABLE_FRESNEL_ANIMATION
            #pragma multi_compile __ ENABLE_UV_ANIMATION
            #pragma multi_compile __ FOG_LINEAR

            struct a2v { float4 vertex : POSITION; float3 normal : NORMAL; float2 uv : TEXCOORD0; float2 uv2 : TEXCOORD1; };
            struct v2f
            {
                float4 pos : SV_POSITION;
                float2 uv : TEXCOORD0;
                float3 wpos : TEXCOORD1;
                float3 wnormal : TEXCOORD2;
                float3 opos : TEXCOORD3;
                float2 uv2 : TEXCOORD4;
                float fog : TEXCOORD5;
            };

            v2f vert (a2v v)
            {
                v2f o;
                o.pos = UnityObjectToClipPos(v.vertex);
                o.uv = TRANSFORM_TEX(v.uv, _MainTex);
                o.uv2 = v.uv2;
                o.wpos = mul(unity_ObjectToWorld, v.vertex).xyz;
                o.wnormal = UnityObjectToWorldNormal(v.normal);
                o.opos = v.vertex.xyz;
                #if FOG_LINEAR
                o.fog = saturate(o.pos.z * unity_FogParams.z + unity_FogParams.w);
                #else
                o.fog = 1;
                #endif
                return o;
            }

            half4 frag (v2f i) : SV_Target
            {
                half4 albedo = tex2D(_MainTex, i.uv) * _Color;
                float3 n = normalize(i.wnormal);
                float3 v = normalize(_WorldSpaceCameraPos - i.wpos);
                half ndv = saturate(dot(n, v));
                half rim = 1 - ndv;

                // 光照：主光（游戏管线的 _MainLightPosition 是方向光的方向）+ 球谐环境光
                half ndl = saturate(dot(n, normalize(_MainLightPosition.xyz)));
                half3 col = albedo.rgb * (ShadeSH9(float4(n, 1)) + _MainLightColor.rgb * ndl * _MainLightIntensity);

                // 自发光脉动（本 shader 自己的）
                half pulse = lerp(_PulseMin, _PulseMax, 0.5 + 0.5 * sin(_Time.y * _PulseSpeed * 6.2831853));
                col += tex2D(_EmissionMap, i.uv).rgb * _EmissionColor.rgb * pulse;

                // 边缘光（技能边缘光 / 护盾 / 渐隐渐现都走它）：_EnableShield 开关，_EdgeColor × 边缘项（_EdgeRatio 越大越贴边），
                // _FresnelAniRatio 控制叠多少流光贴图 _FresnelAniTex（沿 _FresnelAniDir 流动）
                half edge = _EnableShield * pow(rim, max(_EdgeRatio, 0.01));
                half flow = tex2D(_FresnelAniTex, TRANSFORM_TEX(i.uv, _FresnelAniTex) + _FresnelAniDir.xy * _Time.y).r;
                col += _EdgeColor.rgb * edge * lerp(1, flow, saturate(_FresnelAniRatio));

                // 元素状态的菲涅尔贴图（灼烧 / 感电 / 腐蚀等，状态贴图在 _FresnelMap1 / 2）
                // _Frozen 在 0..1 之间时是状态出现 / 消失的过渡（按 _FresnelDissolveNoise 溶入溶出），0 与 1 都是完整显示
                #if ENABLE_SMOOTH_FRESNEL
                half fn = tex2D(_FresnelDissolveNoise, i.uv).r;
                half fade = (_Frozen > 0.001 && _Frozen < 0.999) ? step(fn, _Frozen) : 1;
                col += tex2D(_FresnelMap1, float2(rim, 0.5)).rgb * _FresnelScale1 * rim * fade;
                col += tex2D(_FresnelMap2, float2(rim, 0.5)).rgb * _FresnelScale2 * rim * fade;
                #endif

                #if ENABLE_FRESNEL_ANIMATION
                half fa = tex2D(_FresnelAnimationTex, TRANSFORM_TEX(i.uv, _FresnelAnimationTex) + _FresnelAnimationDir.xy * _Time.y).r;
                col += _FresnelAnimationColor.rgb * fa * rim;
                #endif

                #if ENABLE_UV_ANIMATION
                float2 auv = (_Use2UV > 0.5 ? i.uv2 : i.uv);
                half4 at = tex2D(_AnimationTex, TRANSFORM_TEX(auv, _AnimationTex) + _AnimationDir.xy * _Time.y)
                         * tex2D(_AnimationTex2, TRANSFORM_TEX(auv, _AnimationTex2) + _AnimationDir.zw * _Time.y);
                half am = tex2D(_AnimationMask, TRANSFORM_TEX(auv, _AnimationMask)).r * _AnimationRatio;
                col = _AnimationBlendFunc > 0.5 ? lerp(col, at.rgb * _AnimationColor.rgb, at.a * am) : col + at.rgb * _AnimationColor.rgb * am;
                #endif

                #if ENABLE_DIR_CHANGE
                half dc = tex2D(_DirChangeTex, i.uv).r;
                col = lerp(col, _DirChangeColor.rgb * albedo.rgb, dc * _DirChangeColor.a);
                #endif

                // 叠加色：按 _OverlayColor.a 混合（缺省 a = 0，不起作用）
                col = lerp(col, _OverlayColor.rgb, saturate(_OverlayColor.a));

                // 溶解：噪声低于 _DissolveAmount 的地方裁掉，边缘一圈发光
                #if ENABLE_DISSOLVE
                half d = DissolveValue(i.uv, i.opos);
                clip(d);
                half e = 1 - saturate(d / max(_DissolveEdgeWidth, 1e-3));
                col = lerp(col, _DissolveEdgeAlbedo.rgb + tex2D(_DissolveEdgeTex, float2(e, 0.5)).rgb, e);
                #endif

                col = lerp(unity_FogColor.rgb, col, lerp(1, i.fog, _FogFactor));
                // 半透明时（_SrcBlend / _DstBlend 被改成 SrcAlpha / OneMinusSrcAlpha）用 _Color.a；渐隐时 _EdgeColor.a 升起，边缘光留住轮廓
                return half4(col, max(albedo.a, saturate(edge * _EdgeColor.a)));
            }
            ENDCG
        }

        // 描边：沿法线外扩，只画在模板值不是 _OutLineRef 的地方（角色外沿）
        Pass
        {
            Tags { "LightMode"="OutLine" }
            Cull Front
            ZTest LEqual
            ZWrite On
            Stencil
            {
                Ref [_OutLineRef]
                ReadMask [_OutLineReadMask]
                WriteMask [_OutLineWriteMask]
                Comp NotEqual
                Pass Replace
            }

            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma multi_compile __ ENABLE_DISSOLVE
            #pragma multi_compile __ ENABLE_DIR_DISSOLVE
            struct v2f { float4 pos : SV_POSITION; float2 uv : TEXCOORD0; float3 opos : TEXCOORD1; };
            v2f vert (float4 vertex : POSITION, float3 normal : NORMAL, float2 uv : TEXCOORD0)
            {
                v2f o;
                float3 wpos = mul(unity_ObjectToWorld, vertex).xyz;
                float3 wn = UnityObjectToWorldNormal(normal);
                float dist = lerp(1, distance(_WorldSpaceCameraPos, wpos), saturate(_InfluenceByViewDis));
                o.pos = mul(UNITY_MATRIX_VP, float4(wpos + wn * _OutlineWidth * 0.1 * dist, 1));
                o.uv = TRANSFORM_TEX(uv, _MainTex);
                o.opos = vertex.xyz;
                return o;
            }
            half4 frag (v2f i) : SV_Target
            {
                #if ENABLE_DISSOLVE
                clip(DissolveValue(i.uv, i.opos));
                #endif
                return _OutlineColor;
            }
            ENDCG
        }

        // 被遮挡时的轮廓（队友穿墙）：ENABLE_HIDE_OUTLINE 打开时才画
        Pass
        {
            Tags { "LightMode"="HideOutLine" }
            Cull Back
            ZTest Greater
            ZWrite Off
            Stencil
            {
                Ref [_HideOutLineRef]
                ReadMask [_OutLineReadMask]
                WriteMask [_OutLineWriteMask]
                Comp [_HideOutLineComp]
            }

            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma multi_compile __ ENABLE_HIDE_OUTLINE
            float4 vert (float4 vertex : POSITION) : SV_POSITION { return UnityObjectToClipPos(vertex); }
            half4 frag () : SV_Target
            {
                #if ENABLE_HIDE_OUTLINE
                return _HideOutlineColor;
                #else
                clip(-1);
                return 0;
                #endif
            }
            ENDCG
        }

        // 深度（需要深度图的后处理 / 特效用）
        Pass
        {
            Name "DepthOnly"
            Tags { "LightMode"="DepthOnly" }
            ZWrite On
            ColorMask 0
            Cull [_Cull]

            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma multi_compile __ ENABLE_DISSOLVE
            #pragma multi_compile __ ENABLE_DIR_DISSOLVE
            struct v2f { float4 pos : SV_POSITION; float2 uv : TEXCOORD0; float3 opos : TEXCOORD1; };
            v2f vert (float4 vertex : POSITION, float2 uv : TEXCOORD0)
            {
                v2f o; o.pos = UnityObjectToClipPos(vertex); o.uv = TRANSFORM_TEX(uv, _MainTex); o.opos = vertex.xyz; return o;
            }
            half4 frag (v2f i) : SV_Target
            {
                #if ENABLE_DISSOLVE
                clip(DissolveValue(i.uv, i.opos));
                #endif
                return 0;
            }
            ENDCG
        }
    }
}
