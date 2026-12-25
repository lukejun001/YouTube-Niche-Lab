#version 430
// Reproject each of the two adjacent Blender cameras into a shared depth buffer.
layout(local_size_x=16,local_size_y=16) in;
layout(binding=0,r32ui) uniform uimage2D surface;
layout(binding=0) uniform sampler2D depth;
uniform mat4 camera;
uniform float focal;
void main() {
    ivec2 i=ivec2(gl_GlobalInvocationID.xy), size=textureSize(depth,0);
    if(any(greaterThanEqual(i,size))) return;
    vec2 ray=(vec2(i)+.5-vec2(size)*.5)*vec2(1,-1)/focal;
    vec3 p=(camera*vec4(vec3(ray,-1)*texelFetch(depth,i,0).x,1)).xyz;
    if(p.z>=-.02) return;
    ivec2 dst=ivec2(floor(p.xy*vec2(1,-1)*focal/(-p.z)+vec2(size)*.5-.5));
    if(any(lessThan(dst,ivec2(0)))||any(greaterThanEqual(dst,size-1))) return;
    for(int j=0;j<2;j++) for(int k=0;k<2;k++)
        imageAtomicMin(surface,dst+ivec2(j,k),floatBitsToUint(-p.z));
}
