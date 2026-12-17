"""GL-рендерер «Океан заметок»: OpenGL 3.3 core через PyOpenGL + glfw.

- Океан: процедурная сетка + вершинные волны, фрагментный шейдер с бликами,
  пеной, Fresnel-отражением неба и туманом.
- Острова: цветные треугольные меши с простым освещением.

Все GLSL-шейдеры — ASCII (комментарии на английском), чтобы байтовые строки
корректно кодировались.
"""
from __future__ import annotations

import math

from OpenGL.raw.GL.VERSION.GL_2_0 import glVertexAttribPointer as set_vertex_attribute

import glfw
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
vec3 sky(vec3 ray) {
    float h = max(ray.y, 0.);
    vec3 c = mix(vec3(.76,.91,.91), vec3(.19,.51,.72), pow(h,.45));
    float sun = max(dot(ray,uSunDir),0.);
    return c + vec3(1,.71,.39) * (.3*pow(sun,42.) + 1.8*smoothstep(.99972,.99984,sun));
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
    fragColor = vec4(sky(normalize(world.xyz/world.w-uCamPos)),1.);
}
"""
VERT_SEA = b"""
#version 330 core
layout(location=0) in vec2 aXZ;
uniform mat4 uViewProj;
uniform vec2 uCenter;
out vec3 vWorld;
""" + WAVES + b"""
void main() {
    vec2 p = aXZ + uCenter;
    vWorld = vec3(p.x, surface(p).x, p.y);
    gl_Position = uViewProj * vec4(vWorld,1.);
}
"""
FRAG_SEA = b"""
#version 330 core
in vec3 vWorld;
out vec4 fragColor;
uniform vec3 uCamPos;
uniform int uReefCount;
uniform bool uLagoon;
uniform vec3 uReefs[16];
""" + WAVES + SKY + b"""
void main() {
    vec2 p = vWorld.xz;
    vec3 view = normalize(uCamPos-vWorld);
    float distanceToEye = length(uCamPos-vWorld);
    vec3 s = surface(p);
    float fine = 1.-smoothstep(25.,100.,distanceToEye);
    vec2 ripples = vec2(sin(dot(p,vec2(5.,7.))-uTime*3.),
                        sin(dot(p,vec2(-8.,3.))-uTime*2.3));
    vec3 n = normalize(vec3(-s.y-.065*fine*ripples.x,1.,-s.z-.065*fine*ripples.y));
    float edge = 80.;
    for (int i=0; i<uReefCount; ++i) {
        vec2 d = p-uReefs[i].xy;
        float r = uReefs[i].z;
        float angle = atan(d.y,d.x);
        float shore = uLagoon ? 1.+.12*sin(3.*angle)+.07*cos(5.*angle) : 1.;
        edge = min(edge, length(d)-r*shore);
    }
    float depth = uLagoon ? mix(.28,4.1,smoothstep(-.1,8.,edge))
                          : mix(.24,8.5,smoothstep(-.1,7.,edge));
    vec3 ray = refract(-view,n,1./1.333);
    float path = depth/max(-ray.y,.17);
    vec2 bed = p+ray.xz*path;
    vec2 caustic = sin(bed*2.7+sin(bed.yx*2.1+uTime*.95));
    float lace = pow(1.-abs(caustic.x+caustic.y)*.5,7.);
    vec3 sand = vec3(.69,.83,.66)+.16*lace*fine;
    if (uLagoon) {
        vec2 flow = bed*.72 + .3*sin(bed.yx*.74+uTime*.43);
        vec2 cell = sin(flow*2.1 + sin(flow.yx*1.8-uTime*.36));
        float veins = pow(clamp(1.-abs(cell.x+cell.y),0.,1.),9.);
        sand = vec3(.62,.77,.60) + veins*vec3(.17,.21,.13)*fine;
    }
    vec3 deep = uLagoon ? vec3(.045,.50,.68) : vec3(.027,.40,.48);
    vec3 water = mix(deep,sand,exp(-path*vec3(.44,.22,.16)));
    float fresnel = .025+.975*pow(1.-clamp(dot(n,view),0.,1.),5.);
    vec3 reflection = reflect(-view,n);
    water = mix(water,sky(reflection),fresnel*.80);
    float glint = max(dot(n,normalize(view+uSunDir)),0.);
    if (uLagoon) {
        vec2 cell = floor(p*1.38);
        float noise = fract(sin(dot(cell,vec2(127.1,311.7)))*43758.5453);
        vec2 uv = abs(fract(p*1.38)-.5);
        float star = exp(-19.*length(uv)) + .43*exp(-55.*min(uv.x,uv.y)-8.*max(uv.x,uv.y));
        float flash = pow(.5+.5*sin(uTime*2.2+noise*45.),9.);
        water += vec3(.89,1.,1.)*(step(.94,noise)*star*flash*.85+.075*pow(glint,68.));
    } else {
        water += vec3(1.,.85,.59) * (1.25*pow(glint,480.)+.18*pow(glint,36.));
    }
    float foam = (1.-smoothstep(.03,.29,abs(edge+.11*sin(p.x*8.+p.y*5.-uTime*1.9))))*.52;
    foam += smoothstep(.245,.32,s.x)*.19;
    water = mix(water,vec3(.91,.99,.93),foam*(uLagoon ? .84 : fine));
    water = mix(water,sky(-view),1.-exp(-distanceToEye*(uLagoon ? .00085 : .0055)));
    fragColor = vec4(water,1.);
}
"""

VERT_ISLAND = b"""
#version 330 core
layout(location=0) in vec3 aPos;
layout(location=1) in vec3 aNormal;
layout(location=2) in vec3 aColor;
uniform mat4 uViewProj;
uniform float uScale;
uniform vec3 uBase;
out vec3 vNormalW;
out vec3 vColor;
out vec3 vWorld;
void main() {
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
out vec4 fragColor;
uniform vec3 uSunDir;
uniform vec3 uCamPos;
uniform vec3 uHighlight;
uniform float uHiAmount;
uniform float uRotY;
void main() {
    // rotate normal around Y for shading variety
    float c = cos(uRotY), s = sin(uRotY);
    vec3 nr = vec3(c * vNormalW.x + s * vNormalW.z, vNormalW.y,
                  -s * vNormalW.x + c * vNormalW.z);
    vec3 n = normalize(nr);
    float diff = max(dot(n, uSunDir), 0.0);
    float amb = 0.45 + 0.15 * n.y;
    vec3 col = vColor * (amb + 0.75 * diff);
    float rim = pow(1.-max(dot(n,normalize(uCamPos-vWorld)),0.),3.);
    col += vec3(.18,.14,.08)*rim*diff;
    col = mix(col, uHighlight, uHiAmount * 0.35);
    float d = length(vWorld - uCamPos);
    float fog = 1.0 - exp(-d * 0.010);
    col = mix(col, vec3(0.62, 0.80, 0.90), fog * 0.6);
    fragColor = vec4(col, 1.0);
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


class OceanRenderer:
    def __init__(self, width=1280, height=800):
        self.width, self.height = width, height
        self.win = None
        self._isl_gl: dict[str, tuple[list, list]] = {}

    # ---------------- lifecycle ----------------
    def init(self):
        """Создать НЕЗАВИСИМОЕ GLFW-окно (основной 3D-интерфейс)."""
        if not glfw.init():
            raise RuntimeError(
                "Не удалось инициализировать GLFW. Установите библиотеки:\n"
                "На EndeavourOS проверьте установку GLFW и доступность дисплея (X11/Wayland).")
        glfw.window_hint(glfw.CONTEXT_VERSION_MAJOR, 3)
        glfw.window_hint(glfw.CONTEXT_VERSION_MINOR, 3)
        glfw.window_hint(glfw.OPENGL_PROFILE, glfw.OPENGL_CORE_PROFILE)
        glfw.window_hint(glfw.SAMPLES, 4)
        self.win = glfw.create_window(self.width, self.height,
                                      "Ocean Notes — заметки-острова", None, None)
        if not self.win:
            glfw.terminate()
            raise RuntimeError("Не удалось создать окно")
        glfw.make_context_current(self.win)
        glfw.swap_interval(1)

        self.init_gl()

    def init_gl(self):
        """Compile and allocate in the current context, owned by GLFW or Qt."""
        self.prog_sky = compileProgram(compileShader(VERT_SKY, GL_VERTEX_SHADER),
                                       compileShader(FRAG_SKY, GL_FRAGMENT_SHADER))
        self.sky_vao = glGenVertexArrays(1)
        for name in ("uInvViewProj", "uCamPos", "uSunDir"):
            setattr(self, "sky_" + name, glGetUniformLocation(self.prog_sky, name))
        self.prog_sea = compileProgram(compileShader(VERT_SEA, GL_VERTEX_SHADER),
                                       compileShader(FRAG_SEA, GL_FRAGMENT_SHADER))
        self.prog_isl = compileProgram(compileShader(VERT_ISLAND, GL_VERTEX_SHADER),
                                       compileShader(FRAG_ISLAND, GL_FRAGMENT_SHADER))
        self._build_sea_grid()
        glEnable(GL_DEPTH_TEST)
        glEnable(GL_MULTISAMPLE)
        glCullFace(GL_BACK)

        for name in ("uViewProj", "uTime", "uCamPos", "uSunDir",
                     "uCenter", "uReefCount", "uReefs[0]", "uLagoon"):
            setattr(self, "sea_" + name.split("[")[0],
                    glGetUniformLocation(self.prog_sea, name.encode()))
        for name in ("uViewProj", "uScale", "uBase", "uSunDir", "uCamPos",
                     "uHighlight", "uHiAmount", "uRotY"):
            setattr(self, "isl_" + name,
                    glGetUniformLocation(self.prog_isl, name.encode()))

    def _build_sea_grid(self):
        """Сетка океана из независимых треугольников (без индексов)."""
        t = np.linspace(-1., 1., 221, dtype=np.float32)
        xs = 36. * t + 584. * t**5
        X, Z = np.meshgrid(xs, xs)
        gx, gz = X.shape
        i0 = np.arange(gx - 1)[:, None]
        j0 = np.arange(gz - 1)[None, :]
        a = (i0, j0)
        b = (i0 + 1, j0)
        c = (i0 + 1, j0 + 1)
        d = (i0, j0 + 1)

        def P(idx):
            return np.stack([X[idx], Z[idx]], axis=-1)

        tris = np.stack([P(a), P(c), P(b), P(a), P(d), P(c)], axis=2)
        self.sea_verts = tris.reshape(-1, 2)
        self.sea_count = len(self.sea_verts)
        self.sea_vao = glGenVertexArrays(1)
        self.sea_vbo = glGenBuffers(1)
        glBindVertexArray(self.sea_vao)
        glBindBuffer(GL_ARRAY_BUFFER, self.sea_vbo)
        glBufferData(GL_ARRAY_BUFFER, self.sea_verts, GL_STATIC_DRAW)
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
        for iid, meshes in island_meshes.items():
            if iid in self._isl_gl:
                continue
            entries = []
            for (V, N, C) in meshes:
                if len(V) == 0:
                    continue
                vao = glGenVertexArrays(1)
                vbos = []
                glBindVertexArray(vao)
                for arr, idx in ((V, 0), (N, 1), (C, 2)):
                    vbo = glGenBuffers(1)
                    glBindBuffer(GL_ARRAY_BUFFER, vbo)
                    glBufferData(GL_ARRAY_BUFFER,
                                 np.ascontiguousarray(arr), GL_STATIC_DRAW)
                    glEnableVertexAttribArray(idx)
                    set_vertex_attribute(idx, 3, GL_FLOAT, GL_FALSE, 0, None)
                    vbos.append(vbo)
                glBindVertexArray(0)
                entries.append((vao, len(V), vbos))
            self._isl_gl[iid] = (meshes, entries)

    # ---------------- frame ----------------
    def render(self, time_s, cam_eye, cam_target, islands, selected_id,
               scale_map, rot_map, highlight_ids=(), *, lagoon=False):
        glClearColor(0.55, 0.75, 0.88, 1.0)
        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)

        vp = (perspective(math.radians(55), self.width / max(self.height, 1),
                          0.1, 850.0)
              @ look_at(cam_eye, cam_target, (0, 1, 0)))
        sun = np.array([-0.42, 0.86, -0.29] if lagoon else [-0.56, 0.11, -0.82], dtype=np.float32)
        sun /= np.linalg.norm(sun)

        glDisable(GL_DEPTH_TEST)
        glDisable(GL_CULL_FACE)
        glUseProgram(self.prog_sky)
        glUniformMatrix4fv(self.sky_uInvViewProj, 1, GL_FALSE, np.linalg.inv(vp).T.copy())
        glUniform3f(self.sky_uCamPos, *cam_eye)
        glUniform3f(self.sky_uSunDir, *sun)
        glBindVertexArray(self.sky_vao)
        glDrawArrays(GL_TRIANGLES, 0, 3)

        glEnable(GL_DEPTH_TEST)
        glUseProgram(self.prog_sea)
        vp_gl = vp.T.copy()
        glUniformMatrix4fv(self.sea_uViewProj, 1, GL_FALSE, vp_gl)
        glUniform1i(self.sea_uLagoon, lagoon)
        glUniform1f(self.sea_uTime, time_s)
        glUniform3f(self.sea_uCamPos, *cam_eye)
        glUniform3f(self.sea_uSunDir, *sun)
        glUniform2f(self.sea_uCenter, round(cam_eye[0]), round(cam_eye[2]))
        nearby = sorted(islands, key=lambda i: math.hypot(i["x"]-cam_eye[0], i["z"]-cam_eye[2]))[:16]
        reefs = [(i["x"], i["z"], scale_map.get(i["id"], 1.6)*.98) for i in nearby]
        glUniform1i(self.sea_uReefCount, len(reefs))
        if reefs:
            glUniform3fv(self.sea_uReefs, len(reefs), np.asarray(reefs, dtype=np.float32))
        glBindVertexArray(self.sea_vao)
        glDrawArrays(GL_TRIANGLES, 0, self.sea_count)

        # ---- islands ----
        glEnable(GL_CULL_FACE)
        glUseProgram(self.prog_isl)
        glUniformMatrix4fv(self.isl_uViewProj, 1, GL_FALSE, vp_gl)
        glUniform3f(self.isl_uSunDir, *sun)
        glUniform3f(self.isl_uCamPos, *cam_eye)
        hi = np.array([1.0, 0.9, 0.45], dtype=np.float32)
        glUniform3f(self.isl_uHighlight, *hi)
        for isl in islands:
            cached = self._isl_gl.get(isl["id"])
            if not cached:
                continue
            s = scale_map.get(isl["id"], 1.6)
            bob = math.sin(time_s * 0.9 + isl["x"] * 0.7 + isl["z"] * 0.5) * 0.03
            glUniform1f(self.isl_uScale, s)
            glUniform3f(self.isl_uBase, isl["x"], bob - 0.05, isl["z"])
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

    def should_close(self):
        return glfw.window_should_close(self.win)

    def swap(self):
        glfw.swap_buffers(self.win)

    def poll(self):
        glfw.poll_events()

    def destroy(self):
        if self.win:
            glfw.destroy_window(self.win)
            self.win = None
        glfw.terminate()
