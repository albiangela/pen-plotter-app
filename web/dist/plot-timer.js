/* The helper owns the clock; refreshing or hiding the tab cannot reset it. */
export function formatDuration(seconds, roundUp=false) {
  if (!Number.isFinite(seconds) || seconds<0) return '—';
  const total=roundUp ? Math.ceil(seconds) : Math.floor(seconds);
  const hours=Math.floor(total/3600), minutes=Math.floor(total/60)%60, rest=total%60;
  return `${hours ? hours+':'+String(minutes).padStart(2,'0') : String(minutes).padStart(2,'0')}:${String(rest).padStart(2,'0')}`;
}

export function formatEstimate(seconds) {
  if (!Number.isFinite(seconds) || seconds<0) return '—';
  const total=Math.round(seconds);
  const hours=Math.floor(total/3600), minutes=Math.floor(total/60)%60, rest=total%60;
  const parts=[];
  if (hours) parts.push(`${hours} h`);
  if (minutes) parts.push(`${minutes} min`);
  if (rest || !parts.length) parts.push(`${rest} s`);
  return parts.join(' ');
}

export function timerDisplay(job, operation) {
  const timing=job?.timing;
  if (!timing) return {elapsed:'—',remaining:'—',pass:'',note:'Timing is unavailable for this job. New jobs use the timer after the local helper is updated.'};
  const elapsed=(timing.partial ? '≥ ' : '')+formatDuration(timing.elapsed_seconds);
  const remaining=timing.over_estimate ? 'Over estimate' : Number.isFinite(timing.remaining_seconds) ?
    (timing.remaining_seconds>0 ? '~ ' : '')+formatDuration(timing.remaining_seconds,true) : '—';
  const notes=[];
  if (job.status==='completed') notes.push('Drawing finished.');
  else if (operation==='home') notes.push('Timer paused while returning home.');
  else if (job.status==='awaiting_pen') notes.push(job.index ? 'Timer paused for the pen change.' : 'Timer starts with the first pen pass.');
  else if (['paused','homed'].includes(job.status)) notes.push('Timer paused. Resume continues from the saved time.');
  else if (['failed','interrupted'].includes(job.status)) notes.push('Timer stopped. The drawing is unfinished.');
  else notes.push('Active plotting time; pauses and pen changes are excluded.');
  if (timing.partial) notes.push('Recovered time may be incomplete; elapsed is a lower bound.');
  else if (job.status!=='completed' && !['failed','interrupted'].includes(job.status)) {
    if (timing.over_estimate) notes.push('The estimate has been exceeded. Wait for the driver to confirm completion.');
    else if (!timing.has_estimate) notes.push('Use Estimate before Send for a remaining-time estimate.');
    else notes.push('Remaining time is approximate.');
  }
  const pass=job.passes.length>1 ? `Pen ${job.index+1} of ${job.passes.length} · ${timing.partial ? '≥ ' : ''}${formatDuration(timing.pass_elapsed_seconds)} elapsed`+
    (Number.isFinite(timing.pass_remaining_seconds) ? ` · ~ ${formatDuration(timing.pass_remaining_seconds,true)} remaining` : '') : '';
  return {elapsed,remaining,pass,note:notes.join(' ')};
}
