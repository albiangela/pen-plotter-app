/* Photo / Ink's adapter for unmodified Potrace 1.16. GPL-2.0-or-later. */
#include <stdlib.h>
#include "potracelib.h"
#include "bitmap.h"

potrace_state_t *trace_mask(const unsigned char *mask, int width, int height,
                           int speckles, double corners, int optimize, double tolerance) {
    potrace_bitmap_t *bitmap = bm_new(width, height);
    potrace_param_t *params = potrace_param_default();
    if (!bitmap || !params) {
        if (bitmap) bm_free(bitmap);
        if (params) potrace_param_free(params);
        return NULL;
    }
    bm_clear(bitmap, 0);
    /* Inkscape puts row y directly into bitmap row y (coordinates remain y-down). */
    for (int y=0; y<height; y++)
        for (int x=0; x<width; x++)
            BM_UPUT(bitmap, x, y, mask[y * width + x] != 0);
    params->turdsize = speckles;
    params->turnpolicy = POTRACE_TURNPOLICY_MINORITY;
    params->alphamax = corners;
    params->opticurve = optimize;
    params->opttolerance = tolerance;
    potrace_state_t *state = potrace_trace(params, bitmap);
    bm_free(bitmap);
    potrace_param_free(params);
    if (state && state->status != POTRACE_STATUS_OK) {
        potrace_state_free(state);
        return NULL;
    }
    return state;
}
potrace_path_t *trace_paths(potrace_state_t *state) { return state->plist; }
potrace_path_t *path_next(potrace_path_t *path) { return path->next; }
int path_length(potrace_path_t *path) { return path->curve.n; }
int *path_tags(potrace_path_t *path) { return path->curve.tag; }
potrace_dpoint_t *path_points(potrace_path_t *path) { return &path->curve.c[0][0]; }
