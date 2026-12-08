"""Check every public web style and its downloadable files against the engine."""
import base64
import io
import json
from pathlib import Path
import sys
import unittest
import xml.etree.ElementTree as ET
import zipfile
import numpy as np

sys.path.insert(0, str(Path(__file__).parent / "dist"))
import browser_bridge as app
from PIL import Image, ImageDraw

DIST = Path(__file__).parent / "dist"


class BrowserBridgeTests(unittest.TestCase):
    def setUp(self):
        image = Image.new('RGB', (160, 160), 'white')
        draw = ImageDraw.Draw(image)
        draw.ellipse((18, 12, 142, 148), fill=(20, 100, 130))
        draw.ellipse((45, 35, 115, 125), fill=(120, 180, 160))
        draw.line((15, 135, 145, 25), fill=(20, 30, 40), width=7)
        buffer = io.BytesIO()
        image.save(buffer, format='PNG')
        self.source_bytes = buffer.getvalue()
        app.load_source(io.BytesIO(self.source_bytes))
        self.config = json.loads((DIST / 'methods.json').read_text())

    def request(self, method):
        return dict(method=method, parameters={k:v[1] for k,v in self.config[method]['params'].items()},
                    adjustments=dict(brightness=1, contrast=1, invert=False), working_size=320,
                    tracing=dict(feature='auto', layout='auto', direction='auto'), source_name='Test pattern',
                    colors=dict(mode='bands', source='auto', n_layers=4),
                    page=dict(paper='A4', orientation='landscape', margin=15, stroke_mm=.45))

    def test_all_styles_render_colored_svg(self):
        for method in self.config:
            with self.subTest(method=method):
                if method == 'bitmap':
                    from potrace_backend import native_library
                    try:
                        native_library()
                    except RuntimeError as error:
                        self.skipTest(str(error))
                result = json.loads(app.render_request(json.dumps(self.request(method))))
                self.assertGreater(result['marks'], 0)
                self.assertEqual(result['settings']['method'], method)
                self.assertEqual(len(result['layers']), 1 if method == 'bitmap' else 4)
                if method == 'voronoi':
                    self.assertEqual(result['marks'], self.config['voronoi']['params']['n_points'][1])
                ET.fromstring(result['svg'])

    def test_trace_export_preserves_centerlines_and_settings(self):
        image = Image.new('RGBA', (160, 160), (0, 0, 0, 0))
        ImageDraw.Draw(image).line((15, 80, 145, 80), fill='black', width=7)
        buffer = io.BytesIO()
        image.save(buffer, format='PNG')
        app.load_source(io.BytesIO(buffer.getvalue()))
        request = self.request('trace')
        request['colors'] = dict(mode='single', ink='#123456')
        request['parameters'].update(polarity='dark', downsample=1)
        result = json.loads(app.render_request(json.dumps(request)))
        self.assertEqual(result['marks'], 1)
        self.assertEqual(result['plot_plan']['passes'][0]['color'], '#123456')
        archive = zipfile.ZipFile(io.BytesIO(base64.b64decode(app.export_request('zip'))))
        self.assertEqual(archive.read('drawing.svg').decode(), result['svg'])
        settings = json.loads(archive.read('settings.json'))
        self.assertEqual(settings['method'], 'trace')
        self.assertEqual(settings['parameters'], request['parameters'])
        self.assertEqual(Image.open(io.BytesIO(archive.read('drawing.png'))).format, 'PNG')
        base = app._base
        request['colors']['ink'] = '#ff0000'
        app.render_request(json.dumps(request))
        self.assertIs(app._base, base)
        request['parameters']['threshold'] = .3
        app.render_request(json.dumps(request))
        self.assertIsNot(app._base, base)

    def test_downloads_contain_exact_preview_and_registered_layers(self):
        request = self.request('points')
        result = json.loads(app.render_request(json.dumps(request)))
        png = base64.b64decode(app.export_request('png'))
        self.assertEqual(Image.open(io.BytesIO(png)).format, 'PNG')
        archive = zipfile.ZipFile(io.BytesIO(base64.b64decode(app.export_request('zip'))))
        self.assertEqual(archive.read('drawing.svg').decode(), result['svg'])
        self.assertEqual(archive.read('drawing.png'), png)
        settings = json.loads(archive.read('settings.json'))
        self.assertIsNone(settings['source'])
        self.assertEqual(settings['page']['stroke_mm'], .45)
        layers = [name for name in archive.namelist() if name.startswith('layers/')]
        self.assertGreater(len(layers), 1)
        for name in layers:
            svg = ET.fromstring(archive.read(name))
            self.assertEqual(svg.attrib['width'], '297mm')
            self.assertEqual(svg.attrib['height'], '210mm')

    def test_mosaic_exports_match_preview_and_keep_tiles_in_one_layer(self):
        request = self.request('mosaic')
        request['parameters'].update(property='brightness', gap=25)
        result = json.loads(app.render_request(json.dumps(request)))
        self.assertGreater(result['marks'], 0)
        self.assertEqual(len(app._base), result['marks'])
        for path in app._drawing.paths:
            self.assertEqual(len(path), 5)
            np.testing.assert_allclose(path[0], path[-1], atol=1e-12)
        archive = zipfile.ZipFile(io.BytesIO(base64.b64decode(app.export_request('zip'))))
        self.assertEqual(archive.read('drawing.svg').decode(), result['svg'])
        settings = json.loads(archive.read('settings.json'))
        self.assertEqual(settings['method'], 'mosaic')
        self.assertEqual(settings['parameters'], request['parameters'])
        self.assertEqual(Image.open(io.BytesIO(archive.read('drawing.png'))).format, 'PNG')
        layer_files = [name for name in archive.namelist() if name.startswith('layers/')]
        self.assertGreater(len(layer_files), 1)
        total = 0
        for name in layer_files:
            layer = ET.fromstring(archive.read(name))
            self.assertEqual(layer.attrib['width'], '297mm')
            self.assertEqual(layer.attrib['height'], '210mm')
            total += len(layer.findall('.//{http://www.w3.org/2000/svg}polyline'))
        self.assertEqual(total, result['marks'])
        base = app._base
        request['colors'] = dict(mode='single', ink='#123456')
        recolored = json.loads(app.render_request(json.dumps(request)))
        self.assertIs(app._base, base)
        self.assertEqual(recolored['marks'], result['marks'])
        request['parameters']['gap'] = 50
        app.render_request(json.dumps(request))
        self.assertIsNot(app._base, base)

    def test_trace_mode_changes_geometry_and_exports_closed_ink_outlines(self):
        image = Image.new('RGBA', (160, 160), (0, 0, 0, 0))
        ImageDraw.Draw(image).ellipse((20, 20, 140, 140), outline='black', width=9)
        buffer = io.BytesIO()
        image.save(buffer, format='PNG')
        app.load_source(io.BytesIO(buffer.getvalue()))
        request = self.request('trace')
        request['colors'] = dict(mode='single', ink='#123456')
        request['parameters'].update(mode='centerline', downsample=1)
        center = json.loads(app.render_request(json.dumps(request)))
        self.assertEqual(center['marks'], 1)
        base = app._base
        request['parameters']['mode'] = 'outline'
        result = json.loads(app.render_request(json.dumps(request)))
        self.assertIsNot(app._base, base)
        self.assertEqual(result['marks'], 2)
        self.assertGreater(result['ink_m'], center['ink_m'] * 1.8)
        paths = ET.fromstring(result['svg']).findall('.//{http://www.w3.org/2000/svg}polyline')
        self.assertEqual(len(paths), 2)
        for path in paths:
            points = path.attrib['points'].split()
            self.assertEqual(points[0], points[-1])
        archive = zipfile.ZipFile(io.BytesIO(base64.b64decode(app.export_request('zip'))))
        self.assertEqual(archive.read('drawing.svg').decode(), result['svg'])
        self.assertEqual(json.loads(archive.read('settings.json'))['parameters']['mode'], 'outline')
        layer = result['plot_plan']['passes'][0]['file']
        self.assertEqual(archive.read(layer).decode(), result['svg'])
        Image.open(io.BytesIO(archive.read('drawing.png'))).verify()

    def test_original_trace_keeps_native_black_pixels_and_exports_effective_settings(self):
        image = Image.new('RGBA', (2201, 1201), (0, 0, 0, 0))
        ink = ImageDraw.Draw(image)
        ink.line((20, 500, 2180, 500), fill='black')
        ink.line((20, 502, 2180, 502), fill='black')
        ink.point((10, 10), fill='black')
        buffer = io.BytesIO()
        image.save(buffer, format='PNG')
        app.load_source(io.BytesIO(buffer.getvalue()))
        request = self.request('trace')
        request['working_size'] = 120
        request['adjustments'] = dict(brightness=2.5, contrast=.25, invert=True)
        request['parameters'].update(preserve=True, downsample=8, polarity='bright',
                                     smooth=3, simplify=3, despeckle=100, gap_close=3)
        request['colors']['visible'] = [False] * 4
        result = json.loads(app.render_request(json.dumps(request)))
        self.assertEqual(result['working_dimensions'], [2201, 1201])
        self.assertEqual(result['marks'], 3)
        self.assertEqual(result['points'], 4323)
        self.assertEqual(result['layers'], [dict(name='Ink', color='#000000', count=3)])
        points = np.concatenate(app._base.paths).astype(int)
        original = np.asarray(app._source.convert('L')) == 0
        reconstructed = np.zeros_like(original)
        reconstructed[points[:, 1], points[:, 0]] = True
        np.testing.assert_array_equal(reconstructed, original)
        settings = result['settings']
        self.assertEqual(settings['working_size'], 'original')
        self.assertEqual(settings['adjustments'], dict(brightness=1, contrast=1, invert=False))
        self.assertEqual(settings['colors'], dict(mode='single', ink='#000000'))
        self.assertEqual(settings['parameters']['smooth'], 0)
        self.assertEqual(settings['parameters']['despeckle'], 0)
        archive = zipfile.ZipFile(io.BytesIO(base64.b64decode(app.export_request('zip'))))
        self.assertEqual(archive.read('drawing.svg').decode(), result['svg'])
        self.assertEqual(json.loads(archive.read('settings.json')), settings)

    def test_recolor_reuses_geometry_and_photo_changes_invalidate_it(self):
        request = self.request('terrain3d')
        app.render_request(json.dumps(request))
        base = app._base
        request['colors']['mode'] = 'subject'
        app.render_request(json.dumps(request))
        self.assertIs(app._base, base)
        request['parameters']['azimuth'] = -45
        app.render_request(json.dumps(request))
        self.assertIsNot(app._base, base)
        app.load_source(io.BytesIO(self.source_bytes))
        self.assertIsNone(app._base)

    def test_hidden_layers_disable_empty_export(self):
        request = self.request('points')
        request['colors']['visible'] = [False]*4
        result = json.loads(app.render_request(json.dumps(request)))
        self.assertEqual(result['marks'], 0)
        with self.assertRaises(ValueError):
            app.export_request('png')

    def test_voronoi_settings_and_dot_layers_survive_zip_export(self):
        request = self.request('voronoi')
        request['parameters'].update(n_points=600, iterations=8, seed=13)
        result = json.loads(app.render_request(json.dumps(request)))
        self.assertEqual(result['marks'], 600)
        svg = ET.fromstring(result['svg'])
        self.assertEqual(len(svg.findall('.//{http://www.w3.org/2000/svg}circle')), 600)
        self.assertFalse(svg.findall('.//{http://www.w3.org/2000/svg}polyline'))
        archive = zipfile.ZipFile(io.BytesIO(base64.b64decode(app.export_request('zip'))))
        settings = json.loads(archive.read('settings.json'))
        self.assertEqual(settings['method'], 'voronoi')
        self.assertEqual(settings['parameters']['iterations'], 8)
        self.assertEqual(settings['parameters']['seed'], 13)
        layers = [name for name in archive.namelist() if name.startswith('layers/')]
        self.assertEqual(sum(len(ET.fromstring(archive.read(name)).findall('.//{http://www.w3.org/2000/svg}circle'))
                             for name in layers), 600)

    def test_plot_plan_groups_pen_passes_and_uses_page_millimetres(self):
        drawing = app.pp.Drawing([[[0, 0], [3, 4]], [[6, 8]], [[10, 0], [10, 10]]], 100, 100,
                                 path_layers=['Blue', 'Red', 'Blue'],
                                 layer_colors={'Blue': '#0000ff', 'Red': '#ff0000', 'Empty': '#000000'})
        plan = app.plot_plan(drawing, dict(paper=(200, 200), margin=0, orientation='landscape', stroke_mm=.4))
        self.assertEqual(plan['marks'], 3)
        self.assertEqual([p['name'] for p in plan['passes']], ['Blue', 'Red'])
        self.assertEqual(plan['draw_mm'], 30)
        self.assertAlmostEqual(plan['travel_mm'], 2 * 65**.5, places=3)
        self.assertEqual(plan['passes'][1]['draw_mm'], 0)
        self.assertEqual(plan['passes'][1]['travel_mm'], 0)

    def test_pen_instructions_match_two_three_and_four_color_exports(self):
        for count in (2, 3, 4):
            request = self.request('points')
            request['colors'].update(n_layers=count, source='brightness')
            result = json.loads(app.render_request(json.dumps(request)))
            archive = zipfile.ZipFile(io.BytesIO(base64.b64decode(app.export_request('zip'))))
            plan = json.loads(archive.read('pen-plan.json'))
            self.assertEqual(plan, result['plot_plan'])
            instructions = archive.read('PEN_ORDER.txt').decode()
            self.assertIn('does NOT pause', instructions)
            self.assertIn('status "completed"', instructions)
            for number, item in enumerate(plan['passes'], 1):
                self.assertEqual(number, item['number'])
                self.assertIn(item['file'], archive.namelist())
                self.assertIn(item['color'], instructions)
                self.assertIn(item['file'], instructions)
        request['colors']['visible'] = [False, True, False, True]
        result = json.loads(app.render_request(json.dumps(request)))
        self.assertEqual([p['number'] for p in result['plot_plan']['passes']], list(range(1, len(result['plot_plan']['passes']) + 1)))


if __name__ == '__main__':
    unittest.main()
