#version 430
layout(local_size_x=16,local_size_y=16) in;
layout(binding=0,r32ui) uniform readonly uimage2D surface;
layout(binding=1,rgba16f) uniform writeonly image2D picture;
layout(binding=0) uniform sampler2D da;
layout(binding=1) uniform sampler2D db;
layout(binding=2) uniform sampler2D ca;
layout(binding=3) uniform sampler2D cb;
uniform mat4 a,b,world;
uniform float focal,overlap,blend,flicker,phase,drift;
uniform vec4 air,limits;
uniform vec3 haze;
float zAt(ivec2 p) {
    return uintBitsToFloat(imageLoad(surface,clamp(p,ivec2(0),imageSize(surface)-1)).x);
}
float depthAt(ivec2 p) {
    float z=0.;
    for(int j=-1;j<=1;j++) for(int i=-1;i<=1;i++){
        float d=zAt(p+ivec2(i,j));
        if(d<8999.) z=max(z,d);
    }
    if(z==0.) {
        for(int j=-5;j<=5;j+=2) for(int i=-5;i<=5;i+=2) {
            float d=zAt(p+ivec2(i,j));
            if(d<8999.) z=max(z,d);
        }
    }
    return z>0.?z:1000.;
}
vec4 lookup(vec4 pos,mat4 camera,sampler2D depth,sampler2D rgb) {
    vec3 p=(camera*pos).xyz;
    float d=max(.02,-p.z);
    vec2 uv=p.xy*vec2(1,-1)*focal/d/vec2(textureSize(depth,0))+.5;
    float error=abs(texture(depth,uv).x-d)/max(.1,d);
    float valid=all(lessThan(abs(uv-.5),vec2(.5)))?clamp(1.6-22.*error,0.,1.):0.;
    return vec4(texture(rgb,uv).rgb,.001+valid);
}
void main(){
    ivec2 i=ivec2(gl_GlobalInvocationID.xy);
    vec2 uv=(vec2(i)+.5)/vec2(imageSize(picture));
    vec2 offset=(uv-.5)*vec2(imageSize(surface))/overlap;
    float z=depthAt(ivec2(offset+.5*vec2(imageSize(surface))));
    vec4 pos=vec4(vec3(offset*vec2(1,-1)/focal,-1)*z,1);
    vec4 x=lookup(pos,a,da,ca),y=lookup(pos,b,db,cb);
    vec3 col=mix(x.rgb,y.rgb,blend*y.a/((1.-blend)*x.a+blend*y.a));
    float fog=air.a*pow(clamp((z-limits.x)/limits.y,0.,1.),limits.z);
    if(limits.w>0.) fog*=clamp(1.-(world*pos).z/limits.w,haze.x,1.);
    fog*=1.+drift*sin(uv.x*10.+phase)*cos(uv.y*6.-phase*.53);
    col=mix(col,air.rgb,clamp(fog,0.,1.));
    col*=1.+flicker*clamp((col.r-col.b)*2.2,0.,1.);
    imageStore(picture,i,vec4(col,z));
}
