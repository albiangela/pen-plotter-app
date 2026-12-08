"""Local control tests use fake drivers exclusively; never connect to USB."""
import http.client
import importlib.util
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from studio_server import Studio, StudioServer
from test_axidraw_job import FakeDriver, SVG, PAUSED
from test_plot_timing import Clock


class ControlledDriver(FakeDriver):
    def __init__(self, factory):
        super().__init__()
        self.factory = factory
        self.software_initiated_pause_event = None

    def transmit_pause_request(self):
        self.software_initiated_pause_event.set()

    def plot_run(self, output=False):
        self.calls.append(output)
        if self.options.preview or self.options.mode == 'manual':
            return self.output if output else None
        self.software_initiated_pause_event = threading.Event()
        while not self.factory.release.wait(.005):
            if self.software_initiated_pause_event.is_set():
                self.errors.code = 103
                return PAUSED
        self.errors.code = self.factory.code
        return PAUSED


class DriverFactory:
    def __init__(self):
        self.drivers = []
        self.release = threading.Event()
        self.release.set()
        self.code = 0

    def __call__(self):
        driver = ControlledDriver(self)
        self.drivers.append(driver)
        return driver


def fake_devices():
    return dict(driver=True, ports=[dict(path='fake-usb', name='Simulated AxiDraw')])


def plan(count=2):
    return dict(title='Test drawing', machine=dict(model='A4', pen_pos_up=65, pen_pos_down=25),
                passes=[dict(name=f'Pen {i+1}', color='#000000', svg=SVG) for i in range(count)])


class StudioTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.factory = DriverFactory()
        self.studio = Studio(self.tmp.name, self.factory, fake_devices)

    def tearDown(self):
        self.factory.release.set()
        if self.studio.worker:
            self.studio.worker.join(3)
        self.tmp.cleanup()

    def finish(self):
        self.studio.worker.join(3)
        self.assertFalse(self.studio.worker.is_alive())
        return self.studio.state()

    def reference_origin(self):
        self.studio.position(dict(machine=dict(model='A3'), at_home=True), reference=True)

    def move_origin(self, x, y):
        position = self.studio.positions['fake-usb']
        machine = dict(model=position['model'], distance_scale=position['distance_scale'],
                       origin_x_mm=position['x_mm'], origin_y_mm=position['y_mm'])
        data = dict(machine=machine, x_mm=x, y_mm=y, revision=position['revision'])
        self.studio.position(data)
        self.finish()
        return data

    def offset_plan(self, count=2):
        data = plan(count)
        position = self.studio.positions['fake-usb']
        data['machine'].update(model='A3', origin_x_mm=position['x_mm'], origin_y_mm=position['y_mm'])
        return data

    def test_position_reference_is_motionless_and_moves_use_absolute_targets(self):
        with self.assertRaises(RuntimeError):
            self.studio.position(dict(machine=dict(model='A3'), x_mm=20, y_mm=10))
        self.reference_origin()
        self.assertEqual(self.factory.drivers, [])
        original_request = self.move_origin(20, 10)
        self.assertEqual([(d.options.manual_cmd, d.options.dist) for d in self.factory.drivers],
                         [('raise_pen', 0), ('walk_mmx', 20), ('walk_mmy', 10)])
        self.move_origin(20, 10)
        self.assertEqual(len(self.factory.drivers), 3)
        with self.assertRaises(RuntimeError):
            self.studio.position(original_request)
        self.move_origin(0, 0)
        self.assertEqual([(d.options.manual_cmd, d.options.dist) for d in self.factory.drivers[-3:]],
                         [('raise_pen', 0), ('walk_mmx', -20), ('walk_mmy', -10)])
        self.assertTrue(self.studio.positions['fake-usb']['known'])

    def test_offset_is_frozen_across_passes_resume_and_saved_artwork(self):
        self.reference_origin()
        self.move_origin(20, 10)
        data = self.offset_plan()
        before = len(self.factory.drivers)
        self.studio.prepare(data)
        identifier = self.studio.current['id']
        self.assertEqual(len(self.factory.drivers), before)
        self.assertEqual(self.studio.artwork(identifier)['machine']['origin_x_mm'], 20)
        for action in (lambda: self.move_origin(10, 5), self.reference_origin):
            with self.assertRaises(RuntimeError):
                action()
        self.factory.code = 103
        self.studio.run_pass(identifier, pass_index=0)
        self.assertEqual(self.finish()['current']['status'], 'paused')
        self.assertFalse(self.studio.positions['fake-usb']['known'])
        self.factory.code = 0
        self.studio.run_pass(identifier, 'home', pass_index=0)
        self.finish()
        self.assertTrue(self.studio.positions['fake-usb']['known'])
        self.assertEqual(self.studio.positions['fake-usb']['x_mm'], 20)
        self.studio.run_pass(identifier, 'resume', pass_index=0)
        self.finish()
        self.studio.run_pass(identifier, pass_index=1)
        self.assertEqual(self.finish()['current']['status'], 'completed')
        self.assertEqual(self.studio.positions['fake-usb']['x_mm'], 20)
        self.assertTrue(all(d.options.mode != 'manual' for d in self.factory.drivers[before:]))
        self.assertAlmostEqual(self.factory.drivers[-1].params.x_travel_V3A3, 16.93 - 20 / 25.4)

    def test_partial_move_failure_marks_reference_unknown_and_stops_next_command(self):
        self.reference_origin()
        old_factory = self.studio.jobs.factory
        def fail_second_axis():
            driver = old_factory()
            if len(self.factory.drivers) == 2:
                driver.errors.code = 104
            return driver
        self.studio.jobs.factory = fail_second_axis
        self.move_origin(20, 10)
        self.assertEqual(len(self.factory.drivers), 2)
        self.assertFalse(self.studio.positions['fake-usb']['known'])
        self.assertIn('positioning stopped', self.studio.state()['error'])
        with self.assertRaises(RuntimeError):
            self.move_origin(0, 0)
        with self.assertRaises(RuntimeError):
            self.studio.prepare(self.offset_plan(1))
        before = len(self.factory.drivers)
        self.reference_origin()
        self.assertEqual(len(self.factory.drivers), before)
        self.assertTrue(self.studio.positions['fake-usb']['known'])

    def test_offset_survives_reload_but_idle_restart_requires_a_new_reference(self):
        self.reference_origin()
        self.move_origin(20, 10)
        self.assertEqual(self.studio.state()['positions']['fake-usb']['x_mm'], 20)
        restarted = Studio(self.studio.directory, self.factory, fake_devices)
        self.assertFalse(restarted.positions['fake-usb']['known'])
        self.assertEqual(restarted.positions['fake-usb']['x_mm'], 20)
        with self.assertRaises(RuntimeError):
            restarted.prepare(self.offset_plan(1))
        self.studio = restarted
        self.reference_origin()
        self.move_origin(20, 10)
        self.studio.prepare(self.offset_plan(1))
        restarted = Studio(self.studio.directory, self.factory, fake_devices)
        self.assertTrue(restarted.positions['fake-usb']['known'])
        self.assertEqual(restarted.current['machine']['origin_x_mm'], 20)

    def test_position_limits_unknown_device_and_calibration_mismatch_precede_motion(self):
        self.reference_origin()
        for target in ((430, 0), (0, 297), (-1, 0), (0, None)):
            with self.assertRaises(ValueError):
                self.move_origin(*target)
        self.assertEqual(self.factory.drivers, [])
        self.assertTrue(self.studio.positions['fake-usb']['known'])
        self.move_origin(20, 10)
        with self.assertRaises(RuntimeError):
            self.studio.calibrate(dict(machine=dict(model='A3', distance_scale=1.25)))
        mismatch = self.offset_plan(1)
        mismatch['machine']['origin_x_mm'] = 0
        with self.assertRaises(RuntimeError):
            self.studio.prepare(mismatch)
        overflow = self.offset_plan(1)
        overflow['machine']['origin_x_mm'] = 140
        with self.assertRaises(ValueError):
            self.studio.prepare(overflow)
        self.studio.devices = lambda: dict(driver=True, ports=[])
        self.assertFalse(self.studio.state()['positions']['fake-usb']['known'])
        before = len(self.factory.drivers)
        with self.assertRaises(RuntimeError):
            self.move_origin(0, 0)
        self.assertEqual(len(self.factory.drivers), before)

    def test_prepare_is_motionless_and_each_color_requires_a_separate_start(self):
        data = plan()
        self.studio.prepare(data)
        data['passes'][0]['svg'] = 'edited after sending'
        state = self.studio.state()
        self.assertEqual(self.factory.drivers, [])
        self.assertNotIn('svg', state['current']['passes'][0])
        self.assertEqual(state['current']['machine']['port'], 'fake-usb')
        identifier = state['current']['id']
        self.studio.run_pass(identifier, pass_index=0)
        state = self.finish()
        self.assertEqual(state['current']['status'], 'awaiting_pen')
        self.assertEqual(state['current']['index'], 1)
        self.assertEqual(len(self.factory.drivers), 1)
        self.assertEqual(self.factory.drivers[0].svg, SVG)
        self.assertFalse(self.factory.drivers[0].keyboard_pause)
        with self.assertRaises(RuntimeError):
            self.studio.run_pass(identifier, pass_index=0)  # Duplicate/stale start must not start pen two.
        self.assertEqual(len(self.factory.drivers), 1)
        self.studio.run_pass(identifier, pass_index=1)
        state = self.finish()
        self.assertEqual(state['current']['status'], 'completed')
        self.assertEqual(len(self.factory.drivers), 2)
        with self.assertRaises(RuntimeError):
            self.studio.run_pass(identifier, pass_index=0)

    def test_only_matching_drawing_and_machine_settings_get_remaining_time(self):
        data = plan()
        self.studio.estimate(data)
        self.finish()
        for changed in ('none', 'title', 'port', 'svg', 'speed_pendown', 'speed_penup', 'model', 'distance_scale', 'pen_pos_up'):
            with self.subTest(changed=changed):
                candidate = plan()
                if changed == 'svg':
                    candidate['passes'][0]['svg'] = SVG.replace('297mm', '296mm')
                    candidate['passes'][1]['svg'] = candidate['passes'][0]['svg']
                elif changed == 'title':
                    candidate['title'] = 'Renamed drawing'
                elif changed != 'none':
                    candidate['machine'][changed] = dict(port='fake-usb', speed_pendown=30, speed_penup=70,
                        model='A3', distance_scale=1.25, pen_pos_up=80)[changed]
                before = len(self.factory.drivers)
                self.studio.prepare(candidate)
                timing = self.studio.state()['current']['timing']
                self.assertEqual(timing['remaining_seconds'], 9 if changed in ('none', 'title', 'port') else None)
                self.assertEqual(timing['elapsed_seconds'], 0)
                self.assertEqual(len(self.factory.drivers), before)  # Send remains motionless.
                self.studio.clear(self.studio.current['id'])

    def test_timer_wraps_plot_resume_and_errors_but_excludes_return_home(self):
        clock = Clock()
        self.studio.timing.clock = clock
        self.studio.prepare(plan(1))
        identifier = self.studio.current['id']
        def start(*args):
            self.assertTrue(self.studio.state()['current']['timing']['running'])
            clock.seconds += 17
            return dict(status='paused')
        def resume(*args, home):
            self.assertEqual(self.studio.state()['current']['timing']['running'], not home)
            clock.seconds += 100 if home else 23
            return dict(status='homed' if home else 'completed')
        with patch.object(self.studio.jobs, 'start', side_effect=start), patch.object(self.studio.jobs, 'continue_job', side_effect=resume):
            self.studio.run_pass(identifier, pass_index=0)
            timing = self.finish()['current']['timing']
            self.assertEqual(timing['elapsed_seconds'], 17)
            self.assertFalse(timing['running'])
            clock.seconds += 1000
            self.studio.run_pass(identifier, 'home', pass_index=0)
            self.assertEqual(self.finish()['current']['timing']['elapsed_seconds'], 17)
            self.studio.run_pass(identifier, 'resume', pass_index=0)
            self.assertEqual(self.finish()['current']['timing']['elapsed_seconds'], 40)
        recovered = Studio(self.tmp.name, self.factory, fake_devices)
        self.assertEqual(recovered.state()['current']['timing']['elapsed_seconds'], 40)
        self.studio.prepare(plan(1))
        def fail(*args):
            clock.seconds += 7
            raise RuntimeError('Simulated driver failure')
        with patch.object(self.studio.jobs, 'start', side_effect=fail):
            self.studio.run_pass(self.studio.current['id'], pass_index=0)
            state = self.finish()
        self.assertEqual(state['current']['status'], 'interrupted')
        self.assertEqual(state['current']['timing']['elapsed_seconds'], 7)
        self.assertFalse(state['current']['timing']['running'])

    def test_pause_resume_and_server_restart_keep_the_same_frozen_pass(self):
        self.studio.prepare(plan())
        identifier = self.studio.state()['current']['id']
        self.factory.release.clear()
        self.studio.run_pass(identifier, pass_index=0)
        with self.assertRaises(RuntimeError):
            self.studio.run_pass(identifier, pass_index=0)
        self.studio.pause()  # Can arrive before plot_run has initialized its event.
        state = self.finish()
        self.assertEqual(state['current']['status'], 'paused')
        self.assertEqual(state['current']['index'], 0)
        job_id = state['current']['passes'][0]['job_id']
        with self.assertRaises(RuntimeError):
            self.studio.clear(identifier)
        self.studio = Studio(self.tmp.name, self.factory, fake_devices)
        self.assertEqual(self.studio.state()['current']['status'], 'paused')
        self.factory.release.set()
        self.studio.run_pass(identifier, 'home', pass_index=0)
        self.assertEqual(self.finish()['current']['status'], 'homed')
        self.studio.run_pass(identifier, 'resume', pass_index=0)
        state = self.finish()
        self.assertEqual(state['current']['status'], 'awaiting_pen')
        self.assertEqual(state['current']['passes'][0]['job_id'], job_id)
        self.assertEqual(self.factory.drivers[-1].options.pen_pos_up, 65)
        self.assertEqual(self.factory.drivers[-1].options.mode, 'res_plot')

    def test_disconnect_never_advances_to_another_pen_or_enables_resume(self):
        self.studio.prepare(plan())
        identifier = self.studio.state()['current']['id']
        self.factory.code = 104
        self.studio.run_pass(identifier, pass_index=0)
        state = self.finish()
        self.assertEqual(state['current']['status'], 'interrupted')
        self.assertEqual(state['current']['index'], 0)
        with self.assertRaises(RuntimeError):
            self.studio.run_pass(identifier, 'resume', pass_index=0)

    def test_validation_and_device_selection_precede_movement(self):
        data = plan()
        data['passes'][1]['svg'] = SVG.replace('297mm', '290mm')
        with self.assertRaises(ValueError):
            self.studio.prepare(data)
        self.studio.devices = lambda: dict(driver=True, ports=[])
        with self.assertRaises(RuntimeError):
            self.studio.prepare(plan())
        self.assertEqual(self.factory.drivers, [])
        self.studio.estimate(plan())
        state = self.finish()
        self.assertEqual(state['estimation']['seconds'], 9)
        self.assertTrue(all(d.options.preview for d in self.factory.drivers))

    def test_missing_original_device_cannot_silently_switch_between_colors(self):
        self.studio.prepare(plan())
        identifier = self.studio.state()['current']['id']
        self.studio.run_pass(identifier, pass_index=0)
        self.finish()
        self.studio.devices = lambda: dict(driver=True, ports=[dict(path='different-usb', name='Other')])
        with self.assertRaises(RuntimeError):
            self.studio.run_pass(identifier, pass_index=1)
        self.assertEqual(len(self.factory.drivers), 1)
        self.assertEqual(self.studio.state()['current']['status'], 'awaiting_pen')

    def test_active_job_cannot_be_overwritten_or_recalibrated(self):
        self.studio.prepare(plan())
        with self.assertRaises(RuntimeError):
            self.studio.prepare(plan())
        with self.assertRaises(RuntimeError):
            self.studio.pen(dict(machine={}))
        with self.assertRaises(RuntimeError):
            self.studio.run_pass('stale-job-id', pass_index=0)
        self.assertEqual(self.factory.drivers, [])

    def test_selection_does_not_replace_full_saved_project(self):
        self.studio.prepare(plan())
        original = self.studio.artwork(self.studio.current['id'])
        self.studio.current['status'] = 'completed'
        selection = plan()
        selection['source'] = 'selection'
        selection['title'] = 'Selected subset'
        selection['passes'] = selection['passes'][:1]
        self.studio.prepare(selection)
        identifier = self.studio.current['id']
        self.assertEqual(self.studio.artwork(identifier, project=True), original)
        self.assertEqual(self.studio.artwork(identifier)['title'], 'Selected subset')
        restarted = Studio(self.studio.directory, self.factory, fake_devices)
        self.assertEqual(restarted.artwork(identifier, project=True), original)
        self.assertEqual(self.factory.drivers, [])

    def test_artwork_is_a_motionless_snapshot_of_the_frozen_job(self):
        data = plan()
        self.studio.prepare(data)
        identifier = self.studio.current['id']
        before = self.studio.state()
        artwork = self.studio.artwork(identifier)
        self.assertEqual(artwork['passes'][0]['svg'], SVG)
        self.assertEqual(artwork['machine']['port'], 'fake-usb')
        artwork['passes'][0]['svg'] = 'edited'
        artwork['machine']['distance_scale'] = 2
        self.assertEqual(self.studio.artwork(identifier)['passes'][0]['svg'], SVG)
        self.assertEqual(before, self.studio.state())
        with self.assertRaises(RuntimeError):
            self.studio.artwork('stale-id')
        self.assertEqual(self.factory.drivers, [])

    def test_distance_calibration_is_saved_per_device_without_motion_and_frozen_per_job(self):
        data = plan()
        data['machine']['distance_scale'] = 1.25
        self.studio.calibrate(data)
        self.assertEqual(self.factory.drivers, [])
        self.assertEqual(self.studio.state()['distance_scales'], {'fake-usb': 1.25})
        recovered = Studio(self.tmp.name, self.factory, fake_devices)
        self.assertEqual(recovered.state()['distance_scales'], {'fake-usb': 1.25})
        snapshot = recovered.state()
        snapshot['distance_scales']['fake-usb'] = 2
        self.assertEqual(recovered.state()['distance_scales']['fake-usb'], 1.25)
        self.studio.prepare(data)
        with self.assertRaises(RuntimeError):
            self.studio.calibrate(dict(machine=dict(distance_scale=1)))
        self.studio.run_pass(self.studio.current['id'], pass_index=0)
        self.finish()
        self.assertEqual(self.factory.drivers[-1].params.native_res_factor, 1270.)
        self.assertEqual(self.studio.current['machine']['distance_scale'], 1.25)
        with self.assertRaises(RuntimeError):
            self.studio.calibrate(dict(machine=dict(port='different-usb', distance_scale=1.5)))

    def test_restart_after_completed_driver_checkpoint_waits_for_next_pen(self):
        self.studio.prepare(plan())
        identifier = self.studio.state()['current']['id']
        self.studio.run_pass(identifier, pass_index=0)
        self.finish()
        self.studio.current['index'] = 0
        self.studio.current['status'] = 'running'
        self.studio._persist()  # A crash between saving the driver and updating the queue.
        recovered = Studio(self.tmp.name, self.factory, fake_devices)
        self.assertEqual(recovered.state()['current']['index'], 1)
        self.assertEqual(recovered.state()['current']['status'], 'awaiting_pen')
        self.assertEqual(len(self.factory.drivers), 1)

    @unittest.skipUnless(importlib.util.find_spec('pyaxidraw'), 'Optional official driver not installed')
    def test_official_api_runs_in_background_with_preview_forced_on(self):
        from pyaxidraw.axidraw import AxiDraw
        class PreviewOnly(AxiDraw):
            def plot_run(self, output=False):
                self.options.preview = True  # Never open USB, even for Jobs.start.
                return super().plot_run(output)
        self.studio = Studio(self.tmp.name, PreviewOnly, fake_devices)
        data = plan(1)
        data['machine'].update(pen_pos_up=25, pen_pos_down=65)
        self.studio.prepare(data)
        self.studio.run_pass(self.studio.state()['current']['id'], pass_index=0)
        state = self.finish()
        self.assertIsNone(state['error'])
        self.assertEqual(state['current']['status'], 'completed')


