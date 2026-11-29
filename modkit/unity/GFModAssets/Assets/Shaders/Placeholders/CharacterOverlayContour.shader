// 由 gfassets.shaderinfo placeholder 按游戏资源包里的同名 shader 生成（属性表照抄）：只用来在作者工程里建材质，
// 打包时进单独的包并丢弃，游戏加载时按名字换回真 shader。不要手改，重新生成：
//   python3 -m gfassets.shaderinfo placeholder "Lightweight Render Pipeline/M1/CharacterOverlayContour" -o <本文件>
Shader "Lightweight Render Pipeline/M1/CharacterOverlayContour"
{
    Properties
    {
        [HDR] _ContourColor ("ContourColor", Color) = (0,0,0,1)
        _ContourWidth ("ContourWidth", Range(0, 1)) = 0.015
        _InfluenceByViewDis ("InfluenceByViewDis", Float) = 0
        _ShowContourTime ("ShowContourTime", Float) = 0.5
        _ContourTex ("ContourTex", 2D) = "white" {}
        _MaskTex ("MaskTex", 2D) = "white" {}
        _TexMoveDir ("MainTexMoveDir", Vector) = (0,0.2,0,0)
        _TexBlend ("MainTexBlend", Range(0, 1)) = 1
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
            
            struct v2f { float4 pos : SV_POSITION; float2 uv : TEXCOORD0; };
            v2f vert (appdata_base v) { v2f o; o.pos = UnityObjectToClipPos(v.vertex); o.uv = v.texcoord.xy; return o; }
            fixed4 frag (v2f i) : SV_Target { return fixed4(1, 1, 1, 1); }
            ENDCG
        }
    }
}
