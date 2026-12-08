"""Actual Potrace curves, using WASM in the browser or a system libpotrace.

Brightness and bitmap row order follow Inkscape's single-scan brightness cutoff.
No raster smoothing, thinning, morphology, or polyline fitting is performed here.
"""
import ctypes as C
import ctypes.util
import os
import json
import sys
from functools import lru_cache

import numpy as np


def brightness_mask(image, cutoff):
    # Inkscape gdkPixbufToGrayMap uses the sum of RGB, with integer alpha / 256.
    rgba = np.asarray(image.convert('RGBA'))
    alpha = rgba[:, :, 3]
    brightness = rgba[:, :, :3].sum(axis=2, dtype=np.uint32)
    brightness *= alpha
    brightness //= 256
    brightness += 3 * (255 - alpha.astype(np.uint32))
    return brightness < 3 * float(cutoff) * 256


class _Point(C.Structure):
    _fields_ = [('x', C.c_double), ('y', C.c_double)]


class _Curve(C.Structure):
    _fields_ = [('n', C.c_int), ('tag', C.POINTER(C.c_int)), ('c', C.POINTER(_Point * 3))]


class _Path(C.Structure):
    pass


_Path._fields_ = [('area', C.c_int), ('sign', C.c_int), ('curve', _Curve),
                 ('next', C.POINTER(_Path)), ('childlist', C.POINTER(_Path)),
                 ('sibling', C.POINTER(_Path)), ('priv', C.c_void_p)]


class _State(C.Structure):
    _fields_ = [('status', C.c_int), ('plist', C.POINTER(_Path)), ('priv', C.c_void_p)]


class _Bitmap(C.Structure):
    _fields_ = [('w', C.c_int), ('h', C.c_int), ('dy', C.c_int), ('map', C.POINTER(C.c_ulong))]


class _Params(C.Structure):
    # Prefix of potrace_param_t. The library allocates/initializes the whole struct,
    # including the trailing progress callback; we only change these public fields.
    _fields_ = [('turdsize', C.c_int), ('turnpolicy', C.c_int), ('alphamax', C.c_double),
                 ('opticurve', C.c_int), ('opttolerance', C.c_double)]


@lru_cache(maxsize=1)
def native_library():
    candidates = [os.environ.get('PHOTO_INK_POTRACE_LIBRARY'), C.util.find_library('potrace'),
                  '/Applications/Inkscape.app/Contents/Resources/lib/libpotrace.0.dylib']
    for candidate in filter(None, candidates):
        try:
            lib = C.CDLL(candidate)
        except OSError:
            continue
        lib.potrace_param_default.restype = C.POINTER(_Params)
        lib.potrace_param_free.argtypes = [C.POINTER(_Params)]
        lib.potrace_param_free.restype = None
        lib.potrace_trace.argtypes = [C.POINTER(_Params), C.POINTER(_Bitmap)]
        lib.potrace_trace.restype = C.POINTER(_State)
        lib.potrace_state_free.argtypes = [C.POINTER(_State)]
        lib.potrace_state_free.restype = None
        return lib
    raise RuntimeError('Brightness cutoff needs libpotrace in the notebook. Use the browser studio '
                       '(Potrace is included), install libpotrace, or set PHOTO_INK_POTRACE_LIBRARY.')


def native_trace(mask, turdsize=2, alphamax=1, opticurve=True, opttolerance=.2):
    lib = native_library()
    h, w = mask.shape
    word_bytes = C.sizeof(C.c_ulong)
    dy = (w + word_bytes * 8 - 1) // (word_bytes * 8)
    padded = np.pad(mask, ((0, 0), (0, dy * word_bytes * 8 - w)))
    words = np.packbits(padded, axis=1).view(f'>u{word_bytes}').astype(f'u{word_bytes}')
    bitmap = _Bitmap(w, h, dy, words.ctypes.data_as(C.POINTER(C.c_ulong)))
    params, state = lib.potrace_param_default(), None
    if not params:
        raise MemoryError('Potrace could not allocate its settings.')
    try:
        params.contents.turdsize = int(turdsize)
        params.contents.turnpolicy = 4
        params.contents.alphamax = float(alphamax)
        params.contents.opticurve = int(opticurve)
        params.contents.opttolerance = float(opttolerance)
        state = lib.potrace_trace(params, C.byref(bitmap))
        if not state or state.contents.status:
            raise RuntimeError('Potrace could not finish this bitmap.')
        curves, path = [], state.contents.plist
        while path:
            c = path.contents.curve
            start = c.c[c.n - 1][2]
            vertices, codes = [[start.x, start.y]], [1]
            for i in range(c.n):
                points = c.c[i]
                indices, code = ((1, 2), 2) if c.tag[i] == 2 else ((0, 1, 2), 4)
                vertices.extend([[points[j].x, points[j].y] for j in indices])
                codes.extend([code] * len(indices))
            vertices.append(vertices[0])
            codes.append(79)
            curves.append((np.asarray(vertices), np.asarray(codes, dtype=np.uint8)))
            path = path.contents.next
        return curves
    finally:
        if state:
            lib.potrace_state_free(state)
        lib.potrace_param_free(params)


def trace(mask, turdsize=2, alphamax=1, opticurve=True, opttolerance=.2):
    if sys.platform == 'emscripten':
        from potrace_web import trace as wasm_trace
        h, w = mask.shape
        result = wasm_trace(mask.astype(np.uint8).tobytes(), w, h,
                            int(turdsize), float(alphamax), int(opticurve), float(opttolerance))
        return [(np.asarray(v), np.asarray(c, dtype=np.uint8)) for v, c in json.loads(result)]
    return native_trace(mask, turdsize, alphamax, opticurve, opttolerance)
