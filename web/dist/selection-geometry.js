/* Geometry for selecting whole marks, never trimming or moving their source paths. */
function overlaps(a,b) {return a[0]<=b[2] && a[2]>=b[0] && a[1]<=b[3] && a[3]>=b[1];}

export function segmentInBox(ax,ay,bx,by,box) {
  let low=0,high=1;
  for(const [a,delta,min,max] of [[ax,bx-ax,box[0],box[2]],[ay,by-ay,box[1],box[3]]]) {
    if(delta===0) {if(a<min || a>max)return false;continue;}
    const first=(min-a)/delta,last=(max-a)/delta;
    low=Math.max(low,Math.min(first,last));high=Math.min(high,Math.max(first,last));
    if(low>high)return false;
  }
  return true;
}

function pointDistanceSquared(px,py,ax,ay,bx,by) {
  const dx=bx-ax,dy=by-ay,length=dx*dx+dy*dy;
  const t=length ? Math.max(0,Math.min(1,((px-ax)*dx+(py-ay)*dy)/length)) : 0;
  return (px-ax-t*dx)**2+(py-ay-t*dy)**2;
}

function segmentDistanceSquared(ax,ay,bx,by,cx,cy,dx,dy) {
  const abx=bx-ax,aby=by-ay,cdx=dx-cx,cdy=dy-cy,denom=abx*cdy-aby*cdx;
  if(denom!==0) {
    const t=((cx-ax)*cdy-(cy-ay)*cdx)/denom,u=((cx-ax)*aby-(cy-ay)*abx)/denom;
    if(t>=0 && t<=1 && u>=0 && u<=1)return 0;
  }
  return Math.min(pointDistanceSquared(ax,ay,cx,cy,dx,dy),pointDistanceSquared(bx,by,cx,cy,dx,dy),
    pointDistanceSquared(cx,cy,ax,ay,bx,by),pointDistanceSquared(dx,dy,ax,ay,bx,by));
}

function segments(candidate,hit) {
  const {points,connected=true}=candidate;
  for(let i=0;i<points.length;i+=2) {
    const end=connected && i+3<points.length ? i+2 : i;
    if(hit(points[i],points[i+1],points[end],points[end+1]))return true;
  }
  return false;
}

export function boxHits(candidates,start,end) {
  const box=[Math.min(start.x,end.x),Math.min(start.y,end.y),Math.max(start.x,end.x),Math.max(start.y,end.y)];
  return candidates.filter(candidate=>overlaps(candidate.bounds,box) &&
    segments(candidate,(ax,ay,bx,by)=>segmentInBox(ax,ay,bx,by,box))).map(candidate=>candidate.index);
}

export function brushHits(candidates,start,end,radius) {
  const box=[Math.min(start.x,end.x)-radius,Math.min(start.y,end.y)-radius,Math.max(start.x,end.x)+radius,Math.max(start.y,end.y)+radius];
  return candidates.filter(candidate=>overlaps(candidate.bounds,box) &&
    segments(candidate,(ax,ay,bx,by)=>segmentDistanceSquared(ax,ay,bx,by,start.x,start.y,end.x,end.y)<=radius*radius)).map(candidate=>candidate.index);
}

export function applySelection(base,hits,remove=false) {
  const result=new Set(base);
  for(const index of hits) {if(remove)result.delete(index);else result.add(index);}
  return result;
}
