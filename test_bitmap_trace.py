"""Brightness-cutoff geometry, source fidelity, and export regressions."""
import io
import unittest
import xml.etree.ElementTree as ET

import numpy as np
from PIL import Image, ImageDraw

import photoplot as pp
from potrace_backend import brightness_mask, native_library

try:
    native_library()
    HAS_POTRACE = True
except RuntimeError:
    HAS_POTRACE = False


class BrightnessMaskTests(unittest.TestCase):
    def test_inkscape_rgb_average_alpha_and_threshold_direction(self):
        image = Image.new('RGBA', (7, 1))
        image.putdata([(255, 0, 0, 255), (0, 255, 0, 255), (0, 0, 255, 255),
                       (0, 0, 0, 0), (0, 0, 0, 128), (115, 115, 115, 255), (116, 116, 116, 255)])
        np.testing.assert_array_equal(brightness_mask(image, .45)[0],
                                      [True, True, True, False, False, True, False])
        self.assertTrue(brightness_mask(image, .6)[0, 4])
        self.assertFalse(brightness_mask(image, 0).any())


@unittest.skipUnless(HAS_POTRACE, 'Native notebook tracing requires libpotrace; browser uses bundled WASM.')
class BitmapTraceTests(unittest.TestCase):
    def setUp(self):
        image = Image.new('RGBA', (240, 180), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.ellipse((20, 15, 125, 135), fill='black')
        draw.ellipse((35, 30, 110, 120), fill=(0, 0, 0, 0))
        draw.line((155, 20, 200, 80, 155, 145), fill='black', width=9)
        self.photo = pp.Photo(image, verbose=False)

    def test_curve_topology_holes_and_native_resolution(self):
        drawing = pp.trace_bitmap(self.photo)
        self.assertEqual((drawing.width, drawing.height), self.photo.img.size)
        self.assertEqual(len(drawing.curves), 3)
        self.assertTrue(all(4 in codes and codes[-1] == 79 for _, codes in drawing.curves))
        buffer = io.BytesIO()
        fig = drawing.figure(dpi=100)
        fig.savefig(buffer, format='png', dpi=100)
        pp.plt.close(fig)
        with Image.open(buffer) as png:
            self.assertLess(png.getpixel((25, 75))[0], 20)
            self.assertGreater(png.getpixel((72, 75))[0], 250)

    def test_speckles_preserve_small_marks_on_request(self):
        image = Image.new('RGB', (12, 10), 'white')
        image.putpixel((5, 5), (0, 0, 0))
        photo = pp.Photo(image, verbose=False)
        self.assertEqual(len(pp.trace_bitmap(photo)), 0)
        self.assertEqual(len(pp.trace_bitmap(photo, speckles=0)), 1)

    def test_blank_solid_border_and_inversion(self):
        white = pp.Photo(Image.new('RGB', (20, 30), 'white'), verbose=False)
        self.assertEqual(len(pp.trace_bitmap(white)), 0)
        solid = pp.trace_bitmap(white, invert=True, corners=0)
        self.assertEqual(len(solid), 1)
        vertices, codes = solid.curves[0]
        np.testing.assert_allclose(vertices.min(axis=0), [0, 0])
        np.testing.assert_allclose(vertices.max(axis=0), [20, 30])
        self.assertNotIn(4, codes)

    def test_export_and_layer_selection_keep_cubics(self):
        filled = pp.trace_bitmap(self.photo)
        paths = pp.trace_bitmap(self.photo, output='paths')
        ns = '{http://www.w3.org/2000/svg}'
        fill_nodes = ET.fromstring(filled.to_svg()).findall('.//' + ns + 'path')
        pen_nodes = ET.fromstring(paths.to_svg()).findall('.//' + ns + 'path')
        self.assertEqual(len(fill_nodes), 1)
        self.assertEqual(fill_nodes[0].get('d'), ' '.join(n.get('d') for n in pen_nodes))
        self.assertEqual(fill_nodes[0].get('fill'), '#000000')
        self.assertEqual(fill_nodes[0].get('stroke'), 'none')
        self.assertEqual(filled.to_svg(), filled.select_layers(['Ink']).to_svg())
        self.assertEqual(len(filled.select_layers([])), 0)
        self.assertIsInstance(pp.color_layers(filled, self.photo, mode='single'), pp.BitmapDrawing)
        self.assertEqual(filled.pen_plan()['passes'][0]['marks'], 3)

    def test_png_uses_filled_shapes_and_same_holes(self):
        from photo_explorer import drawing_png
        drawing = pp.trace_bitmap(self.photo)
        first = drawing_png(drawing, stroke_mm=.1)
        second = drawing_png(drawing, stroke_mm=1.5)
        self.assertEqual(first, second, 'Pen width must not inflate filled silhouettes')
        self.assertEqual(Image.open(io.BytesIO(first)).format, 'PNG')

    def test_parameters_validate_and_do_not_mutate_source(self):
        before = np.array(self.photo.trace_image)
        for kwargs in [dict(cutoff=-.1), dict(speckles=1.5), dict(corners=2),
                       dict(optimize=-1), dict(output='centerline')]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                pp.trace_bitmap(self.photo, **kwargs)
        pp.trace_bitmap(self.photo, downsample=8)
        np.testing.assert_array_equal(before, self.photo.trace_image)

    def test_notebook_bitmap_controls_and_effective_settings(self):
        from photo_explorer import PhotoExplorer
        ex = PhotoExplorer()
        ex.auto.value = False
        self.addCleanup(ex.widget.close)
        ex.load(self.photo.trace_image)
        ex.method.value = 'bitmap'
        ex.render()
        self.assertIsInstance(ex.drawing, pp.BitmapDrawing, ex.status.value)
        self.assertEqual(ex.settings()['working_size'], 'original')
        self.assertTrue(ex.resolution.disabled)
        self.assertFalse(ex.params['bitmap']['corners'].disabled)
        ex.bitmap_output.value = 'paths'
        ex.render()
        self.assertFalse(ex.drawing.filled)
        self.assertFalse(ex.stroke.disabled)


if __name__ == '__main__':
    unittest.main()
