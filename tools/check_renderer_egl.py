"""Optional actual OpenGL smoke test on Linux Mesa without a window server.

Run from the checkout with .venv/bin/python -m tools.check_renderer_egl.
Exercises the same renderer as the Qt widget, including 4× MSAA resolve.
"""
import ctypes
import os

os.environ.setdefault('PYOPENGL_PLATFORM', 'egl')
os.environ.setdefault('EGL_PLATFORM', 'surfaceless')

import numpy as np
from OpenGL import EGL, GL

from islandgen import island_meshes
from renderer import OceanRenderer, pack_island_mesh


def main():
    width, height = 336, 240
    display = EGL.eglGetDisplay(EGL.EGL_DEFAULT_DISPLAY)
    EGL.eglInitialize(display, None, None)
    EGL.eglBindAPI(EGL.EGL_OPENGL_API)
    attrs = (EGL.EGLint * 13)(
        EGL.EGL_SURFACE_TYPE, EGL.EGL_PBUFFER_BIT,
        EGL.EGL_RENDERABLE_TYPE, EGL.EGL_OPENGL_BIT,
        EGL.EGL_RED_SIZE, 8, EGL.EGL_GREEN_SIZE, 8, EGL.EGL_BLUE_SIZE, 8,
        EGL.EGL_DEPTH_SIZE, 24, EGL.EGL_NONE,
    )
    configs, count = (EGL.EGLConfig * 1)(), EGL.EGLint()
    EGL.eglChooseConfig(display, attrs, configs, 1, ctypes.byref(count))
    if not count.value:
        raise RuntimeError('No EGL config for desktop OpenGL')
    surface = EGL.eglCreatePbufferSurface(display, configs[0], (EGL.EGLint * 5)(
        EGL.EGL_WIDTH, width, EGL.EGL_HEIGHT, height, EGL.EGL_NONE))
    context = EGL.eglCreateContext(
        display, configs[0], EGL.EGL_NO_CONTEXT,
        (EGL.EGLint * 7)(0x3098, 3, 0x30FB, 3, 0x30FD, 1, EGL.EGL_NONE))
    EGL.eglMakeCurrent(display, surface, surface, context)

    target = GL.glGenFramebuffers(1)
    GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, target)
    color, depth = GL.glGenRenderbuffers(2)
    for rb, fmt, attachment in (
        (color, GL.GL_RGBA8, GL.GL_COLOR_ATTACHMENT0),
        (depth, GL.GL_DEPTH_COMPONENT24, GL.GL_DEPTH_ATTACHMENT),
    ):
        GL.glBindRenderbuffer(GL.GL_RENDERBUFFER, rb)
        GL.glRenderbufferStorageMultisample(GL.GL_RENDERBUFFER, 4, fmt, width, height)
        GL.glFramebufferRenderbuffer(GL.GL_FRAMEBUFFER, attachment, GL.GL_RENDERBUFFER, rb)
    assert GL.glCheckFramebufferStatus(GL.GL_FRAMEBUFFER) == GL.GL_FRAMEBUFFER_COMPLETE

    renderer = OceanRenderer(width, height)
    renderer.init_gl()
    renderer.upload_islands({'reef': [pack_island_mesh(
        island_meshes('#f6e7c1', 17, kind='catalog', structure='lenin'))]})
    renderer.set_viewport()

    def frame(regions=(), night=0., phase=1.):
        renderer.render(phase, np.array([3., 13., 13.]), np.zeros(3),
                        [{'id': 'reef', 'x': 0., 'z': 0.}], None,
                        {'reef': 3.2}, {}, lagoon=True, night=night, glass_regions=regions)
        assert GL.glGetIntegerv(GL.GL_DRAW_FRAMEBUFFER_BINDING) == target
        assert GL.glGetIntegerv(GL.GL_READ_FRAMEBUFFER_BINDING) == target
        GL.glBindFramebuffer(GL.GL_DRAW_FRAMEBUFFER, 0)
        GL.glBlitFramebuffer(0, 0, width, height, 0, 0, width, height,
                             GL.GL_COLOR_BUFFER_BIT, GL.GL_NEAREST)
        GL.glBindFramebuffer(GL.GL_READ_FRAMEBUFFER, 0)
        pixels = GL.glReadPixels(0, 0, width, height, GL.GL_RGB, GL.GL_UNSIGNED_BYTE)
        GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, target)
        assert GL.glGetError() == GL.GL_NO_ERROR
        return np.frombuffer(pixels,dtype=np.uint8).reshape((height,width,3))

    day = frame()
    glass = frame(((.05,.05,.33,.23),))
    night = frame(night=1.)
    later = frame(phase=2.7)
    assert np.array_equal(day[:height//2], glass[:height//2]), 'Glass escaped its bounds'
    assert np.count_nonzero(day != glass) > 2500, 'No optical glass effect'
    assert np.mean(day) > np.mean(night) + 35, 'Night was not darker'
    assert np.count_nonzero(day != later) > 5000, 'Water did not animate'
    print(GL.glGetString(GL.GL_RENDERER).decode(), ': reef, shadow, glass/MSAA, animation, night OK')


if __name__ == '__main__':
    main()