class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.factory = DriverFactory()
        self.studio = Studio(self.tmp.name, self.factory, fake_devices)
        self.server = StudioServer(0, self.studio)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.origin = f'http://127.0.0.1:{self.server.server_port}'

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        if self.studio.worker:
            self.studio.worker.join(3)
        self.tmp.cleanup()

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        result = response.status, response.read(), dict(response.getheaders())
        connection.close()
        return result

    def test_static_scope_host_origin_and_token_guards(self):
        code, content, headers = self.request('GET', '/')
        self.assertEqual(code, 200)
        self.assertIn(b'name="photo-ink-local"', content)
        self.assertEqual(headers['X-Frame-Options'], 'DENY')
        self.assertEqual(self.request('GET', '/../axidraw_job.py')[0], 404)
        self.assertEqual(self.request('GET', '/api/state', headers={'Host':'attacker.test'})[0], 403)
        self.assertEqual(self.request('GET', '/api/state', headers={'Origin':'https://attacker.test'})[0], 403)
        code, content, headers = self.request('GET', '/api/state')
        self.assertEqual(code, 200)
        self.assertNotIn('Access-Control-Allow-Origin', headers)
        token = json.loads(content)['token']
        valid = {'Origin':self.origin,'Content-Type':'application/json','X-Photo-Ink-Token':token}
        for bad in ({}, {**valid,'Origin':'https://attacker.test'}, {**valid,'X-Photo-Ink-Token':'wrong'}, {**valid,'Content-Type':'text/plain'}):
            self.assertEqual(self.request('POST','/api/prepare',json.dumps(plan()),bad)[0],403)
        self.assertEqual(self.factory.drivers, [])
        for endpoint in ('/api/position', '/api/position-zero'):
            for bad in ({}, {**valid, 'Origin': 'https://attacker.test'}, {**valid, 'X-Photo-Ink-Token': 'wrong'}):
                self.assertEqual(self.request('POST', endpoint, '{}', bad)[0], 403)
        self.assertEqual(self.request('POST', '/api/position-zero', '{}', valid)[0], 400)
        self.assertEqual(self.request('POST', '/api/position-zero', json.dumps(dict(at_home=True)), valid)[0], 200)
        self.assertEqual(self.factory.drivers, [])
        self.assertEqual(self.request('POST','/api/prepare',json.dumps(plan()),valid)[0],200)
        self.assertEqual(self.factory.drivers, [])  # Sending a plan is not starting it.
        body=json.dumps(dict(id=self.studio.current['id']))
        for bad in ({}, {**valid,'Origin':'https://attacker.test'}, {**valid,'X-Photo-Ink-Token':'wrong'}):
            self.assertEqual(self.request('POST','/api/artwork',body,bad)[0],403)
        code,content,_=self.request('POST','/api/artwork',body,valid)
        self.assertEqual(code,200)
        self.assertEqual(json.loads(content)['passes'][0]['svg'],SVG)
        self.assertEqual(self.factory.drivers, [])


if __name__ == '__main__':
    unittest.main()
