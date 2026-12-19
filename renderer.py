"""GL-рендерер «Океан заметок»: OpenGL 3.3 core через PyOpenGL в Qt.

- Океан: процедурная сетка + вершинные волны, фрагментный шейдер с бликами,
  пеной, Fresnel-отражением неба и туманом.
- Острова: цветные треугольные меши с простым освещением.

Все GLSL-шейдеры — ASCII (комментарии на английском), чтобы байтовые строки
корректно кодировались.
"""
from __future__ import annotations

import math

from landmarks import SCULPTURE_SWATCHES
from OpenGL.raw.GL.VERSION.GL_2_0 import glVertexAttribPointer as set_vertex_attribute

import numpy as np
from OpenGL.GL import *
from OpenGL.GL.shaders import compileProgram, compileShader

WAVES = b"""
uniform float uTime;
// Height and both analytic derivatives come from the same four waves.
vec3 wave(vec2 p, vec2 dir, float k, float speed, float a) {
    dir = normalize(dir);
    float phase = k * dot(p, dir) - speed * uTime;
    return vec3(a * sin(phase), a * k * cos(phase) * dir);
}
vec3 surface(vec2 p) {
    return wave(p, vec2(1,.25), .55, 1.35, .17)
         + wave(p, vec2(-.5,1), .89, 1.89, .085)
         + wave(p, vec2(.3,1), 1.6, 2.7, .036)
         + wave(p, vec2(-1,.4), 2.45, 3.4, .018);
}
"""
SKY = b"""
uniform vec3 uSunDir;
uniform vec3 uMoonDir;
uniform float uNight;
float skyHash(vec2 q) {
    return fract(sin(dot(q, vec2(127.1, 311.7))) * 43758.5453);
}
vec3 sky(vec3 ray, bool celestial) {
    float h = max(ray.y, 0.);
    vec3 day = mix(vec3(.76,.91,.91), vec3(.19,.51,.72), pow(h,.45));
    float sun = max(dot(ray,uSunDir),0.);
    day += vec3(1,.71,.39) * (.3*pow(sun,42.) + 1.8*smoothstep(.99972,.99984,sun));
    if (uNight <= .001) return day;

    vec3 blue = mix(vec3(.185,.273,.375), vec3(.019,.032,.082), pow(h,.36));
    float moon = max(dot(ray,uMoonDir),0.);
    blue += vec3(.25,.36,.53)*(.11*pow(moon,9.)+.36*pow(moon,230.));
    if (celestial && ray.y > .012) {
        vec2 uv = vec2(atan(ray.z,ray.x), asin(clamp(ray.y,0.,1.))) * 144.;
        vec2 cell = floor(uv);
        float seed = skyHash(cell);
        vec2 delta = fract(uv)-vec2(.24+.52*skyHash(cell+7.), .24+.52*skyHash(cell-11.));
        delta.x *= max(.28, sqrt(max(1.-ray.y*ray.y,0.)));
        float size = mix(.06,.19,skyHash(cell+25.));
        float star = (1.-smoothstep(.0,size,length(delta))) * step(.952,seed);
        blue += mix(vec3(.56,.71,1.),vec3(1.,.84,.68),skyHash(cell-3.)) *
                star*smoothstep(.04,.40,h)*(.33+.47*skyHash(cell+12.));

        float disk = smoothstep(.999805,.99987,moon);
        if (disk > .0) {
            vec3 tangent = normalize(cross(vec3(0,1,0),uMoonDir));
            vec2 lunar = vec2(dot(ray,tangent),dot(ray,cross(uMoonDir,tangent))) * 54.;
            float mare = .5+.5*sin(dot(lunar,vec2(4.,3.))+sin(lunar.y*7.));
            float craters = smoothstep(.28,.50,length(lunar+vec2(.23,-.32))) *
                            smoothstep(.18,.37,length(lunar-vec2(.35,.25)));
            blue += disk*vec3(.76,.83,.94)*(.70+.22*mare+.09*craters);
        }
    }
    return mix(day,blue,uNight);
}
"""
VERT_SKY = b"""
#version 330 core
out vec2 vNdc;
void main() {
    vNdc = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2)*2.-1.;
    gl_Position = vec4(vNdc,0.,1.);
}
"""
FRAG_SKY = b"""
#version 330 core
in vec2 vNdc;
out vec4 fragColor;
uniform mat4 uInvViewProj;
uniform vec3 uCamPos;
""" + SKY + b"""
void main() {
    vec4 world = uInvViewProj * vec4(vNdc,1.,1.);
    fragColor = vec4(sky(normalize(world.xyz/world.w-uCamPos), true),1.);
}
"""
VERT_SEA = b"""
#version 330 core
layout(location=0) in vec2 aXZ;
uniform mat4 uViewProj;
uniform vec2 uCenter;
uniform int uReefCount;
uniform vec3 uReefs[16];
out vec3 vWorld;
""" + WAVES + b"""
void main() {
    vec2 p = aXZ + uCenter;
    // Off the deep sea, the same swell runs into a very shallow bank.
    // Keep beach geometry visible instead of swallowing it in tall waves.
    float bank=70.;
    for (int i=0;i<uReefCount;++i)
        bank=min(bank,length(p-uReefs[i].xy)-uReefs[i].z);
    float swell=mix(.17,.79,smoothstep(.15,3.8,bank));
    vWorld = vec3(p.x, surface(p).x*swell, p.y);
    gl_Position = uViewProj * vec4(vWorld,1.);
}
"""
FRAG_SEA = b"""
#version 330 core
in vec3 vWorld;
out vec4 fragColor;
uniform vec3 uCamPos;
uniform int uReefCount;
uniform vec3 uReefs[16];
uniform sampler2D uReefColor;
uniform sampler2D uReefDepth;
uniform vec2 uResolution;
uniform mat4 uInvViewProj;
""" + WAVES + SKY + b"""
float rippleHash(vec2 q) {
    vec3 p = fract(vec3(q.xyx)*.1031);
    p += dot(p,p.yzx+33.33);
    return fract((p.x+p.y)*p.z);
}
// Value noise and its smooth analytic derivatives; wavelengths fade at
// subpixel scale instead of making the distant sea into a checkerboard.
vec3 ripple(vec2 p) {
    vec2 i = floor(p), f=fract(p);
    vec2 w=f*f*(3.-2.*f), dw=6.*f*(1.-f);
    float a=rippleHash(i), b=rippleHash(i+vec2(1,0));
    float c=rippleHash(i+vec2(0,1)), d=rippleHash(i+vec2(1,1));
    float k=a-b-c+d;
    return vec3(a+(b-a)*w.x+(c-a)*w.y+k*w.x*w.y,
                dw.x*(b-a+k*w.y), dw.y*(c-a+k*w.x));
}
float resolve(vec2 uv) { return 1.-smoothstep(.20,1.08,length(fwidth(uv))); }
vec3 unproject(vec2 uv, float depth) {
    vec4 p=uInvViewProj*vec4(uv*2.-1.,depth*2.-1.,1.);
    return p.xyz/p.w;
}
void main() {
    vec2 p = vWorld.xz;
    vec3 view = normalize(uCamPos-vWorld);
    float dist=length(uCamPos-vWorld);
    vec3 s=surface(p);
    vec2 broad=p*.37+vec2(-.028,.046)*uTime;
    vec2 current=vec2(ripple(broad).x,ripple(broad+11.7).x);
    mat2 R=mat2(.78,-.63,.63,.78);
    vec2 q=R*p*vec2(.8,2.1)+current*.83+uTime*vec2(-.32,.42);
    vec2 m=R*p*vec2(2.4,4.2)-current*1.72+uTime*vec2(.61,-.50);
    vec3 waveA=ripple(q), waveB=ripple(m);
    vec2 tilt=s.yz*(.10+.76*(1.-smoothstep(20.,95.,dist)))
             + transpose(R)*(.33*waveA.yz*resolve(q)+.13*waveB.yz*resolve(m));
    vec3 n=normalize(vec3(-tilt.x,1.,-tilt.y));
    float bank=70., bankRadius=1.;
    for (int i=0;i<uReefCount;++i) {
        vec2 d=p-uReefs[i].xy;
        float r=uReefs[i].z;
        // Exact irregular shores come from the depth refraction pass;
        // this broad falloff colors water between neighboring islands.
        float next=length(d)-r;
        if (next<bank) {bank=next;bankRadius=r;}
    }
    float shelf=1.-smoothstep(-.30,4.5,bank);
    float refractStrength=(.65+1.6*shelf)/max(dist,2.);
    vec2 uv=gl_FragCoord.xy/uResolution;
    vec2 bend=vec2(dot(tilt,vec2(.83,.55)),dot(tilt,vec2(-.55,.83)));
    vec2 twist=clamp(bend*refractStrength*.022,vec2(-.010),vec2(.010));
    vec2 warped=clamp(uv+twist,vec2(.0),vec2(1.));
    float zr=texture(uReefDepth,warped).r;
    float zs=texture(uReefDepth,uv).r;
    vec3 bed=unproject(warped,zr);
    vec3 shore=zs<.99999 ? unproject(uv,zs) : vec3(p.x,-2.,p.y);
    bool reef=zr<.99999 && bed.y<vWorld.y+.018;
    float actualDepth=max(vWorld.y-shore.y,0.);
    float clarity=(1.-smoothstep(.08,1.85,actualDepth))*step(zs,.99999);

    vec2 seabed=reef ? bed.xz : p+.30*tilt;
    vec2 cells=seabed*2.7+vec2(.23,-.19)*uTime;
    float cellA=ripple(cells+vec2(.0,1.1)).x;
    float cellB=ripple(R*cells*.77+27.).x;
    float lace=pow(1.-abs(cellA-cellB),19.)*resolve(cells);
    float swirls=ripple(p*.45+current*1.3).x;
    float streaks=ripple(R*p*.17-current).x;
    float bathymetry=clamp(shelf*(.70+.30*swirls)+.14*streaks,0.,1.);
    vec3 deep=mix(vec3(.021,.30,.49),vec3(.025,.46,.61),.65*swirls+.35*streaks);
    vec3 teal=mix(vec3(.012,.63,.68),vec3(.11,.74,.72),swirls);
    vec3 water=mix(deep,teal,bathymetry);
    // Broad broken coral banks between the islands; selected by layered
    // noise, not by a repeating icon texture or a fixed island image.
    vec2 patch=p*.39+current*1.67;
    float colony=ripple(patch).x*.68+ripple(R*patch*2.7+17.).x*.32;
    float shoal=smoothstep(.57,.80,colony)*smoothstep(.15,.80,bathymetry)
                *(1.-smoothstep(25.,70.,dist));
    water=mix(water,vec3(.11,.40,.42)+vec3(.10,.18,.13)*cellA,shoal*.68);
    if (reef) {
        float path=max(.04,vWorld.y-bed.y)/max(view.y,.32);
        vec3 ground=texture(uReefColor,warped).rgb;
        vec3 transmit=exp(-path*vec3(3.35,1.24,1.02));
        vec3 seen=ground*mix(vec3(.70,1.02,1.06),vec3(.30,.91,.89),smoothstep(.10,.74,path));
        seen += vec3(.22,.40,.34)*lace*(1.-smoothstep(.05,1.4,path));
        float reefFade=1.-smoothstep(.07,.30,bank/max(bankRadius,.1));
        water=mix(water,seen,transmit*reefFade);
    } else {
        float seabank=smoothstep(.86,1.,bathymetry)*shelf;
        water += vec3(.14,.20,.14)*seabank*(.61+.44*lace);
    }
    float facing=clamp(dot(n,view),0.,1.);
    float fresnel=.022+.978*pow(1.-facing,5.);
    vec3 reflection=reflect(-view,n);
    vec3 skyColor=sky(reflection,false);
    water=mix(water,skyColor,.77*fresnel);
    float sun=max(dot(n,normalize(view+uSunDir)),0.);
    float glare=smoothstep(.13,.74,swirls)*.46+.47;
    float glitter=clamp(pow(sun,325.)*.88+pow(sun,81.)*.14,0.,1.35);
    water+=vec3(.84,.96,1.)*glitter*glare*(.52+.48*max(facing,.35));
    water+=vec3(.018,.056,.072)*waveB.x*resolve(m);

    float surfStripe=actualDepth+.046*sin(p.x*7.+p.y*5.7-uTime*2.3)+.053*waveA.x;
    float surf=(.61*exp(-abs(surfStripe-.06)*17.)
               + .40*exp(-abs(surfStripe-.235)*16.)
               + .33*exp(-abs(surfStripe-.46)*14.))*clarity;
    float foamTexture=mix(.28,1.,smoothstep(.26,.73,waveA.x+.26*waveB.x));
    float foam=clamp(surf*foamTexture,0.,.86);
    water=mix(water,vec3(.94,1.,.98),foam);

    vec3 nightWater=mix(vec3(.014,.049,.10),vec3(.037,.129,.192),bathymetry);
    nightWater=mix(nightWater,min(skyColor,vec3(.29,.40,.56)),fresnel*.83);
    float lunar=max(dot(n,normalize(view+uMoonDir)),0.);
    nightWater+=vec3(.42,.60,.91)*(.84*pow(lunar,165.)+.16*pow(lunar,33.))*glare;
    nightWater=mix(nightWater,vec3(.31,.53,.63),foam*.39);
    water=mix(water,nightWater,uNight);
    water=mix(water,sky(-view,false),1.-exp(-dist*.00165));
    fragColor=vec4(clamp(water,0.,1.),1.);
}
"""


