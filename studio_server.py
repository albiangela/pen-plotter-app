"""Serve the local Photo / Ink studio and its AxiDraw controls on loopback only.

Run python studio_server.py, then open http://127.0.0.1:8766/.
No device is opened until a user starts a pass or uses a pen control.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
import importlib.util
import hashlib
import json
import mimetypes
from pathlib import Path
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit
import uuid
import xml.etree.ElementTree as ET

from axidraw_job import Jobs, Machine, atomic_text, device_lock, estimate, official_driver, validate_svg
from plot_timing import PlotTiming

DIST = Path(__file__).parent / 'web' / 'dist'
MAX_BODY = 36 * 1024 * 1024
ACTIVE = {'awaiting_pen', 'running', 'paused', 'homed'}


def device_info():
    installed = importlib.util.find_spec('pyaxidraw') is not None
    if not installed:
        return dict(driver=False, ports=[])
    from plotink.ebb_serial import listEBBports
    return dict(driver=True, ports=[dict(path=p[0], name=p[1]) for p in (listEBBports() or [])])


def validate_plan(data):
    if not isinstance(data, dict):
        raise ValueError('Expected a drawing and machine settings.')
    machine = Machine(**data.get('machine', {}))
    machine.validate()
    if machine.port is not None and (not isinstance(machine.port, str) or len(machine.port) > 250):
        raise ValueError('Choose a detected USB port.')
    passes = data.get('passes')
    if not isinstance(passes, list) or not 1 <= len(passes) <= 4:
        raise ValueError('Send between one and four pen passes.')
    frozen, layout = [], None
    for item in passes:
        if not isinstance(item, dict) or not isinstance(item.get('svg'), str):
            raise ValueError('Every pen pass needs an SVG.')
        validate_svg(item['svg'], machine)
        root = ET.fromstring(item['svg'])
        page = tuple(root.get(key) for key in ('width', 'height', 'viewBox'))
        if layout is not None and page != layout:
            raise ValueError('All pen passes must use the same page dimensions and viewBox.')
        if not any(n.tag.rsplit('}', 1)[-1] in ('path', 'polyline', 'polygon', 'circle', 'ellipse', 'rect', 'line') for n in root.iter()):
            raise ValueError('A pen pass contains no drawing geometry.')
        layout = page
        frozen.append(dict(name=str(item.get('name', 'Ink'))[:80], color=str(item.get('color', '#000000'))[:30],
                           svg=item['svg'], status='pending', job_id=None))
    return machine, frozen, str(data.get('title', 'Drawing'))[:120]


def plan_signature(machine, passes):
    settings = asdict(machine)
    settings.pop('port', None)  # Selecting a USB port does not change simulated duration.
    content = json.dumps([settings, [item['svg'] for item in passes]], sort_keys=True)
    return hashlib.sha256(content.encode()).hexdigest()


class Studio:
    def __init__(self, directory=None, factory=official_driver, devices=device_info):
        self.directory = Path(directory) if directory else Path.home() / '.photo-ink'
        self.directory.mkdir(parents=True, exist_ok=True)
        self.factory, self.devices = factory, devices
        self.lock = threading.RLock()
        self.pause_event = threading.Event()
        self.worker = None
        self.busy = False
        self.operation = None
        self.error = None
        self.estimation = None
        self.estimate_signature = None
        self.current = None
        self.timing = PlotTiming(self.directory / 'studio-timing.json')
        self.jobs = Jobs(self.directory, factory, keyboard_pause=False,
                         pause_event=self.pause_event, on_save=self._job_saved)
        self.state_file = self.directory / 'studio-current.json'
        self.project_file = self.directory / 'studio-project.json'
        self.calibration_file = self.directory / 'distance-calibration.json'
        self.positions_file = self.directory / 'starting-positions.json'
        self.positions = json.loads(self.positions_file.read_text(encoding='utf-8')) if self.positions_file.exists() else {}
        self.distance_scales = json.loads(self.calibration_file.read_text(encoding='utf-8')) if self.calibration_file.exists() else {}
        for scale in self.distance_scales.values():
            Machine(distance_scale=scale).validate()
        if self.state_file.exists():
            self.current = json.loads(self.state_file.read_text(encoding='utf-8'))
            if self.current and self.current['status'] == 'running':
                item = self.current['passes'][self.current['index']]
                try:
                    status = self.jobs.status(item['job_id'])['status'] if item['job_id'] else 'interrupted'
                except (ValueError, OSError):
                    status = 'interrupted'
                if status in ('completed', 'paused', 'homed'):
                    self._finished_pass(status)
                else:
                    item['status'] = self.current['status'] = 'interrupted'
                    self._persist()
        # A browser reload retains the reference. After a helper restart, an idle
        # carriage may have moved or lost power; only a saved active job can continue.
        for port, position in self.positions.items():
            if not (self.current and self.current['status'] in ('awaiting_pen', 'homed')
                    and self.current['machine']['port'] == port):
                position['known'] = False
        self._save_positions()

    def _save_positions(self):
        atomic_text(self.positions_file, json.dumps(self.positions, indent=2))

    def _set_position(self, machine, *, known):
        self.positions[machine.port] = dict(model=machine.model, distance_scale=machine.distance_scale,
            x_mm=machine.origin_x_mm, y_mm=machine.origin_y_mm, known=known, revision=uuid.uuid4().hex)
        self._save_positions()

    def _check_position(self, machine):
        position = self.positions.get(machine.port)
        if position is None and not (machine.origin_x_mm or machine.origin_y_mm):
            return  # Existing home-based workflows do not require manual positioning.
        if (not position or not position['known'] or position['model'] != machine.model
                or position['distance_scale'] != machine.distance_scale):
            raise RuntimeError('Starting position is unknown for this setup. Place the carriage at machine home and set zero.')
        if (abs(position['x_mm'] - machine.origin_x_mm) > .000001
                or abs(position['y_mm'] - machine.origin_y_mm) > .000001):
            raise RuntimeError('Move the pen to the drawing’s saved starting offset before sending or starting this job.')

    def _persist(self):
        atomic_text(self.state_file, json.dumps(self.current, indent=2))

    def _job_saved(self, job):
        with self.lock:
            if self.current and self.busy and self.operation in ('plot', 'resume', 'home'):
                item = self.current['passes'][self.current['index']]
                item['job_id'] = job['id']
                item['status'] = job['status']
                self._persist()

    def state(self):
        info = self.devices()
        with self.lock:
            connected = {port['path'] for port in info['ports']}
            lost = [port for port, position in self.positions.items() if position['known'] and port not in connected]
            for port in lost:
                self.positions[port]['known'] = False
                self.positions[port]['revision'] = uuid.uuid4().hex
            if lost:
                self._save_positions()
            current = None
            if self.current:
                current = {k: v for k, v in self.current.items() if k != 'passes'}
                current['passes'] = [{k: v for k, v in p.items() if k != 'svg'} for p in self.current['passes']]
                current['timing'] = self.timing.snapshot(self.current)
            # Return snapshots: the HTTP encoder runs outside this lock.
            return json.loads(json.dumps(dict(**info, busy=self.busy, operation=self.operation,
                                             pause_requested=self.pause_event.is_set() and self.busy,
                                             distance_scales=self.distance_scales,
                                             positions=self.positions,
                                             current=current, estimation=self.estimation, error=self.error)))

    def _idle(self):
        if self.busy:
            raise RuntimeError('The AxiDraw helper is busy. Wait or pause the current pass.')

    def artwork(self, queue_id, project=False):
        """Return the frozen source geometry without opening a device or altering the job."""
        with self.lock:
            if project and self.project_file.exists():
                return json.loads(self.project_file.read_text(encoding='utf-8'))
            if not self.current or self.current['id'] != queue_id:
                raise RuntimeError('This job is no longer current. Refresh and load it again.')
            return json.loads(json.dumps(dict(id=self.current['id'], title=self.current['title'],
                machine=self.current['machine'], passes=[{key: item[key] for key in ('name', 'color', 'svg')}
                                                        for item in self.current['passes']])))

    def _resolve_device(self, machine):
        info = self.devices()
        if not info['driver']:
            raise RuntimeError('Install the official driver with: python -m pip install -r requirements-axidraw.txt')
        ports = [p['path'] for p in info['ports']]
        if machine.port:
            if machine.port not in ports:
                raise RuntimeError('The selected AxiDraw USB device is not connected.')
            return machine
        if len(ports) != 1:
            raise RuntimeError('Connect one AxiDraw by USB, or select its port when several are connected.')
        return Machine(**{**asdict(machine), 'port': ports[0]})

    def calibrate(self, data):
        machine = Machine(**data.get('machine', {}))
        machine.validate()
        with self.lock:
            self._idle()
            if self.current and self.current['status'] in ACTIVE:
                raise RuntimeError('Finish or clear the current job before changing distance calibration.')
            machine = self._resolve_device(machine)
            position = self.positions.get(machine.port)
            if position and (not position['known'] or position['x_mm'] or position['y_mm']):
                raise RuntimeError('Return the carriage to zero before changing distance calibration.')
            scales = {**self.distance_scales, machine.port: machine.distance_scale}
            atomic_text(self.calibration_file, json.dumps(scales, indent=2))
            self.distance_scales = scales
            if position:
                self._set_position(Machine(**{**asdict(machine), 'origin_x_mm': 0, 'origin_y_mm': 0}), known=True)
            self.error = None

    def position(self, data, *, reference=False):
        machine = Machine(**data.get('machine', {}))
        machine.validate()
        with self.lock:
            self._idle()
            if self.current and self.current['status'] in ACTIVE:
                raise RuntimeError('Finish or clear the current job before moving its starting point.')
            machine = self._resolve_device(machine)
            if reference:
                if data.get('at_home') is not True:
                    raise ValueError('Confirm that the carriage is physically at the machine home corner.')
                self._set_position(Machine(**{**asdict(machine), 'origin_x_mm': 0, 'origin_y_mm': 0}), known=True)
                self.error = None
                return
            self._check_position(machine)
            current = self.positions.get(machine.port)
            if not current or data.get('revision') != current['revision']:
                raise RuntimeError('The starting position changed. Refresh its coordinates before moving again.')
            target = Machine(**{**asdict(machine), 'origin_x_mm': data.get('x_mm'), 'origin_y_mm': data.get('y_mm')})
            target.validate()
            if (target.origin_x_mm, target.origin_y_mm) == (machine.origin_x_mm, machine.origin_y_mm):
                return
            # Persist uncertainty before movement: a crash or partial two-axis move
            # must never be treated as an accurately reached target.
            self._set_position(machine, known=False)
            def work():
                self.jobs.move_origin(machine, target.origin_x_mm, target.origin_y_mm)
                with self.lock:
                    self._set_position(target, known=True)
            self._launch('position', work)

    def _launch(self, operation, work):
        self._idle()
        self.busy, self.operation, self.error = True, operation, None
        self.pause_event.clear()
        def run():
            try:
                work()
            except BaseException as exc:
                with self.lock:
                    self.error = str(exc) or type(exc).__name__
                    if self.current and self.current['status'] == 'running':
                        self.current['status'] = 'interrupted'
                        self._persist()
            finally:
                with self.lock:
                    self.busy, self.operation = False, None
        self.worker = threading.Thread(target=run, name='photo-ink-device')
        self.worker.start()

    def estimate(self, data):
        machine, passes, title = validate_plan(data)
        with self.lock:
            def work():
                results = [dict(name=p['name'], **estimate(p['svg'], machine, self.factory)) for p in passes]
                with self.lock:
                    self.estimation = dict(title=title, model=machine.model, passes=results,
                                           seconds=round(sum(p['seconds'] for p in results), 2))
                    self.estimate_signature = plan_signature(machine, passes)
            self._launch('estimate', work)

    def prepare(self, data):
        machine, passes, title = validate_plan(data)
        with self.lock:
            self._idle()
            if self.current and self.current['status'] != 'completed':
                raise RuntimeError('Finish or clear the current job before sending another drawing.')
            machine = self._resolve_device(machine)
            self._check_position(machine)
            self.current = dict(id=uuid.uuid4().hex[:12], title=title, machine=asdict(machine),
                                index=0, status='awaiting_pen', passes=passes)
            if data.get('source') != 'selection':
                atomic_text(self.project_file, json.dumps(self.artwork(self.current['id'])))
            estimates = None
            if self.estimation and self.estimate_signature == plan_signature(machine, passes):
                estimates = [item['seconds'] for item in self.estimation['passes']]
            self.timing.reset(self.current['id'], len(passes), estimates)
            self.error = None
            self._persist()

    def _finished_pass(self, status):
        item = self.current['passes'][self.current['index']]
        item['status'] = status
        if status == 'completed' and self.current['index'] + 1 < len(self.current['passes']):
            self.current['index'] += 1
            self.current['status'] = 'awaiting_pen'
        else:
            self.current['status'] = status
        machine = Machine(**self.current['machine'])
        if machine.port in self.positions or machine.origin_x_mm or machine.origin_y_mm:
            self._set_position(machine, known=status in ('completed', 'homed'))
        self._persist()

    def run_pass(self, queue_id, action='plot', *, pass_index):
        with self.lock:
            self._idle()
            if not self.current or self.current['id'] != queue_id:
                raise RuntimeError('This job is no longer current. Refresh the studio.')
            if type(pass_index) is not int or pass_index != self.current['index']:
                raise RuntimeError('The pen pass has changed. Check the current pen prompt before starting.')
            allowed = {'plot': ('awaiting_pen',), 'resume': ('paused', 'homed'), 'home': ('paused',)}
            if action not in allowed or self.current['status'] not in allowed[action]:
                raise RuntimeError('That action is not available in the current job state.')
            machine = self._resolve_device(Machine(**self.current['machine']))
            if action == 'plot':
                self._check_position(machine)
            item = dict(self.current['passes'][self.current['index']])
            self.current['status'] = 'running'
            self._persist()
            if machine.port in self.positions or machine.origin_x_mm or machine.origin_y_mm:
                self._set_position(machine, known=False)
            def work():
                finished = threading.Event()
                heartbeat = None
                try:
                    if action in ('plot', 'resume'):
                        with self.lock:
                            self.timing.start(self.current)
                        def checkpoint():
                            while not finished.wait(1):
                                self.timing.checkpoint()
                        heartbeat = threading.Thread(target=checkpoint, name='photo-ink-timer', daemon=True)
                        heartbeat.start()
                    result = self.jobs.start(item['svg'], machine) if action == 'plot' else self.jobs.continue_job(item['job_id'], home=action == 'home')
                finally:
                    finished.set()
                    if heartbeat and heartbeat.ident is not None:
                        heartbeat.join()
                    if action in ('plot', 'resume'):
                        self.timing.stop()
                with self.lock:
                    self._finished_pass(result['status'])
                    if result['status'] in ('failed', 'interrupted'):
                        self.error = f"AxiDraw stopped with code {result.get('error_code', 0)}. Inspect the machine before continuing."
            self._launch(action, work)

    def pause(self):
        with self.lock:
            if not self.busy or self.operation not in ('plot', 'resume', 'home'):
                raise RuntimeError('There is no moving plot to pause.')
            self.pause_event.set()

    def pen(self, data, down=False):
        machine = Machine(**data.get('machine', {}))
        machine.validate()
        with self.lock:
            if self.current and self.current['status'] in ACTIVE:
                raise RuntimeError('Pen calibration is available before preparing a job. Finish or clear the job first.')
            machine = self._resolve_device(machine)
            self._launch('pen-down' if down else 'pen-up', lambda: self.jobs.pen(machine, down=down))

    def clear(self, queue_id):
        with self.lock:
            self._idle()
            if not self.current or self.current['id'] != queue_id:
                raise RuntimeError('This job is no longer current.')
            if self.current['status'] == 'paused':
                raise RuntimeError('Return home before clearing a paused job.')
            self.current = None
            self.error = None
            self._persist()


class StudioServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port=8766, studio=None, dist=DIST):
        self.studio = studio or Studio()
        self.dist = Path(dist).resolve()
        self.token = secrets.token_urlsafe(32)
        super().__init__(('127.0.0.1', port), Handler)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass  # Avoid logging artwork, session tokens, or repeated polling requests.

    def reply(self, status, content, content_type='application/json'):
        raw = json.dumps(content).encode() if content_type == 'application/json' else content
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(raw)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Content-Security-Policy', "frame-ancestors 'none'")
        self.end_headers()
        try:
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def allowed(self, write=False):
        port = self.server.server_port
        host = self.headers.get('Host', '')
        if host not in (f'127.0.0.1:{port}', f'localhost:{port}'):
            return False
        origin = self.headers.get('Origin')
        if origin is not None and origin != f'http://{host}':
            return False
        if self.headers.get('Sec-Fetch-Site') == 'cross-site':
            return False
        if write:
            token = self.headers.get('X-Photo-Ink-Token', '')
            return (origin == f'http://{host}' and
                    self.headers.get('Content-Type', '').split(';')[0] == 'application/json' and
                    secrets.compare_digest(token, self.server.token))
        return True

    def do_GET(self):
        if not self.allowed():
            return self.reply(403, dict(error='Use the local studio address.'))
        path = unquote(urlsplit(self.path).path)
        if path == '/api/state':
            return self.reply(200, dict(token=self.server.token, **self.server.studio.state()))
        file = (self.server.dist / ('index.html' if path == '/' else path.lstrip('/'))).resolve()
        if (not file.is_relative_to(self.server.dist) or not file.is_file() or
                file.suffix not in ('.html', '.css', '.js', '.json', '.py')):
            return self.reply(404, dict(error='Not found.'))
        content = file.read_bytes()
        if file.name == 'index.html':
            content = content.replace(b'<head>', b'<head><meta name="photo-ink-local" content="1">', 1)
        kind = mimetypes.guess_type(file.name)[0] or 'text/plain'
        self.reply(200, content, kind + '; charset=utf-8')

    def do_POST(self):
        if not self.allowed(write=True):
            return self.reply(403, dict(error='Open the local studio and retry. This control is restricted to that page.'))
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= MAX_BODY:
                return self.reply(413, dict(error='Job request exceeds 36 MB or is empty. Reduce drawing detail.'))
            self.connection.settimeout(15)
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError('Expected a JSON object.')
            action = urlsplit(self.path).path
            studio = self.server.studio
            if action == '/api/artwork':
                return self.reply(200, studio.artwork(data.get('id'), project=data.get('project') is True))
            elif action == '/api/estimate':
                studio.estimate(data)
            elif action == '/api/prepare':
                studio.prepare(data)
            elif action == '/api/calibration':
                studio.calibrate(data)
            elif action in ('/api/position', '/api/position-zero'):
                studio.position(data, reference=action == '/api/position-zero')
            elif action in ('/api/start', '/api/resume', '/api/home'):
                studio.run_pass(data.get('id'), {'/api/start': 'plot', '/api/resume': 'resume', '/api/home': 'home'}[action], pass_index=data.get('index'))
            elif action == '/api/pause':
                studio.pause()
            elif action in ('/api/pen-up', '/api/pen-down'):
                studio.pen(data, down=action == '/api/pen-down')
            elif action == '/api/clear':
                studio.clear(data.get('id'))
            else:
                return self.reply(404, dict(error='Unknown operation.'))
            self.reply(200, dict(token=self.server.token, **studio.state()))
        except (ValueError, TypeError, ET.ParseError, OSError) as exc:
            self.reply(400, dict(error=str(exc)))
        except RuntimeError as exc:
            self.reply(409, dict(error=str(exc)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8766)
    parser.add_argument('--open', action='store_true', help='Open the studio in your browser.')
    args = parser.parse_args()
    if args.open:
        import webbrowser
        from urllib.request import urlopen
        # A launcher can reopen an already running studio without starting another.
        try:
            with urlopen(f'http://127.0.0.1:{args.port}/api/state', timeout=.5) as response:
                existing = json.load(response)
            if all(key in existing for key in ('token', 'ports', 'busy', 'current')):
                webbrowser.open(f'http://127.0.0.1:{args.port}/')
                return
        except (OSError, ValueError):
            pass
    # A second studio would share queue state; refuse it even on a different port.
    directory = Path.home() / '.photo-ink'
    with device_lock(directory / 'studio-server'):
        studio = Studio(directory)
        with StudioServer(args.port, studio) as server:
            print(f'Photo / Ink local studio: http://127.0.0.1:{server.server_port}/', flush=True)
            print('No plot starts until you click Start pass in the studio. Keep this window open.', flush=True)
            if args.open:
                opener = threading.Timer(.25, lambda: webbrowser.open(f'http://127.0.0.1:{server.server_port}/'))
                opener.daemon = True
                opener.start()
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                studio.pause_event.set()
                if studio.worker:
                    print('Waiting for the driver to finish or pause and save its job…', flush=True)
                    studio.worker.join()


if __name__ == '__main__':
    main()
