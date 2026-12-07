"""Persist active plotting time without including pauses or process downtime."""
import json
import math
from pathlib import Path
import threading
import time

from axidraw_job import atomic_text


class PlotTiming:
    def __init__(self, path, clock=time.monotonic):
        self.path, self.clock = Path(path), clock
        self.lock = threading.RLock()
        self.data = None
        self.started = None
        self.active_index = None
        try:
            data = json.loads(self.path.read_text(encoding='utf-8'))
            count = len(data['elapsed'])
            if (not isinstance(data['queue_id'], str) or not 1 <= count <= 4 or
                    len(data['estimates']) != count or
                    any(not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0
                        for value in data['elapsed']) or
                    any(value is not None and (not isinstance(value, (int, float)) or
                        not math.isfinite(value) or value < 0) for value in data['estimates'])):
                raise ValueError('Invalid timer checkpoint')
            self.data = data
            if data.get('running') is not None:
                # The last checkpoint is a lower bound. Never count offline wall-clock time.
                self.data.update(running=None, partial=True)
                self._save()
        except (OSError, ValueError, TypeError, KeyError):
            self.data = None

    def _save(self):
        try:
            atomic_text(self.path, json.dumps(self.data))
        except OSError:
            # Losing a timer checkpoint must never interrupt the physical plot.
            self.data['partial'] = True

    def reset(self, queue_id, count, estimates=None, *, partial=False):
        with self.lock:
            self.started = self.active_index = None
            estimates = estimates if estimates is not None and len(estimates) == count else [None]*count
            estimates = [float(value) if isinstance(value, (float, int)) and math.isfinite(value) and value >= 0 else None
                         for value in estimates]
            self.data = dict(queue_id=queue_id, elapsed=[0.0]*count, estimates=estimates,
                             running=None, partial=partial)
            self._save()

    def start(self, job):
        with self.lock:
            if not self.data or self.data['queue_id'] != job['id'] or len(self.data['elapsed']) != len(job['passes']):
                self.reset(job['id'], len(job['passes']), partial=True)
            if self.started is not None:
                raise RuntimeError('A plotting timer is already running.')
            self.active_index = job['index']
            self.started = self.clock()
            self.data['running'] = self.active_index
            self._save()

    def _accumulate(self):
        if self.started is not None:
            now = self.clock()
            self.data['elapsed'][self.active_index] += max(0, now-self.started)
            self.started = now

    def checkpoint(self):
        with self.lock:
            if self.started is not None:
                self._accumulate()
                self._save()

    def stop(self):
        with self.lock:
            if self.started is not None:
                self._accumulate()
                self.started = self.active_index = None
                self.data['running'] = None
                self._save()

    def snapshot(self, job):
        with self.lock:
            if not self.data or self.data['queue_id'] != job['id'] or len(self.data['elapsed']) != len(job['passes']):
                return None
            elapsed = list(self.data['elapsed'])
            if self.started is not None:
                elapsed[self.active_index] += max(0, self.clock()-self.started)
            remaining, over_estimate = [], False
            for index, item in enumerate(job['passes']):
                estimated = self.data['estimates'][index]
                if item['status'] == 'completed':
                    remaining.append(0.)
                elif estimated is None or self.data.get('partial') or job['status'] in ('failed', 'interrupted'):
                    remaining.append(None)
                elif elapsed[index] >= estimated and item['status'] != 'pending':
                    remaining.append(None)
                    over_estimate = True
                else:
                    remaining.append(max(0., estimated-elapsed[index]))
            index = job['index']
            return dict(elapsed_seconds=round(sum(elapsed), 2),
                        remaining_seconds=round(sum(remaining), 2) if all(value is not None for value in remaining) else None,
                        pass_elapsed_seconds=round(elapsed[index], 2), pass_remaining_seconds=remaining[index],
                        running=self.started is not None, partial=bool(self.data.get('partial')),
                        over_estimate=over_estimate,
                        has_estimate=all(value is not None for value in self.data['estimates']))