FRAG_GLASS = b"""
#version 330 core
in vec2 vNdc;
out vec4 fragColor;
uniform sampler2D uScene;
uniform vec2 uSize;
uniform int uRegionCount;
uniform float uNight;
uniform vec4 uRegions[3];
void main() {
    vec2 pixel=gl_FragCoord.xy, uv=pixel/uSize;
    for (int i=0; i<uRegionCount; ++i) {
        vec4 r=uRegions[i];
        vec2 rel=pixel-r.xy-r.zw*.5;
        float radius=min(18.,min(r.z,r.w)*.34);
        vec2 q=abs(rel)-r.zw*.5+radius;
        float d=length(max(q,0.))+min(max(q.x,q.y),0.)-radius;
        if (d>0.) continue;
        vec2 normal=normalize(rel/(r.zw*r.zw)+vec2(.0001));
        float lens=1.-smoothstep(0.,14.,-d);
        vec2 bent=uv+(normal*(13.*lens-2.))/uSize;
        vec2 blur=vec2(2.4)/uSize;
        vec3 col=.48*texture(uScene,bent).rgb;
        col+=.13*texture(uScene,bent+vec2(blur.x,0)).rgb;
        col+=.13*texture(uScene,bent-vec2(blur.x,0)).rgb;
        col+=.13*texture(uScene,bent+vec2(0,blur.y)).rgb;
        col+=.13*texture(uScene,bent-vec2(0,blur.y)).rgb;
        col.r=mix(col.r,texture(uScene,bent+1.6*lens/uSize).r,lens*.28);
        col.b=mix(col.b,texture(uScene,bent-1.6*lens/uSize).b,lens*.38);
        vec3 tint=mix(vec3(.43,.85,.93),vec3(.060,.23,.33),uNight);
        col=mix(col,tint,.42);
        col+=mix(vec3(.16,.27,.25),vec3(.019,.051,.07),uNight)*lens*.58;
        fragColor=vec4(col,1.);
        return;
    }
    discard;
}
"""


