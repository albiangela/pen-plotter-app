"""Exercise plotting state with a fake driver; these tests never touch hardware."""
from pathlib import Path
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


if __name__ == '__main__':
    unittest.main()
