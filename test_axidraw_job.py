"""Exercise plotting state with a fake driver; these tests never touch hardware."""
from pathlib import Path
import importlib.util
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

import axidraw_job as app

SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="297mm" height="210mm" viewBox="0 0 297 210"><polyline points="20,20 40,20 40,40" fill="none" stroke="black"/></svg>'
PAUSED = SVG.replace('</svg>', '<g id="saved-driver-pause"/></svg>')
HOMED = SVG.replace('</svg>', '<g id="saved-driver-home"/></svg>')


class FakeDriver:
    def __init__(self, code=0, output=PAUSED):
        self.options = SimpleNamespace()
        self.params = SimpleNamespace(native_res_factor=1016., max_step_dist_lr=.000696,
                                      max_step_dist_hr=.000348, speed_lim_xy_lr=15.,
                                      speed_lim_xy_hr=8.6979, accel_rate=40., accel_rate_pu=60.,
                                      x_travel_default=11.81, y_travel_default=8.58,
                                      x_travel_V3A3=16.93, y_travel_V3A3=11.69)
        self.errors = SimpleNamespace(code=code)
        self.output = output
        self.time_estimate = 4.5
        self.distance_pendown = .04
        self.distance_total = .12
        self.pen_lifts = 1
        self.calls = []

    def plot_setup(self, svg):
        self.svg = svg

    def plot_run(self, output=False):
        self.calls.append(output)
        return self.output if output else None


class AxiDrawJobTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.drivers = []
        self.code, self.output = 0, PAUSED
        def factory():
            driver = FakeDriver(self.code, self.output)
            self.drivers.append(driver)
            return driver
        self.factory = factory
        self.jobs = app.Jobs(self.root, self.factory)

    def tearDown(self):
        self.tmp.cleanup()

    def test_estimate_always_uses_simulation(self):
        result = app.estimate(SVG, app.Machine(model='A3'), self.factory)
        driver = self.drivers[-1]
        self.assertTrue(driver.options.preview)
        self.assertFalse(driver.keyboard_pause)
        self.assertEqual(driver.options.model, 2)
        self.assertEqual(result['seconds'], 4.5)
        self.assertTrue(result['simulation'])
        self.assertFalse(list(self.root.iterdir()))

    def test_move_origin_raises_pen_then_walks_only_the_required_delta(self):
        machine = app.Machine(model='A3', port='chosen-device', distance_scale=1.25,
                              origin_x_mm=10, origin_y_mm=20, pen_pos_up=25, pen_pos_down=65)
        self.jobs.move_origin(machine, 15, 12)
        self.assertEqual([(d.options.manual_cmd, d.options.dist) for d in self.drivers],
                         [('raise_pen', 0), ('walk_mmx', 5), ('walk_mmy', -8)])
        for driver in self.drivers:
            self.assertEqual(driver.options.port, 'chosen-device')
            self.assertEqual(driver.options.pen_pos_up, 25)
            self.assertEqual(driver.params.native_res_factor, 1270)
            self.assertEqual(driver.options.mode, 'manual')
            self.assertFalse(driver.options.preview)
            self.assertIsNone(driver.svg)
        self.assertFalse((self.root / 'jobs').exists())
        self.jobs.move_origin(machine, 10, 20)
        self.assertEqual(len(self.drivers), 3)  # Absolute target already reached.

    def test_move_validation_and_raise_failure_prevent_xy_movement(self):
        for target in ((-1, 0), (0, -1), (300, 0), (0, 218), (None, 0), (True, 0), (float('nan'), 0)):
            with self.subTest(target=target), self.assertRaises(ValueError):
                self.jobs.move_origin(app.Machine(), *target)
        self.assertEqual(self.drivers, [])
        self.code = 101
        with self.assertRaisesRegex(RuntimeError, 'positioning stopped'):
            self.jobs.move_origin(app.Machine(), 20, 10)
        self.assertEqual([d.options.manual_cmd for d in self.drivers], ['raise_pen'])

    def test_offset_page_checks_use_machine_axes_after_portrait_rotation(self):
        for svg in (SVG, SVG.replace('width="297mm" height="210mm"', 'width="210mm" height="297mm"')):
            app.validate_svg(svg, app.Machine(model='A3', origin_x_mm=130, origin_y_mm=80))
            for params in (dict(origin_x_mm=134), dict(origin_y_mm=88)):
                with self.assertRaisesRegex(ValueError, 'page plus starting offset'):
                    app.validate_svg(svg, app.Machine(model='A3', **params))
        for value in (float('inf'), '5', None, True, -1):
            with self.assertRaises(ValueError):
                app.Machine(origin_x_mm=value).validate()

    @unittest.skipUnless(importlib.util.find_spec('pyaxidraw'), 'Optional official driver not installed')
    def test_official_offset_preview_limits_travel_without_translating_the_svg(self):
        from axidrawinternal import axidraw_conf
        before = axidraw_conf.x_travel_V3A3
        with patch('serial.Serial', side_effect=AssertionError('Hardware access forbidden')):
            driver = app.prepare_driver(SVG, app.Machine(model='A3', origin_x_mm=50, origin_y_mm=30),
                                        app.official_driver, preview=True)
            driver.plot_run()
        self.assertEqual(driver.errors.code, 0)
        self.assertAlmostEqual(driver.bounds[1][0], before - 50 / 25.4, places=7)
        self.assertAlmostEqual(driver.bounds[1][1], axidraw_conf.y_travel_V3A3 - 30 / 25.4, places=7)
        self.assertEqual(axidraw_conf.x_travel_V3A3, before)
        paths = [path for layer in driver.digest.layers for path in layer.paths]
        self.assertAlmostEqual(paths[0].subpaths[0][0][0] * 25.4, 20, places=5)
        self.assertAlmostEqual(paths[0].subpaths[0][0][1] * 25.4, 20, places=5)

    def test_pause_home_and_resume_use_frozen_settings_and_latest_svg(self):
        machine = app.Machine(model='A3', port='chosen-device', pen_pos_up=65, pen_pos_down=25)
        self.code = 102
        job = self.jobs.start(SVG, machine)
        self.assertEqual(job['status'], 'paused')
        folder = self.jobs.folder(job['id'])
        self.assertEqual((folder/'source.svg').read_text(), SVG)
        self.assertEqual((folder/'resume.svg').read_text(), PAUSED)
        self.code, self.output = 0, HOMED
        job = self.jobs.continue_job(job['id'], home=True)
        self.assertEqual(job['status'], 'homed')
        self.assertEqual(self.drivers[-1].svg, PAUSED)
        self.assertEqual(self.drivers[-1].options.mode, 'res_home')
        job = self.jobs.continue_job(job['id'])
        driver = self.drivers[-1]
        self.assertEqual(job['status'], 'completed')
        self.assertEqual(driver.svg, HOMED)
        self.assertEqual(driver.options.mode, 'res_plot')
        self.assertEqual(driver.options.model, 2)
        self.assertEqual(driver.options.port, 'chosen-device')
        self.assertEqual(driver.options.pen_pos_up, 65)
        self.assertEqual(driver.options.pen_pos_down, 25)
        self.assertTrue(driver.keyboard_pause)
        self.assertFalse(driver.errors.button)
        with self.assertRaises(RuntimeError):
            self.jobs.continue_job(job['id'])

    def test_keyboard_pause_is_saved_but_disconnect_cannot_auto_resume(self):
        for code, status in ((103, 'paused'), (104, 'interrupted'), (101, 'failed')):
            with self.subTest(code=code):
                self.code = code
                job = self.jobs.start(SVG, app.Machine())
                self.assertEqual(job['status'], status)
                if status != 'paused':
                    before = len(self.drivers)
                    with self.assertRaises(RuntimeError):
                        self.jobs.continue_job(job['id'])
                    self.assertEqual(len(self.drivers), before)

    def test_missing_pause_data_and_driver_exceptions_do_not_enable_resume(self):
        self.code, self.output = 102, None
        job = self.jobs.start(SVG, app.Machine())
        self.assertEqual(job['status'], 'failed')
        with self.assertRaises(RuntimeError):
            self.jobs.continue_job(job['id'])
        with patch.object(FakeDriver, 'plot_run', side_effect=RuntimeError('device disconnected')):
            with self.assertRaises(RuntimeError):
                self.jobs.start(SVG, app.Machine())
        statuses = [self.jobs.status(p.name)['status'] for p in (self.root/'jobs').iterdir()]
        self.assertIn('interrupted', statuses)

    def test_exclusive_lock_refuses_second_owner_and_releases_after_error(self):
        with app.device_lock(self.root):
            with self.assertRaises(RuntimeError):
                self.jobs.start(SVG, app.Machine())
        self.assertEqual(self.drivers, [])
        self.assertEqual(self.jobs.start(SVG, app.Machine())['status'], 'completed')

    def test_resume_preserves_unicode_svg_on_non_utf8_systems(self):
        self.code = 102
        self.output = PAUSED.replace('</svg>', '<title>Café — 猫</title></svg>')
        job = self.jobs.start(SVG, app.Machine())
        saved = self.output
        original_read = Path.read_text

        def windows_read(path, encoding=None, errors=None):
            return original_read(path, encoding=encoding or 'cp1252', errors=errors)

        self.code = 0
        with patch.object(Path, 'read_text', windows_read):
            self.jobs.continue_job(job['id'])
        self.assertEqual(self.drivers[-1].svg, saved)

    def test_page_and_settings_checks_run_before_driver_creation(self):
        invalid = [SVG.replace('297mm', '420mm').replace('210mm', '297mm'),
                   SVG.replace('297mm', '297px'), '<!DOCTYPE svg>'+SVG,
                   SVG.replace('</svg>', '<image href="file:///private.png"/></svg>')]
        for svg in invalid:
            with self.subTest(svg=svg), self.assertRaises(ValueError):
                app.estimate(svg, app.Machine(), self.factory)
        for machine in (app.Machine(model='unknown'), app.Machine(speed_pendown=101),
                        app.Machine(pen_pos_up=20, pen_pos_down=20)):
            with self.assertRaises(ValueError):
                app.estimate(SVG, machine, self.factory)
        self.assertEqual(self.drivers, [])
        with self.assertRaises(ValueError):
            self.jobs.folder('../other')

    def test_calibration_commands_are_explicit_and_report_driver_failure(self):
        self.jobs.pen(app.Machine(), down=False)
        self.assertEqual(self.drivers[-1].options.manual_cmd, 'raise_pen')
        self.jobs.pen(app.Machine(), down=True)
        self.assertEqual(self.drivers[-1].options.manual_cmd, 'lower_pen')
        self.code = 101
        with self.assertRaises(RuntimeError):
            self.jobs.pen(app.Machine())

    def test_paper_formats_use_machine_area_including_letter_and_legal(self):
        def page(w, h):
            return SVG.replace('297mm', f'{w}mm').replace('210mm', f'{h}mm')
        for model, w, h in [('A4', 279.4, 215.9), ('A4', 300, 218), ('A3', 355.6, 215.9), ('A3', 430, 297)]:
            app.validate_svg(page(w, h), app.Machine(model=model))
        with self.assertRaises(ValueError):
            app.validate_svg(page(431.8, 279.4), app.Machine(model='A3'))

    def test_pen_change_message_only_follows_completed_pass(self):
        for code in (0, 102, 103, 104):
            self.code = code
            with patch('builtins.print') as output:
                self.jobs.start(SVG, app.Machine())
                messages = '\n'.join(str(call.args[0]) for call in output.call_args_list)
            self.assertEqual('Pass completed.' in messages, code == 0)

    def test_inverted_servo_positions_apply_to_controls_plot_and_resume(self):
        machine = app.Machine(pen_pos_up=30, pen_pos_down=60)
        for down, command in ((False, 'raise_pen'), (True, 'lower_pen')):
            self.jobs.pen(machine, down=down)
            self.assertEqual(self.drivers[-1].options.manual_cmd, command)
            self.assertEqual(self.drivers[-1].options.pen_pos_up, 30)
            self.assertEqual(self.drivers[-1].options.pen_pos_down, 60)
        self.code = 102
        job = self.jobs.start(SVG, machine)
        self.assertEqual(job['status'], 'paused')
        self.assertEqual(job['machine']['pen_pos_up'], 30)
        self.assertEqual(job['machine']['pen_pos_down'], 60)
        self.code = 0
        self.jobs.continue_job(job['id'])
        self.assertEqual(self.drivers[-1].options.pen_pos_up, 30)
        self.assertEqual(self.drivers[-1].options.pen_pos_down, 60)

    def test_distance_calibration_is_frozen_without_resizing_svg_or_mutating_defaults(self):
        shared = FakeDriver().params
        def factory():
            driver = self.factory()
            driver.params = shared
            return driver
        jobs = app.Jobs(self.root, factory)
        machine = app.Machine(model='A3', distance_scale=1.25)
        self.code = 102
        job = jobs.start(SVG, machine)
        driver = self.drivers[-1]
        self.assertEqual(driver.svg, SVG)
        self.assertEqual(shared.native_res_factor, 1016.)
        self.assertEqual(driver.params.native_res_factor, 1270.)
        self.assertAlmostEqual(driver.params.speed_lim_xy_hr*1.25, shared.speed_lim_xy_hr)
        self.assertEqual(job['machine']['distance_scale'], 1.25)
        self.assertFalse(hasattr(driver.options, 'distance_scale'))
        for home in (True, False):
            self.code = 0
            jobs.continue_job(job['id'], home=home)
            self.assertEqual(self.drivers[-1].params.native_res_factor, 1270.)
        normal = app.prepare_driver(SVG, app.Machine(), factory, preview=True)
        self.assertEqual(normal.params.native_res_factor, 1016.)
        for value in (0, -1, 2.01, None, '1.25', True, float('nan'), float('inf')):
            with self.subTest(value=value), self.assertRaises(ValueError):
                app.Machine(distance_scale=value).validate()

    @unittest.skipUnless(importlib.util.find_spec('pyaxidraw'), 'Optional official driver not installed')
    def test_official_motor_plan_corrects_both_axes_and_preserves_mm(self):
        # Inspect actual planned motor steps in preview; prohibit any USB access.
        from axidrawinternal import axidraw_conf
        before = axidraw_conf.native_res_factor
        for scale, expected in ((1., 8000), (1.25, 10000)):
            for end in ('120,20', '20,120'):
                svg = SVG.replace('20,20 40,20 40,40', '20,20 '+end)
                with patch('serial.Serial', side_effect=AssertionError('Hardware access forbidden')):
                    driver = app.prepare_driver(svg, app.Machine(model='A3', distance_scale=scale),
                                                app.official_driver, preview=True)
                    moves = []
                    def collect(ad, move):
                        if not ad.pen.phys.z_up:
                            moves.append(move[1])
                    driver.preview.log_sm_move = collect
                    driver.plot_run()
                self.assertEqual(driver.errors.code, 0)
                for motor in (0, 1):
                    self.assertEqual(abs(sum(move[motor] for move in moves)), expected)
                    self.assertTrue(all(abs(move[motor])/move[2]<driver.params.max_step_rate for move in moves))
                paths = [path for layer in driver.digest.layers for path in layer.paths]
                a, b = paths[0].subpaths[0][0], paths[0].subpaths[0][-1]
                self.assertAlmostEqual(((b[0]-a[0])**2+(b[1]-a[1])**2)**.5*25.4, 100., places=4)
        self.assertEqual(axidraw_conf.native_res_factor, before)


if __name__ == '__main__':
    unittest.main()