VERT_ISLAND = b"""
#version 330 core
layout(location=0) in vec3 aPos;
layout(location=1) in vec3 aNormal;
layout(location=2) in vec3 aColor;
layout(location=3) in float aMaterial;
uniform mat4 uViewProj;
uniform float uScale;
uniform vec3 uBase;
out vec3 vNormalW;
out vec3 vColor;
out vec3 vWorld;
out vec3 vLocal;
flat out int vMaterial;
void main() {
    vLocal = aPos;
    vMaterial = int(aMaterial+.5);
    vec3 p = aPos * uScale;
    vec4 wp = vec4(p + uBase, 1.0);
    vWorld = wp.xyz;
    vNormalW = aNormal;
    vColor = aColor;
    gl_Position = uViewProj * wp;
}
"""

FRAG_ISLAND = b"""
#version 330 core
in vec3 vNormalW;
in vec3 vColor;
in vec3 vWorld;
in vec3 vLocal;
flat in int vMaterial;
out vec4 fragColor;
uniform vec3 uSunDir;
uniform vec3 uMoonDir;
uniform vec3 uCamPos;
uniform vec3 uHighlight;
uniform float uHiAmount;
uniform float uRotY;
uniform float uNight;
uniform sampler2D uShadow;
uniform mat4 uLightViewProj;
uniform bool uShadowEnabled;

float shaded(vec3 world, float diffuse) {
    if (!uShadowEnabled || diffuse < .05) return 1.;
    vec3 shadow=(uLightViewProj*vec4(world,1.)).xyz*.5+.5;
    if (min(shadow.x,shadow.y)<.003 || max(shadow.x,shadow.y)>.997
        || shadow.z<0. || shadow.z>1.) return 1.;
    vec2 stepSize=vec2(1.)/vec2(textureSize(uShadow,0));
    float bias=max(.00115*(1.-diffuse),.00042);
    float lit=0.;
    for (int y=-1;y<=1;++y) for (int x=-1;x<=1;++x) {
        float blocker=texture(uShadow,shadow.xy+stepSize*vec2(x,y)).r;
        lit+=step(shadow.z-bias,blocker);
    }
    return .39+.61*lit/9.;
}
float hash31(vec3 p) {
    p = fract(p*.1031);
    p += dot(p,p.yzx+33.33);
    return fract((p.x+p.y)*p.z);
}
float noise3(vec3 p) {
    vec3 i = floor(p);
    vec3 f = fract(p);
    f = f*f*(3.-2.*f);
    return mix(mix(mix(hash31(i),hash31(i+vec3(1,0,0)),f.x),
                   mix(hash31(i+vec3(0,1,0)),hash31(i+vec3(1,1,0)),f.x),f.y),
               mix(mix(hash31(i+vec3(0,0,1)),hash31(i+vec3(1,0,1)),f.x),
                   mix(hash31(i+vec3(0,1,1)),hash31(i+vec3(1,1,1)),f.x),f.y),f.z);
}
float detail(vec3 p, float frequency) {
    vec3 q = p*frequency;
    float aa = 1.-smoothstep(.26, .95, length(fwidth(q)));
    return (noise3(q)-.5)*aa;
}
vec3 material(vec3 p, vec3 n, vec3 base) {
    if (vMaterial == 3) {
        // Aged olive bronze: broad oxidation, small casting pits and
        // a warmer undertone where exposed high points catch the light.
        float patina = smoothstep(-.21,.22,detail(p,14.)+.74*detail(p,37.));
        float pits = max(0.,-detail(p,173.)-.09);
        return base * mix(vec3(1.06,1.00,.92),vec3(.87,.96,.89),patina)
               * (1.-.55*pits);
    }
    if (vMaterial != 1) {
        // Fine mineral/wood grain on the model without changing its palette.
        return base * (1. + .14*detail(p*vec3(1.7,.65,1.7),54.) + .10*detail(p,21.));
    }
    float mottling = detail(p,11.)+.57*detail(p,25.);
    float grains = detail(p,91.);
    float rock = 1.-smoothstep(.47,.84,n.y);
    float grass = smoothstep(.015,.13,base.g-base.r) * smoothstep(.10,.24,p.y);
    float wet = (1.-smoothstep(.03,.24,vWorld.y)) * (1.-grass);
    float layers = (p.y + .048*mottling + .025*sin(p.x*7.+p.z*6.))*47.;
    float strata = sin(layers) * (1.-smoothstep(.4,2.1,fwidth(layers)));
    float drift = (p.z*.80 + p.x*.32 + mottling*.075)*171.;
    float ripples = sin(drift) * (1.-smoothstep(.40,2.0,fwidth(drift)));
    vec3 sand = base*(1.+.21*mottling+.25*grains+.042*ripples);
    sand *= mix(vec3(1.),vec3(.62,.78,.81),wet*.48);
    vec3 stone = base*(1.+.36*mottling+.21*grains+.16*strata);
    stone = mix(stone,stone*vec3(.70,.81,.82),wet*.33);
    vec3 meadow = base*(1.+.57*mottling+.31*grains)+vec3(.064,.062,.010)*max(mottling,.0);
    return mix(mix(sand,stone,rock),meadow,grass*(1.-rock*.6));
}
void main() {
    float c = cos(uRotY), s = sin(uRotY);
    vec3 n = normalize(vec3(c*vNormalW.x+s*vNormalW.z,vNormalW.y,
                           -s*vNormalW.x+c*vNormalW.z));
    float dayDiff = max(dot(n,uSunDir),0.);
    float directLight=shaded(vWorld,dayDiff);
    float moonDiff = max(dot(n,uMoonDir),0.);
    vec3 eye = normalize(uCamPos-vWorld);
    float rim = pow(1.-max(dot(n,eye),0.),3.);
    vec3 surface = vMaterial == 2 ? vec3(.20,.29,.31) : material(vLocal,n,vColor);
    vec3 day = surface * (.48+.10*n.y+.77*dayDiff*directLight);
    day += vec3(.16,.15,.11)*rim*dayDiff;
    float fill = max(dot(n,normalize(vec3(.39,.42,.81))),0.);
    vec3 night = surface*vec3(.46,.57,.74)*(.62+.09*n.y+.43*moonDiff+.22*fill);
    night += vec3(.048,.080,.139)*rim*moonDiff;
    if (vMaterial == 3) {
        float bronzeSpec = pow(max(dot(n,normalize(eye+uSunDir)),0.),23.);
        float moonSpec = pow(max(dot(n,normalize(eye+uMoonDir)),0.),34.);
        float bounce=max(dot(n,normalize(vec3(-.49,.38,.78))),0.);
        day += surface * (.31 * bounce) + vec3(.20,.17,.11) * (.36*bronzeSpec+.23*rim);
        night += vec3(.082,.107,.137) * (.28*moonSpec+.37*rim);
    }
    if (vMaterial == 2) {
        night = vColor*vec3(1.,.84,.59)*(.88+.12*moonDiff);
        day += vec3(.09,.10,.10)*rim;
    }
    vec3 col = mix(day,night,uNight);
    col = mix(col,uHighlight,uHiAmount*mix(.24,.18,uNight));
    float d = length(vWorld-uCamPos);
    float fog = (1.-exp(-d*.010))*.57;
    col = mix(col,mix(vec3(.62,.80,.90),vec3(.125,.212,.322),uNight),fog);
    fragColor = vec4(col,1.);
}
"""

