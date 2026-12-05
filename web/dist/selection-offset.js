/* Convert page millimetres through the SVG's actual viewBox/transform mapping. */
export function offsetVector(matrix,pixelsPerMm,x,y) {
  if(![x,y].every(value=>Number.isFinite(value) && Math.abs(value)<=50))throw new Error('Enter X and Y offsets between −50 and +50 mm.');
  const {a,b,c,d}=matrix,det=a*d-b*c;
  if(![a,b,c,d,pixelsPerMm,det].every(Number.isFinite) || pixelsPerMm<=0 || Math.abs(det)<1e-12)throw new Error('Open the drawing preview before applying an offset.');
  const dx=x*pixelsPerMm,dy=y*pixelsPerMm;
  return {x:Number(((d*dx-c*dy)/det).toFixed(9)),y:Number(((a*dy-b*dx)/det).toFixed(9))};
}

export function offsetFits(bounds,x,y,width,height) {
  // SVG points may use float32; allow submicron noise from the browser's matrices.
  const epsilon=1e-4;
  return bounds[0]+x>=-epsilon && bounds[1]+y>=-epsilon && bounds[2]+x<=width+epsilon && bounds[3]+y<=height+epsilon;
}

export function offsetLabel(x,y) {
  const signed=value=>`${value>0 ? '+' : ''}${Number(value.toFixed(3))}`;
  return `X ${signed(x)} mm · Y ${signed(y)} mm`;
}
