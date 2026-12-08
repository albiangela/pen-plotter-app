/* Actual Potrace 1.16. Input pixels and output coordinates use Inkscape's y-down
   row order. Return the original double-precision curves without SVG quantization. */
import createPotrace from './vendor/potrace/index.js';
let runtime;
export async function init() { runtime ||= await createPotrace(); }
export function trace(mask, width, height, speckles, corners, optimize, tolerance) {
  const pixels=mask.toJs ? mask.toJs() : mask;
  if(!runtime || !Number.isInteger(width) || !Number.isInteger(height) || width<1 || height<1
     || width*height>50000000 || pixels.length!==width*height) {
    throw new Error('Load a valid bitmap before tracing.');
  }
  const input=runtime._malloc(pixels.length);
  if(!input) throw new Error('Not enough memory to trace this image.');
  let state=0;
  try {
    runtime.HEAPU8.set(pixels,input);
    state=runtime._trace_mask(input,width,height,speckles,corners,optimize,tolerance);
    if(!state) throw new Error('Potrace could not finish this bitmap.');
    const curves=[];
    for(let path=runtime._trace_paths(state);path;path=runtime._path_next(path)) {
      const n=runtime._path_length(path), tags=runtime._path_tags(path)/4;
      const points=runtime._path_points(path)/8, heap=runtime.HEAPF64;
      const point=(i,j)=>[heap[points+i*6+j*2],heap[points+i*6+j*2+1]];
      const vertices=[point(n-1,2)], codes=[1];
      for(let i=0;i<n;i++) {
        const corner=runtime.HEAP32[tags+i]===2;
        for(let j=corner?1:0;j<3;j++){vertices.push(point(i,j));codes.push(corner?2:4);}
      }
      vertices.push(vertices[0]);codes.push(79);
      curves.push([vertices,codes]);
    }
    return JSON.stringify(curves);
  } finally {
    if(state) runtime._potrace_state_free(state);
    runtime._free(input);
  }
}