def perspective(fovy, aspect, near, far):
    f = 1.0 / math.tan(fovy / 2.0)
    nf = 1.0 / (near - far)
    return np.array([
        [f / aspect, 0, 0, 0],
        [0, f, 0, 0],
        [0, 0, (far + near) * nf, -1],
        [0, 0, 2 * far * near * nf, 0],
    ], dtype=np.float32).T


def look_at(eye, center, up):
    eye = np.asarray(eye, np.float64)
    center = np.asarray(center, np.float64)
    up = np.asarray(up, np.float64)
    z = eye - center
    z /= np.linalg.norm(z)
    x = np.cross(up, z)
    nx = np.linalg.norm(x)
    if nx < 1e-9:
        x = np.array([1.0, 0, 0])
    else:
        x /= nx
    y = np.cross(z, x)
    m = np.eye(4, dtype=np.float32)
    m[0, :3] = x
    m[1, :3] = y
    m[2, :3] = z
    m[0, 3] = -x.dot(eye)
    m[1, 3] = -y.dot(eye)
    m[2, 3] = -z.dot(eye)
    return m


# Dedicated inlay colour used by the landmarks for windows with lights on.
LIT_GLASS = np.array((.98, .72, .36), dtype=np.float32)


def pack_island_mesh(pieces):
    """Batch geometry together while retaining material for each triangle."""
    material = [np.ones(len(pieces[0][0]), dtype=np.float32)]
    for _, _, colors in pieces[1:]:
        markers = (np.abs(colors - LIT_GLASS) < 1e-5).all(axis=1)
        bronze = np.logical_or.reduce(
            [(np.abs(colors - swatch) < 1e-5).all(axis=1) for swatch in SCULPTURE_SWATCHES])
        material.append(np.where(bronze, 3., np.where(markers, 2., 0.)).astype(np.float32))
    return (*[np.concatenate(arrays) for arrays in zip(*pieces)], np.concatenate(material))


