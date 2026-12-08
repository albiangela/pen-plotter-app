"""Local AxiDraw A4/A3 jobs. `estimate` is simulation; `plot` moves hardware.

Uses the official pyaxidraw SVG API. No HTTP service or public device endpoint.
One process owns the local device lock. Artwork and resume state stay under
~/.photo-ink, never in the public repository.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
import re
import threading
from types import SimpleNamespace
import uuid
import xml.etree.ElementTree as ET


@dataclass(frozen=True)
class Machine:
    """Driver settings; origin is an already-applied physical offset from machine home."""
    model: str = 'A4'
    port: str | None = None
    speed_pendown: int = 25
    speed_penup: int = 75
    pen_pos_up: int = 60
    pen_pos_down: int = 30
    distance_scale: float = 1.0
    origin_x_mm: float = 0.0
    origin_y_mm: float = 0.0

    def validate(self):
        if self.model not in ('A4', 'A3'):
            raise ValueError('Choose the A4 or A3 machine model.')
        for name in ('speed_pendown', 'speed_penup'):
            value = getattr(self, name)
            if not isinstance(value, int) or not 1 <= value <= 100:
                raise ValueError(f'{name} must be an integer from 1 to 100 (driver percent).')
        for name in ('pen_pos_up', 'pen_pos_down'):
            value = getattr(self, name)
            if not isinstance(value, int) or not 0 <= value <= 100:
                raise ValueError(f'{name} must be an integer from 0 to 100.')
        if self.pen_pos_up == self.pen_pos_down:
            raise ValueError('Choose different pen-up and pen-down positions. Either numeric order is supported.')
        if (isinstance(self.distance_scale, bool) or not isinstance(self.distance_scale, (int, float)) or
                not math.isfinite(self.distance_scale) or not .5 <= self.distance_scale <= 2):
            raise ValueError('Distance calibration must be from 50% to 200% (scale 0.5 to 2).')
        for value, limit in zip((self.origin_x_mm, self.origin_y_mm), self.travel_mm):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value < limit:
                raise ValueError('The starting offset must be finite, nonnegative, and inside the machine travel.')

    @property
    def travel_mm(self):
        return (300, 218) if self.model == 'A4' else (430, 297)


def validate_svg(svg, machine):
    machine.validate()
    if len(svg.encode('utf-8')) > 32 * 1024 * 1024:
        raise ValueError('SVG exceeds the 32 MB local job limit.')
    if '<!DOCTYPE' in svg.upper() or '<!ENTITY' in svg.upper():
        raise ValueError('Use a self-contained SVG without document types or entities.')
    root = ET.fromstring(svg)
    if root.tag != '{http://www.w3.org/2000/svg}svg':
        raise ValueError('Expected an SVG document.')
    dimensions = []
    for key in ('width', 'height'):
        match = re.fullmatch(r'\s*(\d+(?:\.\d+)?)mm\s*', root.get(key, ''))
        if not match:
            raise ValueError('Export the SVG with width and height in millimetres.')
        dimensions.append(float(match[1]))
    limits = (218, 300) if machine.model == 'A4' else (297, 430)
    if any(not math.isfinite(n) or n <= 0 or n > limit + 0.01
           for n, limit in zip(sorted(dimensions), limits)):
        raise ValueError(f'The SVG page exceeds the nominal {machine.model} area; export a smaller page.')
    # Portrait documents are rotated by the driver; offsets are in machine axes.
    footprint = sorted(dimensions, reverse=True)
    if any(size + offset > limit + .01 for size, offset, limit in
           zip(footprint, (machine.origin_x_mm, machine.origin_y_mm), machine.travel_mm)):
        raise ValueError('The page plus starting offset exceeds the machine travel. Reduce the offset or choose a smaller paper size.')
    for node in root.iter():
        if node.tag.rsplit('}', 1)[-1] in ('image', 'script', 'foreignObject'):
            raise ValueError('Use vector paths and circles, without embedded images or scripts.')
        if any(key.rsplit('}', 1)[-1] == 'href' for key in node.attrib):
            raise ValueError('Resolve linked SVG content before plotting.')


def official_driver():
    try:
        from pyaxidraw import axidraw
    except ImportError as exc:
        raise RuntimeError('Install local support: python -m pip install -r requirements-axidraw.txt') from exc
    return axidraw.AxiDraw()


def prepare_driver(svg, machine, factory, *, preview=False, mode='plot'):
    machine.validate()
    ad = factory()
    ad.plot_setup(svg)
    ad.options.model = {'A4': 1, 'A3': 2}[machine.model]
    for key, value in asdict(machine).items():
        if key not in ('model', 'distance_scale', 'origin_x_mm', 'origin_y_mm') and value is not None:
            setattr(ad.options, key, value)
    if machine.distance_scale != 1 or machine.origin_x_mm or machine.origin_y_mm:
        # Driver defaults are a shared module: isolate each job's calibration.
        ad.params = SimpleNamespace(**vars(ad.params))
    if machine.distance_scale != 1:
        ad.params.native_res_factor *= machine.distance_scale
        for key in ('max_step_dist_lr', 'max_step_dist_hr'):
            setattr(ad.params, key, getattr(ad.params, key) / machine.distance_scale)
        # More steps/mm must not increase the existing motor step-rate/acceleration limits.
        for key in ('speed_lim_xy_lr', 'speed_lim_xy_hr', 'accel_rate', 'accel_rate_pu'):
            setattr(ad.params, key, getattr(ad.params, key) / max(1, machine.distance_scale))
    if machine.origin_x_mm or machine.origin_y_mm:
        suffix = 'V3A3' if machine.model == 'A3' else 'default'
        for axis, offset in (('x', machine.origin_x_mm), ('y', machine.origin_y_mm)):
            key = f'{axis}_travel_{suffix}'
            setattr(ad.params, key, getattr(ad.params, key) - offset / 25.4)
    ad.options.preview = preview
    ad.options.mode = mode
    ad.options.auto_rotate = True
    ad.options.reordering = 0  # preserve the reviewed pass order
    ad.options.report_time = False
    # Keep errors non-raising so a paused plot can return its updated SVG.
    for name in ('connect', 'button', 'keyboard', 'disconnect'):
        setattr(ad.errors, name, False)
    ad.keyboard_pause = not preview
    return ad


def estimate(svg, machine, factory=official_driver):
    validate_svg(svg, machine)
    ad = prepare_driver(svg, machine, factory, preview=True)
    ad.plot_run()
    if ad.errors.code:
        raise RuntimeError(f'AxiDraw estimation failed (code {ad.errors.code}).')
    return dict(model=machine.model, simulation=True, seconds=round(float(ad.time_estimate), 2),
                draw_m=round(float(ad.distance_pendown), 4), total_m=round(float(ad.distance_total), 4),
                pen_lifts=int(ad.pen_lifts))


@contextmanager
def device_lock(directory):
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / 'device.lock').open('a+b') as handle:
        # Windows locks also block reads from another handle. Inspect the size
        # without reading the locked byte, so contention reaches our lock error.
        handle.seek(0, 2)
        if handle.tell() == 0:
            handle.write(b'0'); handle.flush()
        handle.seek(0)
        try:
            if __import__('os').name == 'nt':
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError('Another Photo / Ink process owns the AxiDraw. Wait for it to finish.') from exc
        try:
            yield
        finally:
            if __import__('os').name == 'nt':
                handle.seek(0); msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def atomic_text(path, text):
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(text, encoding='utf-8')
    temporary.replace(path)


class Jobs:
    def __init__(self, directory=None, factory=official_driver, *, keyboard_pause=True,
                 pause_event=None, on_save=None):
        self.directory = Path(directory) if directory else Path.home() / '.photo-ink'
        self.factory = factory
        self.keyboard_pause = keyboard_pause
        self.pause_event = pause_event
        self.on_save = on_save

    def folder(self, job_id):
        if not re.fullmatch(r'[a-f0-9]{12}', job_id):
            raise ValueError('Use the job ID printed by the plot command.')
        return self.directory / 'jobs' / job_id

    def status(self, job_id):
        return json.loads((self.folder(job_id) / 'job.json').read_text(encoding='utf-8'))

    def save(self, job):
        atomic_text(self.folder(job['id']) / 'job.json', json.dumps(job, indent=2) + '\n')
        if self.on_save:
            self.on_save(dict(job))

    def start(self, svg, machine):
        validate_svg(svg, machine)
        with device_lock(self.directory):
            job = dict(id=uuid.uuid4().hex[:12], status='prepared', machine=asdict(machine), error_code=0)
            folder = self.folder(job['id']); folder.mkdir(parents=True)
            atomic_text(folder / 'source.svg', svg)
            self.save(job)
            return self._run(job, svg, 'plot')

    def continue_job(self, job_id, *, home=False):
        with device_lock(self.directory):
            job = self.status(job_id)
            if job['status'] not in ('paused', 'homed'):
                raise RuntimeError('Only a confirmed paused job can resume or return home. Inspect interrupted jobs first.')
            svg = (self.folder(job_id) / 'resume.svg').read_text(encoding='utf-8')
            return self._run(job, svg, 'res_home' if home else 'res_plot')

    def _run(self, job, svg, mode):
        machine = Machine(**job['machine'])
        ad = prepare_driver(svg, machine, self.factory, mode=mode)
        ad.keyboard_pause = self.keyboard_pause
        finished = threading.Event()
        relay = None
        if self.pause_event is not None:
            if (not callable(getattr(ad, 'transmit_pause_request', None)) or
                    not hasattr(ad, 'software_initiated_pause_event')):
                raise RuntimeError('This driver does not support the studio pause control. Update the official AxiDraw API.')
            def forward_pause():
                # plot_run initializes its event. Preserve requests made before it starts.
                while not finished.wait(.01):
                    if self.pause_event.is_set() and getattr(ad, 'software_initiated_pause_event', None) is not None:
                        ad.transmit_pause_request()
                        return
            relay = threading.Thread(target=forward_pause, daemon=True)
            relay.start()
        job['status'] = 'running'; self.save(job)
        print(f"Job {job['id']}: {mode}. Pause using the physical button or Ctrl-C.", flush=True)
        try:
            output = ad.plot_run(True)
            code = int(ad.errors.code)
            if output:
                atomic_text(self.folder(job['id']) / 'resume.svg', output)
            job['error_code'] = code
            if code in (102, 103) and output:
                job['status'] = 'paused'
            elif code == 0:
                if mode == 'res_home' and not output:
                    raise RuntimeError('The driver returned no updated home/resume data.')
                job['status'] = 'homed' if mode == 'res_home' else 'completed'
            else:
                job['status'] = 'interrupted' if code == 104 else 'failed'
            self.save(job)
            if job['status'] == 'completed':
                print('Pass completed. Wait for the raised pen to stop, then change pens before starting the next layer. Keep the paper and carriage fixed.', flush=True)
            return job
        except BaseException:
            job['status'] = 'interrupted'; self.save(job)
            raise
        finally:
            finished.set()
            if relay:
                relay.join(timeout=.2)

    def pen(self, machine, down=False):
        machine.validate()
        with device_lock(self.directory):
            ad = prepare_driver(None, machine, self.factory, mode='manual')
            ad.keyboard_pause = self.keyboard_pause
            ad.options.manual_cmd = 'lower_pen' if down else 'raise_pen'
            ad.plot_run()
            if ad.errors.code:
                raise RuntimeError(f'AxiDraw pen command failed (code {ad.errors.code}).')

    def move_origin(self, machine, x_mm, y_mm):
        """Move from a known origin to an absolute offset, with the pen raised.

        Caller tracks the physical reference. Manual walks themselves have no limits;
        validate both positions here and hold the device lock for the entire sequence.
        """
        machine.validate()
        target = Machine(**{**asdict(machine), 'origin_x_mm': x_mm, 'origin_y_mm': y_mm})
        target.validate()
        deltas = (x_mm - machine.origin_x_mm, y_mm - machine.origin_y_mm)
        if not any(deltas):
            return
        with device_lock(self.directory):
            commands = [('raise_pen', 0), ('walk_mmx', deltas[0]), ('walk_mmy', deltas[1])]
            for command, distance in commands:
                if command != 'raise_pen' and not distance:
                    continue
                ad = prepare_driver(None, machine, self.factory, mode='manual')
                ad.keyboard_pause = self.keyboard_pause
                ad.options.manual_cmd, ad.options.dist = command, distance
                ad.plot_run()
                if ad.errors.code:
                    raise RuntimeError(f'AxiDraw positioning stopped (code {ad.errors.code}). Restore the carriage to home and set zero again.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    for command in ('estimate', 'plot', 'pen-up', 'pen-down'):
        p = sub.add_parser(command)
        if command in ('estimate', 'plot'):
            p.add_argument('svg', type=Path)
        p.add_argument('--model', choices=('A4', 'A3'), default='A4')
        p.add_argument('--port')
        p.add_argument('--speed-pendown', type=int, default=25)
        p.add_argument('--speed-penup', type=int, default=75)
        p.add_argument('--pen-pos-up', type=int, default=60)
        p.add_argument('--pen-pos-down', type=int, default=30)
        p.add_argument('--distance-scale', type=float, default=1.0,
                       help='Motor distance calibration multiplier, e.g. 1.25 for 125%%; SVG sizes stay unchanged.')
    for command in ('resume', 'home', 'status'):
        sub.add_parser(command).add_argument('job_id')
    args = parser.parse_args()
    jobs = Jobs()
    try:
        if args.command in ('resume', 'home'):
            result = jobs.continue_job(args.job_id, home=args.command == 'home')
        elif args.command == 'status':
            result = jobs.status(args.job_id)
        else:
            machine = Machine(**{key: getattr(args, key, field.default) for key, field in Machine.__dataclass_fields__.items()})
            if args.command in ('pen-up', 'pen-down'):
                jobs.pen(machine, down=args.command == 'pen-down')
                result = dict(status='pen command completed')
            else:
                svg = args.svg.read_text(encoding='utf-8')
                result = estimate(svg, machine) if args.command == 'estimate' else jobs.start(svg, machine)
        print(json.dumps(result, indent=2))
        if result.get('status') in ('failed', 'interrupted'):
            parser.exit(1)
    except (ValueError, RuntimeError, OSError, ET.ParseError) as exc:
        parser.exit(1, f'{exc}\n')


if __name__ == '__main__':
    main()
