#!/bin/sh
# Build with Emscripten 4.0.21. Output embeds WASM; no runtime network dependency.
set -eu
cd "$(dirname "$0")"
build_dir=$(mktemp -d)
trap 'rm -rf "$build_dir"' EXIT
tar -xzf source.tar.gz -C "$build_dir"
potrace_src="$build_dir/potrace-1.16/src"
emcc "$potrace_src/potracelib.c" "$potrace_src/trace.c" "$potrace_src/curve.c" \
  "$potrace_src/decompose.c" bridge.c -I "$potrace_src" \
  '-DVERSION="1.16"' -DHAVE_INTTYPES_H=1 -O2 \
  -sMODULARIZE=1 -sEXPORT_ES6=1 -sSINGLE_FILE=1 -sALLOW_MEMORY_GROWTH=1 \
  -sFILESYSTEM=0 -sENVIRONMENT=web,worker,node \
  '-sEXPORTED_FUNCTIONS=["_trace_mask","_trace_paths","_path_next","_path_length","_path_tags","_path_points","_potrace_state_free","_malloc","_free"]' \
  '-sEXPORTED_RUNTIME_METHODS=["HEAPU8","HEAP32","HEAPF64"]' \
  -o index.js