class OceanRenderer:
    def __init__(self, width=1280, height=800):
        self.width, self.height = width, height
        self._isl_gl: dict[str, tuple[list, list]] = {}
        self._target_size = (0, 0)
        self._mesh_revision = 0
        self._shadow_signature = None
        self._light_vp = np.eye(4,dtype=np.float32)
        self.shadow_size = 1536

    # ---------------- lifecycle ----------------
    def init_gl(self):
        """Compile and allocate in the current context, owned by Qt."""
        self.prog_sky = compileProgram(compileShader(VERT_SKY, GL_VERTEX_SHADER),
                                       compileShader(FRAG_SKY, GL_FRAGMENT_SHADER))
        self.sky_vao = glGenVertexArrays(1)
        for name in ("uInvViewProj", "uCamPos", "uSunDir", "uMoonDir", "uNight"):
            setattr(self, "sky_" + name, glGetUniformLocation(self.prog_sky, name))
        self.prog_sea = compileProgram(compileShader(VERT_SEA, GL_VERTEX_SHADER),
                                       compileShader(FRAG_SEA, GL_FRAGMENT_SHADER))
        self.prog_isl = compileProgram(compileShader(VERT_ISLAND, GL_VERTEX_SHADER),
                                       compileShader(FRAG_ISLAND, GL_FRAGMENT_SHADER))
        self.prog_glass = compileProgram(compileShader(VERT_SKY, GL_VERTEX_SHADER),
                                         compileShader(FRAG_GLASS, GL_FRAGMENT_SHADER))
        for name in ("uScene", "uSize", "uRegionCount", "uNight", "uRegions[0]"):
            setattr(self, "glass_" + name.split("[")[0],
                    glGetUniformLocation(self.prog_glass, name))
        self.reef_fbo, self.glass_fbo, self.shadow_fbo = glGenFramebuffers(3)
        self.reef_color, self.reef_depth, self.glass_color, self.shadow_depth = glGenTextures(4)
        self.prog_shadow = compileProgram(compileShader(VERT_ISLAND, GL_VERTEX_SHADER),
                                          compileShader(b"#version 330 core\nvoid main() {}", GL_FRAGMENT_SHADER))
        for name in ("uViewProj", "uScale", "uBase"):
            setattr(self, "shadow_" + name, glGetUniformLocation(self.prog_shadow, name))
        self._init_shadow_map()
        self._build_sea_grid()
        glEnable(GL_DEPTH_TEST)
        glEnable(GL_MULTISAMPLE)
        glCullFace(GL_BACK)

        for name in ("uViewProj", "uTime", "uCamPos", "uSunDir",
                     "uCenter", "uReefCount", "uReefs[0]", "uMoonDir", "uNight",
                     "uReefColor", "uReefDepth", "uResolution", "uInvViewProj"):
            setattr(self, "sea_" + name.split("[")[0],
                    glGetUniformLocation(self.prog_sea, name.encode()))
        for name in ("uViewProj", "uScale", "uBase", "uSunDir", "uCamPos",
                     "uHighlight", "uHiAmount", "uRotY", "uMoonDir", "uNight",
                     "uShadow", "uLightViewProj", "uShadowEnabled"):
            setattr(self, "isl_" + name,
                    glGetUniformLocation(self.prog_isl, name.encode()))

    def _build_sea_grid(self):
        """Indexed grid prevents evaluating the swell per triangle corner."""
        t = np.linspace(-1., 1., 221, dtype=np.float32)
        xs = 36. * t + 584. * t**5
        x, z = np.meshgrid(xs, xs)
        self.sea_verts = np.ascontiguousarray(np.stack((x,z),axis=-1).reshape(-1,2))
        side = len(xs)
        a = np.arange(side**2, dtype=np.uint32).reshape(side,side)[:-1,:-1]
        b, d = a+side, a+1
        c = b+1
        elements = np.ascontiguousarray(np.stack((a,c,b,a,d,c),axis=-1).reshape(-1))
        self.sea_count = len(elements)
        self.sea_vao = glGenVertexArrays(1)
        self.sea_vbo, self.sea_elements = glGenBuffers(2)
        glBindVertexArray(self.sea_vao)
        glBindBuffer(GL_ARRAY_BUFFER, self.sea_vbo)
        glBufferData(GL_ARRAY_BUFFER, self.sea_verts, GL_STATIC_DRAW)
        glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, self.sea_elements)
        glBufferData(GL_ELEMENT_ARRAY_BUFFER, elements, GL_STATIC_DRAW)
        glEnableVertexAttribArray(0)
        set_vertex_attribute(0, 2, GL_FLOAT, GL_FALSE, 0, None)
        glBindVertexArray(0)

    # ---------------- islands ----------------
    def upload_islands(self, island_meshes: dict[str, list]):
        """Update GPU meshes only when islands are removed or their geometry changes."""
        for iid, (old_meshes, entries) in list(self._isl_gl.items()):
            if island_meshes.get(iid) is old_meshes:
                continue
            for vao, _, vbos in entries:
                glDeleteVertexArrays(1, [vao])
                glDeleteBuffers(len(vbos), vbos)
            del self._isl_gl[iid]
            self._mesh_revision += 1
        for iid, meshes in island_meshes.items():
            if iid in self._isl_gl:
                continue
            entries = []
            for (V, N, C, M) in meshes:
                if len(V) == 0:
                    continue
                vao = glGenVertexArrays(1)
                vbos = []
                glBindVertexArray(vao)
                for arr, idx, count in ((V, 0, 3), (N, 1, 3), (C, 2, 3), (M, 3, 1)):
                    vbo = glGenBuffers(1)
                    glBindBuffer(GL_ARRAY_BUFFER, vbo)
                    glBufferData(GL_ARRAY_BUFFER,
                                 np.ascontiguousarray(arr), GL_STATIC_DRAW)
                    glEnableVertexAttribArray(idx)
                    set_vertex_attribute(idx, count, GL_FLOAT, GL_FALSE, 0, None)
                    vbos.append(vbo)
                glBindVertexArray(0)
                entries.append((vao, len(V), vbos))
            self._isl_gl[iid] = (meshes, entries)
            self._mesh_revision += 1

    def _init_shadow_map(self):
        draw = int(glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING))
        read = int(glGetIntegerv(GL_READ_FRAMEBUFFER_BINDING))
        glBindTexture(GL_TEXTURE_2D, self.shadow_depth)
        for key in (GL_TEXTURE_MIN_FILTER, GL_TEXTURE_MAG_FILTER):
            glTexParameteri(GL_TEXTURE_2D, key, GL_NEAREST)
        for key in (GL_TEXTURE_WRAP_S, GL_TEXTURE_WRAP_T):
            glTexParameteri(GL_TEXTURE_2D, key, GL_CLAMP_TO_EDGE)
        size=self.shadow_size
        glTexImage2D(GL_TEXTURE_2D,0,GL_DEPTH_COMPONENT24,size,size,0,
                     GL_DEPTH_COMPONENT,GL_UNSIGNED_INT,None)
        glBindFramebuffer(GL_FRAMEBUFFER,self.shadow_fbo)
        try:
            glFramebufferTexture2D(GL_FRAMEBUFFER,GL_DEPTH_ATTACHMENT,GL_TEXTURE_2D,self.shadow_depth,0)
            glDrawBuffer(GL_NONE)
            glReadBuffer(GL_NONE)
            status=glCheckFramebufferStatus(GL_FRAMEBUFFER)
            if status != GL_FRAMEBUFFER_COMPLETE:
                raise RuntimeError(f'OpenGL shadow buffer incomplete: {status:#x}')
        finally:
            glBindFramebuffer(GL_DRAW_FRAMEBUFFER,draw)
            glBindFramebuffer(GL_READ_FRAMEBUFFER,read)

    def _shadow_map(self, islands, scale_map, sun, draw):
        if not islands:
            return False
        objects=[(i["id"],float(i["x"]),float(i["z"]),float(scale_map.get(i["id"],1.6)))
                 for i in islands if i["id"] in self._isl_gl]
        if not objects:
            return False
        signature=(self._mesh_revision,tuple(objects),tuple(sun))
        if self._shadow_signature == signature:
            return True

        # Bounds cover the real geometry, including trees and monuments. A
        # cached map is independent of the animated water and orbit camera.
        loX=min(x-1.6*s for _,x,z,s in objects); hiX=max(x+1.6*s for _,x,z,s in objects)
        loZ=min(z-1.6*s for _,x,z,s in objects); hiZ=max(z+1.6*s for _,x,z,s in objects)
        height=2.2*max(s for _,x,z,s in objects)
        center=np.array([(loX+hiX)*.5, height*.5, (loZ+hiZ)*.5])
        span=max(hiX-loX,hiZ-loZ,height,3.)
        lv=look_at(center+sun*(1.9*span), center, (0,1,0))
        corners=np.array([(x,y,z,1.) for x in (loX,hiX) for y in (-2.,height)
                          for z in (loZ,hiZ)])@lv.T
        low, high=np.min(corners[:,:3],axis=0)-.35, np.max(corners[:,:3],axis=0)+.35
        # View-space z points back towards the light; reverse it for depth.
        scale=np.array([2.,2.,-2.])/(high-low)
        ortho=np.eye(4,dtype=np.float32)
        ortho[:3,:3]=np.diag(scale)
        ortho[:3,3]=-scale*(high+low)*.5
        self._light_vp=(ortho@lv).T.copy()
        glBindFramebuffer(GL_DRAW_FRAMEBUFFER,self.shadow_fbo)
        try:
            glViewport(0,0,self.shadow_size,self.shadow_size)
            glEnable(GL_DEPTH_TEST)
            glDisable(GL_CULL_FACE)  # double-sided, thin palm leaflets cast shadows
            glEnable(GL_POLYGON_OFFSET_FILL)
            glPolygonOffset(1.05,1.8)
            glClear(GL_DEPTH_BUFFER_BIT)
            glUseProgram(self.prog_shadow)
            glUniformMatrix4fv(self.shadow_uViewProj,1,GL_FALSE,self._light_vp)
            for iid,x,z,s in objects:
                glUniform1f(self.shadow_uScale,s)
                glUniform3f(self.shadow_uBase,x,-.05,z)
                for vao,count,_ in self._isl_gl[iid][1]:
                    glBindVertexArray(vao)
                    glDrawArrays(GL_TRIANGLES,0,count)
        finally:
            glDisable(GL_POLYGON_OFFSET_FILL)
            glBindFramebuffer(GL_DRAW_FRAMEBUFFER,draw)
            self.set_viewport()
        self._shadow_signature=signature
        return True

    # ---------------- framebuffer passes ----------------
    def _size_targets(self, width, height, draw, read):
        if self._target_size == (width, height):
            return
        glActiveTexture(GL_TEXTURE0)
        try:
            for texture, internal, pixel, dtype, filtering in (
                (self.reef_color, GL_RGBA8, GL_RGBA, GL_UNSIGNED_BYTE, GL_LINEAR),
                (self.reef_depth, GL_DEPTH_COMPONENT24, GL_DEPTH_COMPONENT, GL_UNSIGNED_INT, GL_NEAREST),
                (self.glass_color, GL_RGBA8, GL_RGBA, GL_UNSIGNED_BYTE, GL_LINEAR),
            ):
                glBindTexture(GL_TEXTURE_2D, texture)
                for param in (GL_TEXTURE_MIN_FILTER, GL_TEXTURE_MAG_FILTER):
                    glTexParameteri(GL_TEXTURE_2D, param, filtering)
                for param in (GL_TEXTURE_WRAP_S, GL_TEXTURE_WRAP_T):
                    glTexParameteri(GL_TEXTURE_2D, param, GL_CLAMP_TO_EDGE)
                glTexImage2D(GL_TEXTURE_2D, 0, internal, width, height, 0, pixel, dtype, None)
            for fbo, color, depth in (
                (self.reef_fbo, self.reef_color, self.reef_depth),
                (self.glass_fbo, self.glass_color, None),
            ):
                glBindFramebuffer(GL_FRAMEBUFFER, fbo)
                glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, color, 0)
                if depth is not None:
                    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_TEXTURE_2D, depth, 0)
                status = glCheckFramebufferStatus(GL_FRAMEBUFFER)
                if status != GL_FRAMEBUFFER_COMPLETE:
                    raise RuntimeError(f'OpenGL framebuffer incomplete: {status:#x}')
        finally:
            glBindFramebuffer(GL_DRAW_FRAMEBUFFER, draw)
            glBindFramebuffer(GL_READ_FRAMEBUFFER, read)
        self._target_size = (width, height)

    def _glass_pass(self, regions, night, draw, read):
        w, h = self._target_size
        glBindFramebuffer(GL_READ_FRAMEBUFFER, draw)
        glBindFramebuffer(GL_DRAW_FRAMEBUFFER, self.glass_fbo)
        try:
            glBlitFramebuffer(0, 0, w, h, 0, 0, w, h, GL_COLOR_BUFFER_BIT, GL_NEAREST)
        finally:
            glBindFramebuffer(GL_DRAW_FRAMEBUFFER, draw)
            glBindFramebuffer(GL_READ_FRAMEBUFFER, read)
        glDisable(GL_DEPTH_TEST)
        glDisable(GL_CULL_FACE)
        glUseProgram(self.prog_glass)
        glActiveTexture(GL_TEXTURE0)
        glBindTexture(GL_TEXTURE_2D, self.glass_color)
        glUniform1i(self.glass_uScene, 0)
        glUniform1i(self.glass_uRegionCount, len(regions))
        glUniform1f(self.glass_uNight, night)
        glUniform2f(self.glass_uSize, w, h)
        glUniform4fv(self.glass_uRegions, len(regions), np.asarray(regions, dtype=np.float32))
        glBindVertexArray(self.sky_vao)
        glDrawArrays(GL_TRIANGLES, 0, 3)
        glBindVertexArray(0)
        glEnable(GL_DEPTH_TEST)

    # ---------------- frame ----------------
    def render(self, time_s, cam_eye, cam_target, islands, selected_id,
               scale_map, rot_map, highlight_ids=(), *, lagoon=False, night=0.,
               glass_regions=()):
        """Draw refracted seabed, open sea and land into the caller's framebuffer.

        Glass rectangles are normalized relative to the map widget, not
        the main window. Their origin is at top left.
        """
        draw = int(glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING))
        read = int(glGetIntegerv(GL_READ_FRAMEBUFFER_BINDING))
        w, h = self.width, self.height
        self._size_targets(w, h, draw, read)
        vp = (perspective(math.radians(55), w / max(h, 1), .1, 850.)
              @ look_at(cam_eye, cam_target, (0, 1, 0)))
        sun = np.array([.49, .81, -.29] if lagoon else [-.56, .11, -.82], dtype=np.float32)
        sun /= np.linalg.norm(sun)
        moon = np.array([-.31, .23, -.92], dtype=np.float32)
        moon /= np.linalg.norm(moon)
        night = max(0., min(float(night), 1.))
        vp_gl, inverse = vp.T.copy(), np.linalg.inv(vp).T.copy()
        shadow = night < .999 and self._shadow_map(islands, scale_map, sun, draw)
        draw_args = (vp_gl, sun, moon, night, cam_eye, islands,
                     selected_id, scale_map, rot_map, highlight_ids, shadow)
        # Pre-render the island scene into independently sampleable color and
        # depth. Water can see the real sloping reef and rocks, not just a tint.
        glBindFramebuffer(GL_DRAW_FRAMEBUFFER, self.reef_fbo)
        try:
            glClearColor(0., 0., 0., 0.)
            glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
            self._render_islands(*draw_args)
        finally:
            glBindFramebuffer(GL_DRAW_FRAMEBUFFER, draw)

        glClearColor(.55, .75, .88, 1.)
        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
        glDisable(GL_DEPTH_TEST)
        glDisable(GL_CULL_FACE)
        glUseProgram(self.prog_sky)
        glUniformMatrix4fv(self.sky_uInvViewProj, 1, GL_FALSE, inverse)
        glUniform3f(self.sky_uCamPos, *cam_eye)
        glUniform3f(self.sky_uSunDir, *sun)
        glUniform3f(self.sky_uMoonDir, *moon)
        glUniform1f(self.sky_uNight, night)
        glBindVertexArray(self.sky_vao)
        glDrawArrays(GL_TRIANGLES, 0, 3)

        glEnable(GL_DEPTH_TEST)
        glUseProgram(self.prog_sea)
        glUniformMatrix4fv(self.sea_uViewProj, 1, GL_FALSE, vp_gl)
        glUniformMatrix4fv(self.sea_uInvViewProj, 1, GL_FALSE, inverse)
        glUniform2f(self.sea_uResolution, w, h)
        for unit, name, tex in ((0, self.sea_uReefColor, self.reef_color),
                                (1, self.sea_uReefDepth, self.reef_depth)):
            glActiveTexture(GL_TEXTURE0 + unit)
            glBindTexture(GL_TEXTURE_2D, tex)
            glUniform1i(name, unit)
        glActiveTexture(GL_TEXTURE0)
        glUniform1f(self.sea_uTime, time_s)
        glUniform3f(self.sea_uCamPos, *cam_eye)
        glUniform3f(self.sea_uSunDir, *sun)
        glUniform3f(self.sea_uMoonDir, *moon)
        glUniform1f(self.sea_uNight, night)
        glUniform2f(self.sea_uCenter, round(cam_eye[0]), round(cam_eye[2]))
        nearby = sorted(islands, key=lambda i: math.hypot(i["x"]-cam_eye[0], i["z"]-cam_eye[2]))[:16]
        reefs = [(i["x"], i["z"], scale_map.get(i["id"], 1.6)*.96) for i in nearby]
        glUniform1i(self.sea_uReefCount, len(reefs))
        if reefs:
            glUniform3fv(self.sea_uReefs, len(reefs), np.asarray(reefs, dtype=np.float32))
        glBindVertexArray(self.sea_vao)
        glDrawElements(GL_TRIANGLES, self.sea_count, GL_UNSIGNED_INT, None)
        self._render_islands(*draw_args)

        regions = [(x*w, (1-y-rh)*h, rw*w, rh*h) for x,y,rw,rh in glass_regions[:3]
                   if rw > 0 and rh > 0]
        if regions:
            self._glass_pass(regions, night, draw, read)

    def _render_islands(self, vp_gl, sun, moon, night, cam_eye, islands,
                        selected_id, scale_map, rot_map, highlight_ids, shadow):
        glEnable(GL_CULL_FACE)
        glUseProgram(self.prog_isl)
        glActiveTexture(GL_TEXTURE2)
        glBindTexture(GL_TEXTURE_2D,self.shadow_depth)
        glUniform1i(self.isl_uShadow,2)
        glActiveTexture(GL_TEXTURE0)
        glUniform1i(self.isl_uShadowEnabled,shadow)
        glUniformMatrix4fv(self.isl_uLightViewProj,1,GL_FALSE,self._light_vp)
        glUniformMatrix4fv(self.isl_uViewProj, 1, GL_FALSE, vp_gl)
        glUniform3f(self.isl_uSunDir, *sun)
        glUniform3f(self.isl_uMoonDir, *moon)
        glUniform1f(self.isl_uNight, night)
        glUniform3f(self.isl_uCamPos, *cam_eye)
        hi = np.array([1.0, 0.9, 0.45], dtype=np.float32)
        glUniform3f(self.isl_uHighlight, *hi)
        for isl in islands:
            cached = self._isl_gl.get(isl["id"])
            if not cached:
                continue
            s = scale_map.get(isl["id"], 1.6)
            glUniform1f(self.isl_uScale, s)
            glUniform3f(self.isl_uBase, isl["x"], -.05, isl["z"])
            glUniform1f(self.isl_uRotY, rot_map.get(isl["id"], 0.0))
            amt = 1.0 if isl["id"] == selected_id else 0.0
            if not amt and isl["id"] in highlight_ids:
                amt = 0.45
            glUniform1f(self.isl_uHiAmount, amt)
            for vao, count, _ in cached[1]:
                glBindVertexArray(vao)
                glDrawArrays(GL_TRIANGLES, 0, count)
        glBindVertexArray(0)

    def set_viewport(self):
        glViewport(0, 0, self.width, self.height)
