#version 430
layout(local_size_x=16,local_size_y=16) in;
layout(binding=2,rgba8) uniform writeonly image2D outputFrame;
layout(binding=0) uniform sampler2D scene;
layout(binding=1) uniform sampler2D lettering;
layout(binding=2) uniform sampler2D dust;
layout(binding=3) uniform sampler2D route;
uniform mat3 motion;
uniform vec4 typeRect;
uniform float bloom,fade,light,flash,seed,opacity,shade;
uniform bool hasRoute,hasDust;
vec3 glow(vec2 uv,float lod) {
    return max(textureLod(scene,uv,lod).rgb-.52,0.);
}
void main(){
    ivec2 i=ivec2(gl_GlobalInvocationID.xy);
    vec2 p=vec2(i)+.5, size=vec2(imageSize(outputFrame));
    vec2 uv=(motion*vec3(p,1.)).xy/size;
    vec3 c=textureLod(scene,uv,0.).rgb;
    vec3 soft=textureLod(scene,uv,1.).rgb;
    c+=.24*(c-soft);
    c+=bloom*(glow(uv,4.)*.6+glow(uv,6.)*.45+glow(uv,7.)*.35);
    if(hasDust) c+=textureLod(dust,uv,0.).rgb;
    if(hasRoute){
        float line=textureLod(route,uv,0.).r;
        c=mix(c,vec3(.86,.97,1.),line);
        c+=vec3(.45,.80,1.)*(textureLod(route,uv,4.).r+textureLod(route,uv,6.).r);
    }
    float l=dot(c,vec3(.299,.587,.114));
    c=mix(vec3(l),c,1.06)+vec3(.009,.015,.026)*pow(max(0.,1.-l),3.)+vec3(.02,.005,-.02)*l*l;
    c=(c-.42)*1.07+.42;
    c*=1.-.42*pow(max(length((uv-.5)*vec2(1.8,1.9))-.45,0.),1.5);
    c=light*(c*(1.+flash*vec3(1.,1.15,1.35))+flash*vec3(.05,.07,.10));
    if(opacity>0.){
        vec2 t=(p-typeRect.xy)/typeRect.zw;
        float dist=length(max(abs(t-.5)-vec2(.47,.38),0.)*typeRect.zw);
        c*=1.-opacity*shade*(1.-smoothstep(0.,155.,dist));
        if(all(lessThan(abs(t-.5),vec2(.5)))){
            vec4 tx=textureLod(lettering,t,0.);
            float shadow=textureLod(lettering,t,3.).a+textureLod(lettering,t,5.).a;
            c*=1.-min(.86,shadow)*opacity;
            c=mix(c,tx.rgb,tx.a*opacity);
        }
    }
    float grain=fract(52.982*fract(dot(p,vec2(.06711056,.00583715))+seed));
    c+=(grain-.5)*.031*(1.2-.6*l);
    imageStore(outputFrame,i,vec4(c*fade,1.));
}
