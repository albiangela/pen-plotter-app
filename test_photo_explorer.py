"""Run with: python -m unittest -v test_photo_explorer"""

import io
import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from PIL import Image

import photoplot as pp
from photo_explorer import PhotoExplorer, drawing_png


def sample_photo(width=240, height=180):
    y, x = np.mgrid[:height, :width]
    intensity = np.clip(220 - 180 * np.exp(-((x - width / 2) ** 2 + (y - height / 2) ** 2)
                                          / (width / 5) ** 2) + 20 * np.sin(x / 12), 0, 255)
    return Image.fromarray(intensity.astype("uint8")).convert("RGB")


class GeometryTests(unittest.TestCase):
    def test_all_methods_make_finite_paths_inside_odd_sized_photo(self):
        photo = pp.Photo(sample_photo(241, 183), verbose=False)
        for fn, args in [(pp.topo_contours, {}), (pp.channel_lines, {"min_span": 0}),
                         (pp.ridgelines, {}), (pp.crosshatch, {}), (pp.circle_halftone, {}),
                         (pp.circle_scribble, {}), (pp.terrain_3d, {}), (pp.terrain_3d, {"style": "city"}),
                         (pp.point_art, {}), (pp.voronoi_stipple, {})]:
            with self.subTest(method=fn.__name__):
                drawing = fn(photo, **args)
                self.assertGreater(len(drawing), 0)
                pts = np.concatenate(drawing.paths)
                self.assertTrue(np.isfinite(pts).all())
                self.assertTrue((pts >= 0).all())
                self.assertTrue((pts <= [drawing.width, drawing.height]).all())

    def test_uniform_images_and_tiny_photos_do_not_crash(self):
        for size in [(2, 2), (3, 11), (60, 80)]:
            for value in (0, 255):
                photo = pp.Photo(Image.new("RGB", size, (value,) * 3), verbose=False)
                for fn in (pp.topo_contours, pp.channel_lines, pp.ridgelines, pp.crosshatch,
                           pp.circle_halftone, pp.circle_scribble, pp.terrain_3d, pp.point_art,
                           pp.voronoi_stipple):
                    with self.subTest(size=size, value=value, method=fn.__name__):
                        drawing = fn(photo, downsample=8)
                        for path in drawing.paths:
                            self.assertTrue(np.isfinite(path).all())

    def test_crosshatch_shades_dark_more_than_white(self):
        white = pp.Photo(Image.new("RGB", (120, 90), "white"), verbose=False)
        black = pp.Photo(Image.new("RGB", (120, 90), "black"), verbose=False)
        self.assertEqual(len(pp.crosshatch(white)), 0)
        one = pp.crosshatch(black, layers=1)
        three = pp.crosshatch(black, layers=3)
        self.assertGreater(three.pen_down, one.pen_down * 2)

    def test_3d_occlusion_splits_edges_at_surface_intersections(self):
        # A foreground square hides the middle of a horizontal background line.
        faces = np.array([[[0, 0, 1], [2, 0, 1], [2, 2, 1]],
                          [[0, 0, 1], [2, 2, 1], [0, 2, 1]]], float)
        line = np.array([[-1, 1, 0], [3, 1, 0]], float)
        clipped = pp._visible_3d_paths([line], faces)
        self.assertEqual(len(clipped), 2)
        np.testing.assert_allclose(clipped[0], [[-1, 1], [0, 1]], atol=1e-8)
        np.testing.assert_allclose(clipped[1], [[2, 1], [3, 1]], atol=1e-8)
        # A line on the surface, and one in front of it, must remain whole.
        for z in (1, 2):
            line[:, 2] = z
            visible = pp._visible_3d_paths([line], faces)
            self.assertEqual(len(visible), 1)
            np.testing.assert_allclose(visible[0], line[:, :2])
        # A rising edge crosses the occluder's depth plane halfway along.
        crossing = np.array([[0.5, 1, 0], [1.5, 1, 2]])
        visible = pp._visible_3d_paths([crossing], faces)
        self.assertEqual(len(visible), 1)
        np.testing.assert_allclose(visible[0], [[1, 1], [1.5, 1]], atol=1e-7)

    def test_3d_styles_rotate_and_hide_geometry_at_all_camera_quadrants(self):
        photo = pp.Photo(sample_photo(121, 93), verbose=False)
        for style in ("landscape", "city"):
            results = []
            for azimuth in (-135, -45, 0, 45, 90, 135, 180):
                with self.subTest(style=style, azimuth=azimuth):
                    params = dict(style=style, grid_size=12, azimuth=azimuth, elevation=15, relief=0.6)
                    drawing = pp.terrain_3d(photo, **params)
                    wireframe = pp.terrain_3d(photo, hidden_lines=False, **params)
                    self.assertGreater(drawing.pen_down, 0)
                    self.assertLess(drawing.pen_down, wireframe.pen_down)
                    points = np.concatenate(drawing.paths)
                    self.assertTrue(np.isfinite(points).all())
                    self.assertTrue((points >= 0).all())
                    self.assertTrue((points <= [drawing.width, drawing.height]).all())
                    results.append(drawing.to_svg())
            self.assertEqual(len(set(results)), len(results))

    def test_3d_flat_terrain_and_city_tones_have_expected_structure(self):
        photo = pp.Photo(Image.new("RGB", (80, 60), "black"), verbose=False)
        landscape = pp.terrain_3d(photo, grid_size=8)
        self.assertEqual(len(landscape), 9 + 7)  # two crossing families, no duplicate base
        city = pp.terrain_3d(photo, style="city", grid_size=8)
        self.assertEqual(len(city), 1)  # zero heights leave the ground outline
        towers = pp.terrain_3d(photo, style="city", grid_size=8, property="darkness")
        self.assertGreater(len(towers), len(city))
        self.assertGreater(towers.pen_down, city.pen_down)
        for size in ((2, 2), (3, 11)):
            for style in ("landscape", "city"):
                tiny = pp.Photo(Image.new("RGB", size, "white"), verbose=False)
                result = pp.terrain_3d(tiny, style=style, downsample=8, elevation=85)
                self.assertTrue(np.isfinite(np.concatenate(result.paths)).all())

    def test_3d_base_can_be_removed_without_moving_surface_or_colors(self):
        photo = pp.Photo(Image.new('RGB', (120, 90), 'white'), verbose=False)
        for style in ('landscape', 'city'):
            for hidden in (True, False):
                settings = dict(style=style, hidden_lines=hidden, grid_size=6)
                framed = pp.terrain_3d(photo, **settings)
                bare = pp.terrain_3d(photo, show_base=False, **settings)
                self.assertGreater(framed.pen_down, bare.pen_down)
                self.assertGreater(len(bare), 0)
                self.assertEqual((bare.width, bare.height), (framed.width, framed.height))
                for path, source in zip(bare.paths, bare.source_paths):
                    matches = [i for i, p in enumerate(framed.paths) if p.shape == path.shape and np.allclose(p, path)]
                    self.assertTrue(matches)
                    np.testing.assert_allclose(source, framed.source_paths[matches[0]])
        dark = pp.Photo(Image.new('RGB', (120, 90), 'black'), verbose=False)
        self.assertEqual(len(pp.terrain_3d(dark, style='city', show_base=False)), 0)

    def test_3d_rejects_invalid_settings(self):
        photo = pp.Photo(sample_photo(), verbose=False)
        for params in ({"grid_size": 0}, {"grid_size": 101}, {"grid_size": 12.5}, {"relief": -1},
                       {"azimuth": float("nan")}, {"elevation": 0}, {"elevation": 90}, {"blur": -1},
                       {"gamma": 0}, {"threshold": 1}, {"street_gap": 100}, {"downsample": 0},
                       {"style": "bad"}, {"property": "bad"}):
            with self.subTest(params=params), self.assertRaises(ValueError):
                pp.terrain_3d(photo, **params)

    def test_subject_outlines_remain_closed_after_smoothing(self):
        y, x = np.mgrid[:180, :240]
        circle = np.where((x - 120) ** 2 + (y - 90) ** 2 < 40 ** 2, 0, 255).astype("uint8")
        photo = pp.Photo(Image.fromarray(circle), feature="dark", layout="subject", verbose=False)
        drawing = pp.channel_lines(photo, min_span=0, step=3, smooth=2)
        self.assertGreater(len(drawing), 0)
        for path in drawing.paths:
            np.testing.assert_array_equal(path[0], path[-1])

    def test_circle_radii_follow_tone_and_gamma_and_paths_are_closed(self):
        gradient = np.tile(np.linspace(0, 255, 120).astype("uint8"), (60, 1))
        photo = pp.Photo(Image.fromarray(gradient), verbose=False)
        kwargs = dict(spacing=12, blur=0, downsample=1, threshold=0, min_radius=0, grid="square")
        dark = pp.circle_halftone(photo, **kwargs)
        bright = pp.circle_halftone(photo, property="brightness", **kwargs)
        high_gamma = pp.circle_halftone(photo, gamma=2, **kwargs)
        radii = []
        for path in dark.paths:
            np.testing.assert_array_equal(path[0], path[-1])
            center = (path.min(axis=0) + path.max(axis=0)) / 2
            distances = np.linalg.norm(path - center, axis=1)
            np.testing.assert_allclose(distances, distances[0], atol=1e-10)
            self.assertLessEqual(distances[0], 12 * 0.45 + 1e-10)
            radii.append(distances[0])
        self.assertEqual(len(dark), 50)
        self.assertTrue((np.diff(radii[:10]) < 0).all())  # dark -> light on the first row
        bright_radii = [np.ptp(p[:, 0]) / 2 for p in bright.paths[:10]]
        self.assertTrue((np.diff(bright_radii) > 0).all())
        self.assertEqual(len(high_gamma), len(dark))
        self.assertTrue(all(np.ptp(p[:, 0]) / 2 < r for p, r in zip(high_gamma.paths, radii)))

    def test_circle_properties_distinguish_flat_tone_edges_and_colour(self):
        white = pp.Photo(Image.new("RGB", (120, 90), "white"), verbose=False)
        black = pp.Photo(Image.new("RGB", (120, 90), "black"), verbose=False)
        red = pp.Photo(Image.new("RGB", (120, 90), "red"), verbose=False)
        self.assertEqual(len(pp.circle_halftone(white)), 0)
        self.assertGreater(len(pp.circle_halftone(black)), 0)
        self.assertEqual(len(pp.circle_halftone(white, property="edges")), 0)
        self.assertEqual(len(pp.circle_halftone(white, property="saturation")), 0)
        self.assertGreater(len(pp.circle_halftone(red, property="saturation")), 0)
        self.assertGreater(len(pp.circle_halftone(pp.Photo(sample_photo(), verbose=False), property="edges")), 0)
        self.assertEqual(len(pp.circle_halftone(black, min_radius=6)), 0)

    def test_circle_invalid_settings_raise_clear_errors(self):
        photo = pp.Photo(sample_photo(), verbose=False)
        for args in ({"spacing": 0}, {"gamma": 0}, {"threshold": 1}, {"radius_scale": 0.6},
                     {"blur": -1}, {"spacing": float("nan")}, {"grid": "bad"}, {"property": "bad"},
                     {"overlap": -1}, {"overlap": 201}, {"overlap": float("nan")}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                pp.circle_halftone(photo, **args)

    def test_overlap_enlarges_circles_on_fixed_centers_and_preserves_bounds(self):
        photo = pp.Photo(Image.new("RGB", (120, 90), "black"), verbose=False)
        for grid in ("square", "staggered"):
            with self.subTest(grid=grid):
                separate = pp.circle_halftone(photo, grid=grid)
                overlapping = pp.circle_halftone(photo, grid=grid, overlap=100)
                self.assertEqual(len(separate), len(overlapping))
                interior = []
                for before, after in zip(separate.paths, overlapping.paths):
                    center = (before.min(axis=0) + before.max(axis=0)) / 2
                    np.testing.assert_allclose((after.min(axis=0) + after.max(axis=0)) / 2, center)
                    np.testing.assert_array_equal(after[0], after[-1])
                    self.assertTrue((after >= 0).all())
                    self.assertTrue((after <= [120, 90]).all())
                    r = np.ptp(after[:, 0]) / 2
                    if min(*center, 120 - center[0], 90 - center[1]) > 12:
                        self.assertAlmostEqual(r, np.ptp(before[:, 0]))  # double the original radius
                        interior.append((center, r))
                a, b = interior[:2]
                self.assertGreater(a[1] + b[1], np.linalg.norm(a[0] - b[0]))

    def test_zoom_viewport_reaches_page_edges_and_scales_stroke(self):
        drawing = pp.Drawing([np.array([[10, 0], [10, 100]]), np.array([[90, 0], [90, 100]])], 100, 100)
        def pixels(**view):
            return np.array(Image.open(io.BytesIO(drawing_png(
                drawing, paper=(100, 100), margin=0, stroke_mm=1, dpi=100, **view))).convert("L"))
        whole = pixels()
        center = pixels(zoom=2)
        left = pixels(zoom=2, pan_x=0)
        right = pixels(zoom=2, pan_x=1)
        self.assertEqual(whole.shape, left.shape)
        self.assertEqual(center.min(), 255)  # both lines lie outside the centre crop
        left_columns = np.flatnonzero(left[left.shape[0] // 2] < 128)
        right_columns = np.flatnonzero(right[right.shape[0] // 2] < 128)
        self.assertAlmostEqual(left_columns.mean() / left.shape[1], 0.2, delta=0.01)
        self.assertAlmostEqual(right_columns.mean() / right.shape[1], 0.8, delta=0.01)
        whole_columns = np.flatnonzero(whole[whole.shape[0] // 2] < 128)
        self.assertAlmostEqual(len(left_columns), len(whole_columns), delta=2)  # one 2× line vs two 1× lines

    def test_scribble_seed_is_repeatable_and_changes_the_variation(self):
        photo = pp.Photo(sample_photo(), verbose=False)
        first = pp.circle_scribble(photo, seed=7)
        repeat = pp.circle_scribble(photo, seed=7)
        other = pp.circle_scribble(photo, seed=8)
        self.assertGreater(len(first), 0)
        self.assertEqual(len(first), len(repeat))
        for a, b in zip(first.paths, repeat.paths):
            np.testing.assert_array_equal(a, b)
        self.assertNotEqual(first.to_svg(), other.to_svg())
        self.assertEqual(pp.circle_scribble(photo, seed=7, irregularity=0).to_svg(),
                         pp.circle_scribble(photo, seed=8, irregularity=0).to_svg())

    def test_scribble_has_continuous_loops_and_tone_controls_ink(self):
        black = pp.Photo(Image.new("RGB", (120, 90), "black"), verbose=False)
        gray = pp.Photo(Image.new("RGB", (120, 90), (128, 128, 128)), verbose=False)
        white = pp.Photo(Image.new("RGB", (120, 90), "white"), verbose=False)
        dark_drawing = pp.circle_scribble(black, irregularity=0)
        self.assertEqual(len(pp.circle_scribble(white)), 0)
        self.assertGreater(dark_drawing.pen_down, pp.circle_scribble(gray, irregularity=0).pen_down)
        self.assertGreater(pp.circle_scribble(black, density=3, irregularity=0).pen_down, dark_drawing.pen_down)
        path = dark_drawing.paths[0]
        self.assertGreater(len(path), 100)
        self.assertFalse(np.allclose(path[0], path[-1]))
        self.assertTrue((np.diff(path[:, 0]) < 0).any())  # curls backwards around each loop
        self.assertTrue((np.diff(path[:, 0]) > 0).any())
        self.assertGreater(len(pp.circle_scribble(white, property="brightness")), 0)
        self.assertEqual(len(pp.circle_scribble(white, property="edges")), 0)

    def test_scribble_lifts_pen_across_blank_regions(self):
        pixels = np.full((90, 120), 255, dtype="uint8")
        pixels[:, 10:50] = pixels[:, 70:110] = 0
        photo = pp.Photo(Image.fromarray(pixels), verbose=False)
        drawing = pp.circle_scribble(photo, radius=2, downsample=1, blur=0)
        self.assertGreater(len(drawing), 0)
        for path in drawing.paths:
            self.assertTrue((path[:, 0] < 60).all() or (path[:, 0] > 60).all())

    def test_scribble_irregularity_breaks_horizontal_rows_and_backtracks(self):
        photo = pp.Photo(Image.new("RGB", (360, 240), "black"), verbose=False)
        settings = dict(spacing=12, radius=0.5, density=0.5, blur=0)
        regular = pp.circle_scribble(photo, irregularity=0, **settings)
        # Tiny loops isolate the direction of the stroke from the curls.
        self.assertTrue(all(np.ptp(p[:, 1]) <= 1.01 for p in regular.paths))
        for seed in (7, 13):
            with self.subTest(seed=seed):
                wandering = pp.circle_scribble(photo, irregularity=1, seed=seed, **settings)
                long_paths = [p for p in wandering.paths if np.ptp(p[:, 0]) > photo.W / 2]
                self.assertGreater(len(long_paths), 0)
                self.assertGreater(np.median([np.ptp(p[:, 1]) for p in long_paths]), 4 * settings['spacing'])
                reversals = []
                for path in long_paths:
                    dx = np.diff(path[:, 0])
                    reversals.append(min(np.mean(dx < 0), np.mean(dx > 0)))
                self.assertGreater(np.median(reversals), 0.05)
                points = np.concatenate(wandering.paths)
                self.assertTrue(np.isfinite(points).all())
                self.assertTrue((points >= 0).all())
                self.assertTrue((points <= [photo.W, photo.H]).all())

    def test_scribble_rejects_invalid_settings(self):
        photo = pp.Photo(sample_photo(), verbose=False)
        for args in ({"radius": 0}, {"density": 0}, {"spacing": 0}, {"irregularity": 2},
                     {"seed": -1}, {"seed": 1.5}, {"threshold": 1}, {"blur": -1},
                     {"gamma": float("nan")}, {"property": "bad"},
                     {"radius_variation": -0.1}, {"radius_variation": 1.1},
                     {"radius_variation": float("nan")}, {"regular_rows": -1},
                     {"regular_rows": 101}, {"regular_rows": float("inf")}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                pp.circle_scribble(photo, **args)

    def test_scribble_radius_variation_works_on_regular_rows(self):
        photo = pp.Photo(Image.new("RGB", (360, 180), "black"), verbose=False)
        settings = dict(spacing=20, radius=3, density=2, irregularity=0, blur=0)
        uniform = pp.circle_scribble(photo, radius_variation=0, **settings)
        varied = pp.circle_scribble(photo, radius_variation=0.8, **settings)
        self.assertEqual(len(varied), len(uniform))
        # Inspect successive loop peaks away from the border taper. Uniform
        # image tones should still allow loops of different sizes on a row.
        amplitudes = []
        for row, path in enumerate(varied.paths):
            dy = np.diff(path[:, 1])
            peaks = np.flatnonzero(dy[:-1] * dy[1:] < 0) + 1
            peaks = peaks[(path[peaks, 0] > 20) & (path[peaks, 0] < 340)]
            amplitudes.extend(abs(path[peaks, 1] - (row + 0.5) * settings['spacing']))
        self.assertGreater(np.std(amplitudes), 0.5)
        self.assertLess(min(amplitudes), settings['radius'] * 0.7)
        self.assertGreater(max(amplitudes), settings['radius'] * 1.3)
        self.assertEqual(varied.to_svg(), pp.circle_scribble(photo, radius_variation=0.8, **settings).to_svg())
        self.assertNotEqual(varied.to_svg(), pp.circle_scribble(photo, radius_variation=0.8, seed=8, **settings).to_svg())
        all_regular = pp.circle_scribble(photo, radius_variation=0.8, regular_rows=100,
                                        **{**settings, 'irregularity': 1})
        self.assertEqual(varied.to_svg(), all_regular.to_svg())

    def test_scribble_can_mix_regular_and_wandering_rows(self):
        photo = pp.Photo(Image.new("RGB", (360, 240), "black"), verbose=False)
        drawing = pp.circle_scribble(photo, spacing=12, radius=0.5, density=0.5,
                                    irregularity=1, radius_variation=0, regular_rows=50)
        regular = [p for p in drawing.paths if np.ptp(p[:, 1]) <= 1.01 and np.ptp(p[:, 0]) > 350]
        self.assertEqual(len(regular), 10)  # half the 20 source rows
        self.assertTrue(any(np.ptp(p[:, 1]) > 48 for p in drawing.paths))
        points = np.concatenate(drawing.paths)
        self.assertTrue(np.isfinite(points).all())
        self.assertTrue((points >= 0).all())
        self.assertTrue((points <= [photo.W, photo.H]).all())


class PointArtTests(unittest.TestCase):
    def test_points_are_isolated_bounded_repeatable_and_seeded(self):
        photo = pp.Photo(sample_photo(241, 183), verbose=False)
        drawing = pp.point_art(photo, jitter=1, seed=7)
        self.assertGreater(len(drawing), 0)
        self.assertTrue(all(path.shape == (1, 2) for path in drawing.paths))
        self.assertEqual(drawing.n_points, len(drawing))
        self.assertEqual(drawing.pen_down, 0)
        points = np.concatenate(drawing.paths)
        self.assertTrue((points >= 0).all())
        self.assertTrue((points <= [241, 183]).all())
        self.assertEqual(drawing.to_svg(), pp.point_art(photo, jitter=1, seed=7).to_svg())
        self.assertNotEqual(drawing.to_svg(), pp.point_art(photo, jitter=1, seed=8).to_svg())
        for path, source in zip(drawing.paths, drawing.source_paths):
            np.testing.assert_array_equal(path, source)

    def test_tone_density_gamma_and_spacing_control_dot_count(self):
        white = pp.Photo(Image.new('RGB', (120, 90), 'white'), verbose=False)
        black = pp.Photo(Image.new('RGB', (120, 90), 'black'), verbose=False)
        gray = pp.Photo(Image.new('RGB', (120, 90), (128,) * 3), verbose=False)
        params = dict(property='darkness', spacing=6, blur=0)
        full = pp.point_art(black, **params)
        middle = pp.point_art(gray, **params)
        self.assertEqual(len(pp.point_art(white, **params)), 0)
        self.assertEqual(len(full), 20 * 15)
        self.assertGreater(len(middle), 0)
        self.assertLess(len(middle), len(full))
        self.assertLess(len(pp.point_art(gray, gamma=2, **params)), len(middle))
        self.assertLess(len(pp.point_art(gray, density=0.25, **params)), len(middle))
        self.assertEqual(len(pp.point_art(black, density=0, **params)), 0)
        self.assertGreater(len(pp.point_art(black, property='darkness', spacing=3)), len(full))
        self.assertEqual(len(pp.point_art(white, property='brightness', spacing=6)), len(full))
        self.assertEqual(len(pp.point_art(white, property='edges')), 0)
        red = pp.Photo(Image.new('RGB', (120, 90), 'red'), verbose=False)
        self.assertGreater(len(pp.point_art(red, property='saturation')), 0)
        self.assertEqual(len(pp.point_art(white, property='saturation')), 0)

    def test_auto_finds_light_or_dark_subjects(self):
        pixels = np.zeros((90, 120), dtype='uint8')
        pixels[20:70, 30:90] = 255
        light = pp.Photo(Image.fromarray(pixels), verbose=False)
        dark = pp.Photo(Image.fromarray(255 - pixels), verbose=False)
        first = pp.point_art(light, blur=0, threshold=0.5)
        second = pp.point_art(dark, blur=0, threshold=0.5)
        self.assertEqual(first.to_svg(), second.to_svg())
        self.assertGreater(len(first), 0)
        points = np.concatenate(first.paths)
        self.assertTrue((points > [28, 18]).all())
        self.assertTrue((points < [92, 72]).all())

    def test_dots_render_at_fixed_size_without_connecting_lines(self):
        drawing = pp.Drawing([[[20, 50]], [[80, 50]]], 100, 100)
        page = dict(paper=(100, 100), margin=0, dpi=254)
        small = np.asarray(Image.open(io.BytesIO(drawing_png(drawing, stroke_mm=0.4, **page))).convert('L'))
        large = np.asarray(Image.open(io.BytesIO(drawing_png(drawing, stroke_mm=0.8, **page))).convert('L'))
        self.assertGreater((small < 128).sum(), 0)
        self.assertAlmostEqual((large < 128).sum() / (small < 128).sum(), 4, delta=0.7)
        self.assertEqual(small[:, 400:600].min(), 255)  # white space between the dots
        svg = ET.fromstring(drawing.to_svg(paper=(100, 100), margin=0, stroke_mm=0.8))
        circles = svg.findall('.//{http://www.w3.org/2000/svg}circle')
        self.assertEqual(len(circles), 2)
        self.assertEqual(svg.findall('.//{http://www.w3.org/2000/svg}polyline'), [])
        self.assertEqual([float(c.attrib['r']) for c in circles], [0.4, 0.4])
        self.assertEqual([float(c.attrib['cx']) for c in circles], [20, 80])
        self.assertTrue(all(c.attrib['fill'] == '#000000' and c.attrib['stroke'] == 'none' for c in circles))

    def test_coloring_and_optimization_keep_each_dot_whole(self):
        photo = pp.Photo(Image.fromarray(np.tile(np.arange(256, dtype='uint8'), (10, 1))), verbose=False)
        photo.bw = photo.img.convert('L')
        drawing = pp.Drawing([[[200, 5]], [[50, 5]]], 256, 10)
        colored = pp.color_layers(drawing, photo, source='brightness', threshold=0.5)
        self.assertEqual(colored.path_layers, ['Subject', 'Background'])
        self.assertTrue(all(p.shape == (1, 2) for p in colored.paths))
        ordered = colored.optimize()
        self.assertEqual(ordered.path_layers, ['Background', 'Subject'])
        self.assertEqual(ordered.layer_colors, colored.layer_colors)
        self.assertEqual(len(ordered.select_layers(['Subject'])), 1)
        bands = pp.color_layers(drawing, photo, mode='bands', n_layers=4, source='brightness')
        self.assertEqual(bands.path_layers, ['Tone 4', 'Tone 1'])
        self.assertTrue(all(p.shape == (1, 2) for p in bands.paths))

    def test_invalid_point_settings_raise_clear_errors(self):
        photo = pp.Photo(sample_photo(), verbose=False)
        for params in ({'spacing': 0}, {'density': -1}, {'density': 2}, {'jitter': 2}, {'gamma': 0},
                       {'blur': -1}, {'threshold': 1}, {'seed': -1}, {'seed': 1.5}, {'downsample': 0},
                       {'spacing': float('nan')}, {'seed': float('inf')}, {'property': 'bad'}):
            with self.subTest(params=params), self.assertRaises(ValueError):
                pp.point_art(photo, **params)


class VoronoiStippleTests(unittest.TestCase):
    def test_one_dot_moves_to_weighted_centroid(self):
        pixels = np.tile(np.arange(20, 220, 4, dtype='uint8'), (31, 1))
        photo = pp.Photo(Image.fromarray(pixels), verbose=False)
        photo.bw = Image.fromarray(pixels)
        drawing = pp.voronoi_stipple(photo, n_points=1, iterations=1, property='brightness',
                                    blur=0, downsample=1, threshold=0)
        y, x = np.indices(pixels.shape)
        weights = (pixels / 255) ** 2
        expected = [(weights * x).sum() / weights.sum(), (weights * y).sum() / weights.sum()]
        np.testing.assert_allclose(drawing.paths[0][0], expected, atol=1e-10)

    def test_relaxation_reduces_voronoi_energy_and_is_repeatable(self):
        photo = pp.Photo(Image.new('RGB', (80, 60), 'black'), verbose=False)
        params = dict(n_points=120, property='darkness', blur=0, downsample=1, seed=7)
        initial = pp.voronoi_stipple(photo, iterations=0, **params)
        relaxed = pp.voronoi_stipple(photo, iterations=15, **params)
        y, x = np.indices((60, 80))
        samples = np.column_stack([x.ravel(), y.ravel()])
        def energy(drawing):
            centers = np.concatenate(drawing.paths)
            return ((samples[:, None] - centers) ** 2).sum(axis=2).min(axis=1).sum()
        self.assertLess(energy(relaxed), energy(initial) * 0.8)
        self.assertEqual(len(relaxed), 120)
        self.assertEqual(len(np.unique(np.concatenate(relaxed.paths), axis=0)), 120)
        self.assertTrue(all(path.shape == (1, 2) for path in relaxed.paths))
        self.assertEqual(relaxed.to_svg(), pp.voronoi_stipple(photo, iterations=15, **params).to_svg())
        self.assertNotEqual(relaxed.to_svg(), pp.voronoi_stipple(photo, iterations=15, **{**params, 'seed': 8}).to_svg())

    def test_tones_cutoff_and_auto_property_guide_density(self):
        pixels = np.full((80, 120), 200, dtype='uint8')
        pixels[:, :60] = 0
        photo = pp.Photo(Image.fromarray(pixels), verbose=False)
        photo.bw = Image.fromarray(pixels)
        params = dict(n_points=180, iterations=20, blur=0, downsample=1)
        drawing = pp.voronoi_stipple(photo, property='darkness', **params)
        points = np.concatenate(drawing.paths)
        self.assertGreater((points[:, 0] < 60).sum(), 2 * (points[:, 0] >= 60).sum())
        clipped = pp.voronoi_stipple(photo, property='darkness', threshold=0.9, **params)
        self.assertTrue((np.concatenate(clipped.paths)[:, 0] < 60).all())
        pixels = np.zeros((80, 120), dtype='uint8')
        pixels[20:60, 30:90] = 255
        light = pp.Photo(Image.fromarray(pixels), verbose=False)
        dark = pp.Photo(Image.fromarray(255 - pixels), verbose=False)
        self.assertEqual(pp.voronoi_stipple(light, **params).to_svg(),
                         pp.voronoi_stipple(dark, **params).to_svg())

    def test_blank_tiny_and_invalid_inputs(self):
        white = pp.Photo(Image.new('RGB', (2, 2), 'white'), verbose=False)
        self.assertEqual(len(pp.voronoi_stipple(white, property='darkness')), 0)
        self.assertEqual(len(pp.voronoi_stipple(white, property='brightness', n_points=100)), 4)
        for params in ({'n_points': 0}, {'n_points': 1.5}, {'iterations': -1}, {'iterations': 2.5},
                       {'gamma': 0}, {'blur': -1}, {'threshold': 1}, {'seed': -1},
                       {'seed': 1.5}, {'downsample': 0}, {'n_points': float('nan')},
                       {'iterations': float('inf')}, {'property': 'bad'}):
            with self.subTest(params=params), self.assertRaises(ValueError):
                pp.voronoi_stipple(white, **params)


class ColorLayerTests(unittest.TestCase):
    def test_splits_follow_source_coordinates_and_preserve_line_length(self):
        pixels = np.tile(np.arange(256, dtype='uint8'), (8, 1))
        photo = pp.Photo(Image.fromarray(pixels), verbose=False)
        photo.bw = Image.fromarray(pixels)
        drawing = pp.Drawing([[[20, 100], [120, 50]]], 140, 120,
                             source_paths=[[[0, 3], [255, 3]]])
        colored = pp.color_layers(drawing, source="brightness", photo=photo, threshold=0.5)
        self.assertEqual(colored.path_layers, ["Background", "Subject"])
        np.testing.assert_allclose(colored.paths[0][-1], [70, 75])
        np.testing.assert_allclose(colored.paths[1][0], [70, 75])
        np.testing.assert_allclose(colored.source_paths[0][-1], [127.5, 3])
        self.assertAlmostEqual(colored.pen_down, drawing.pen_down)
        bands = pp.color_layers(drawing, photo, mode="bands", source="brightness", n_layers=4)
        self.assertEqual(bands.path_layers, ["Tone 1", "Tone 2", "Tone 3", "Tone 4"])
        self.assertAlmostEqual(bands.pen_down, drawing.pen_down)
        for i in range(3):
            np.testing.assert_allclose(bands.paths[i][-1], bands.paths[i + 1][0])
        subject = colored.select_layers(["Subject"])
        self.assertEqual((subject.width, subject.height), (drawing.width, drawing.height))
        self.assertEqual(subject.path_layers, ["Subject"])
        self.assertEqual(len(colored.select_layers([])), 0)

    def test_a_long_segment_finds_subject_between_background_endpoints(self):
        pixels = np.zeros((10, 256), dtype='uint8')
        pixels[:, 80:170] = 255
        photo = pp.Photo(Image.fromarray(pixels), verbose=False)
        drawing = pp.Drawing([[[0, 5], [255, 5]]], 256, 10)
        colored = pp.color_layers(drawing, photo, threshold=0.5)
        self.assertEqual(colored.path_layers, ["Background", "Subject", "Background"])
        np.testing.assert_allclose(colored.paths[1], [[79.5, 5], [169.5, 5]])
        self.assertAlmostEqual(colored.pen_down, drawing.pen_down)
        # A dark subject against white is detected in the same place.
        inverse = pp.Photo(Image.fromarray(255 - pixels), verbose=False)
        dark = pp.color_layers(drawing, inverse, threshold=0.5)
        self.assertEqual(dark.path_layers, colored.path_layers)
        for first, second in zip(dark.paths, colored.paths):
            np.testing.assert_allclose(first, second)

    def test_3d_clipping_interpolates_source_coordinates(self):
        faces = np.array([[[0, 0, 1], [2, 0, 1], [2, 2, 1]],
                          [[0, 0, 1], [2, 2, 1], [0, 2, 1]]], float)
        path = np.array([[-1, 1, 0, 10, 5], [3, 1, 0, 50, 5]], float)
        visible = pp._visible_3d_paths([path], faces, keep_attributes=True)
        np.testing.assert_allclose(visible[0], [[-1, 1, 10, 5], [0, 1, 20, 5]], atol=1e-8)
        np.testing.assert_allclose(visible[1], [[2, 1, 40, 5], [3, 1, 50, 5]], atol=1e-8)

    def test_rotated_3d_layers_stay_attached_to_the_image(self):
        pixels = np.tile(np.arange(256, dtype='uint8'), (64, 1))
        photo = pp.Photo(Image.fromarray(pixels), verbose=False)
        photo.bw = Image.fromarray(pixels)
        for style in ("landscape", "city"):
            for angle in (-45, 45, 135):
                with self.subTest(style=style, angle=angle):
                    raw = pp.terrain_3d(photo, grid_size=12, style=style, azimuth=angle)
                    colored = pp.color_layers(raw, photo, source="brightness", threshold=0.5)
                    self.assertAlmostEqual(colored.pen_down, raw.pen_down)
                    self.assertEqual(set(colored.path_layers), {"Subject", "Background"})
                    for points, source, name in zip(colored.paths, colored.source_paths, colored.path_layers):
                        self.assertEqual(points.shape, source.shape)
                        if name == "Subject":
                            self.assertTrue((source[:, 0] >= 127.5 - 1e-7).all())
                        else:
                            self.assertTrue((source[:, 0] <= 127.5 + 1e-7).all())

    def test_optimization_keeps_colors_and_source_paths_paired(self):
        drawing = pp.Drawing([[[10, 2], [4, 2]], [[20, 3], [15, 3]]], 30, 10,
                             source_paths=[[[80, 5], [20, 5]], [[80, 7], [20, 7]]],
                             path_layers=["A", "B"], layer_colors={"A": "red", "B": "blue"})
        optimized = drawing.optimize()
        np.testing.assert_array_equal(optimized.paths[0], drawing.paths[0][::-1])
        for path, source, layer in zip(optimized.paths, optimized.source_paths, optimized.path_layers):
            index = drawing.path_layers.index(layer)
            forward = np.array_equal(path, drawing.paths[index])
            np.testing.assert_array_equal(source, drawing.source_paths[index][::1 if forward else -1])
        self.assertEqual(optimized.layer_colors, drawing.layer_colors)

    def test_png_and_svg_render_layer_colors(self):
        drawing = pp.Drawing([[[10, 20], [90, 20]], [[10, 80], [90, 80]]], 100, 100,
                             path_layers=["Subject", "Background"],
                             layer_colors={"Subject": "red", "Background": "blue"})
        pixels = np.asarray(Image.open(io.BytesIO(drawing_png(drawing, stroke_mm=1))).convert('RGB'))
        self.assertGreater(((pixels[:, :, 0] > 200) & (pixels[:, :, 1] < 30) & (pixels[:, :, 2] < 30)).sum(), 100)
        self.assertGreater(((pixels[:, :, 2] > 200) & (pixels[:, :, 1] < 30) & (pixels[:, :, 0] < 30)).sum(), 100)
        svg = ET.fromstring(drawing.to_svg())
        groups = [g for g in svg.findall('.//{http://www.w3.org/2000/svg}g') if 'id' in g.attrib]
        self.assertEqual([g.attrib['stroke'] for g in groups], ['#ff0000', '#0000ff'])
        self.assertEqual([g.attrib['{http://www.inkscape.org/namespaces/inkscape}label'] for g in groups], ['Subject', 'Background'])

    def test_invalid_layer_settings_are_rejected(self):
        photo = pp.Photo(sample_photo(), verbose=False)
        drawing = pp.Drawing([[[0, 0], [10, 10]]], 20, 20)
        for kwargs in ({"mode": "unknown"}, {"source": "unknown"}, {"threshold": float('nan')},
                       {"threshold": -1}, {"n_layers": 5}, {"n_layers": 2.5}, {"colors": ["red"]},
                       {"visible": [True]}, {"colors": ["bad", "red"]}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                pp.color_layers(drawing, photo, **kwargs)


class ExplorerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.explorer = PhotoExplorer(output_dir=self.tmp.name)
        self.explorer.load(sample_photo(), name="test photo.jpg")

    def tearDown(self):
        self.explorer.widget.close()
        self.tmp.cleanup()

    def test_switch_methods_and_preset_controls_generate_previews(self):
        ex = self.explorer
        for method in ("topo", "channels", "ridges", "hatch", "circles", "scribble", "terrain3d", "points", "voronoi"):
            with self.subTest(method=method):
                ex.method.value = method
                ex.preset.value = "Detailed"
                self.assertIsNotNone(ex.drawing, ex.status.value)
                self.assertGreater(len(ex.drawing), 0, ex.status.value)
                self.assertTrue(bytes(ex.preview.value).startswith(b"\x89PNG"))
                self.assertFalse(ex.export_button.disabled)

    def test_manual_changes_invalidate_result_until_update(self):
        ex = self.explorer
        previous = bytes(ex.preview.value)
        ex.auto.value = False
        ex.params["topo"]["n_levels"].value = 10
        self.assertIsNone(ex.drawing)
        self.assertTrue(ex.export_button.disabled)
        self.assertIsNone(ex.export())
        self.assertEqual(list(Path(self.tmp.name).iterdir()), [])
        ex.auto.value = True
        self.assertIsNotNone(ex.drawing)
        self.assertNotEqual(bytes(ex.preview.value), previous)

    def test_point_controls_colors_and_exports_preserve_single_dots(self):
        ex = self.explorer
        ex.method.value = 'points'
        self.assertEqual(ex.point_options.layout.display, '')
        self.assertEqual(ex.circle_options.layout.display, 'none')
        self.assertEqual(ex.stroke.layout.display, 'none')
        self.assertEqual(ex.point_property.value, 'auto')
        ex.preset.value = 'Detailed'
        ex.color_mode.value = 'bands'
        ex.layer_count.value = 4
        geometry = ex._base_drawing
        drawing = ex.drawing
        before = bytes(ex.preview.value)
        ex.point_size.value = 0.8
        self.assertIs(ex.drawing, drawing)
        self.assertIs(ex._base_drawing, geometry)
        self.assertNotEqual(bytes(ex.preview.value), before)
        self.assertEqual(ex.page_settings()['stroke_mm'], 0.8)
        self.assertIn('dots', ex.stats.value)
        ex.zoom.value = 3
        folder = ex.export()
        self.assertIsNotNone(folder, ex.status.value)
        settings = json.loads((folder / 'settings.json').read_text())
        self.assertEqual(settings['method'], 'points')
        self.assertEqual(settings['parameters']['property'], 'auto')
        self.assertEqual(settings['page']['stroke_mm'], 0.8)
        reproduced = pp.color_layers(pp.point_art(ex.photo, **settings['parameters']), ex.photo, **settings['colors'])
        self.assertEqual(reproduced.to_svg(**settings['page']), (folder / 'drawing.svg').read_text())
        self.assertEqual((folder / 'drawing.png').read_bytes(), drawing_png(ex.drawing, **settings['page'], dpi=180))
        svg = ET.parse(folder / 'drawing.svg').getroot()
        dots = svg.findall('.//{http://www.w3.org/2000/svg}circle')
        self.assertEqual(len(dots), len(ex.drawing))
        self.assertTrue(all(float(dot.attrib['r']) == 0.4 for dot in dots))
        self.assertEqual(svg.findall('.//{http://www.w3.org/2000/svg}polyline'), [])
        layer_files = sorted((folder / 'layers').glob('*.svg'))
        self.assertEqual(sum(len(ET.parse(path).getroot().findall('.//{http://www.w3.org/2000/svg}circle'))
                             for path in layer_files), len(ex.drawing))
        ex.auto.value = False
        ex.point_property.value = 'edges'
        ex.params['points']['seed'].value = 23
        self.assertIsNone(ex.drawing)
        self.assertTrue(ex.export_button.disabled)
        ex.auto.value = True
        self.assertIsNotNone(ex.drawing, ex.status.value)
        ex.method.value = 'topo'
        self.assertEqual(ex.point_options.layout.display, 'none')
        self.assertEqual(ex.stroke.layout.display, '')
        self.assertEqual(ex.page_settings()['stroke_mm'], 0.3)

    def test_voronoi_controls_layers_and_exports_are_reproducible(self):
        ex = self.explorer
        ex.auto.value = False
        ex.method.value = 'voronoi'
        ex.params['voronoi']['n_points'].value = 700
        ex.params['voronoi']['iterations'].value = 6
        ex.point_property.value = 'darkness'
        ex.point_size.value = 0.65
        ex.color_mode.value = 'bands'
        ex.layer_count.value = 3
        ex.render()
        self.assertIsNotNone(ex.drawing, ex.status.value)
        self.assertEqual(ex.point_options.layout.display, '')
        self.assertEqual(ex.stroke.layout.display, 'none')
        self.assertIn('dots', ex.stats.value)
        self.assertEqual(len(ex.drawing), 700)
        ex.auto.value = True
        base = ex._base_drawing
        ex.layer_colors[1].value = '#ff0000'
        self.assertIs(ex._base_drawing, base)
        folder = ex.export()
        settings = json.loads((folder / 'settings.json').read_text())
        self.assertEqual(settings['method'], 'voronoi')
        self.assertEqual(settings['page']['stroke_mm'], 0.65)
        reproduced = pp.color_layers(pp.voronoi_stipple(ex.photo, **settings['parameters']),
                                     ex.photo, **settings['colors'])
        self.assertEqual(reproduced.to_svg(**settings['page']), (folder / 'drawing.svg').read_text())
        dots = ET.parse(folder / 'drawing.svg').getroot().findall('.//{http://www.w3.org/2000/svg}circle')
        self.assertEqual(len(dots), 700)
        self.assertTrue(all(float(dot.attrib['r']) == 0.325 for dot in dots))

    def test_layer_controls_reuse_geometry_and_export_colors(self):
        ex = self.explorer
        ex.method.value = 'terrain3d'
        base = ex._base_drawing
        ex.color_mode.value = 'subject'
        ex.layer_source.value = 'darkness'
        ex.layer_threshold.value = 0.3
        self.assertIs(ex._base_drawing, base)
        self.assertEqual(set(ex.drawing.path_layers), {'Subject', 'Background'})
        ex.layer_colors[0].value = '#0000ff'
        ex.layer_colors[1].value = '#ff0000'
        ex.pin()
        pinned = bytes(ex.reference.value)
        ex.layer_colors[1].value = '#0f766e'
        self.assertNotEqual(bytes(ex.preview.value), pinned)
        self.assertEqual(bytes(ex.reference.value), pinned)
        self.assertIs(ex._base_drawing, base)
        expected = ex.drawing.to_svg(**ex.page_settings())
        ex.zoom.value = 2
        folder = ex.export()
        self.assertIsNotNone(folder, ex.status.value)
        settings = json.loads((folder / 'settings.json').read_text())
        self.assertEqual(settings['colors']['mode'], 'subject')
        self.assertEqual(settings['colors']['colors'][1], '#0f766e')
        reproduced = pp.color_layers(base, ex.photo, **settings['colors'])
        self.assertEqual(reproduced.to_svg(**settings['page']), expected)
        self.assertEqual((folder / 'drawing.svg').read_text(), expected)
        self.assertEqual((folder / 'drawing.png').read_bytes(), drawing_png(ex.drawing, **settings['page'], dpi=180))
        layers = sorted((folder / 'layers').glob('*.svg'))
        self.assertEqual(len(layers), 2)
        for name, layer_file in zip(('Background', 'Subject'), layers):
            self.assertEqual(layer_file.read_text(), ex.drawing.select_layers([name]).to_svg(**settings['page']))
        ex.layer_visible[0].value = False
        self.assertEqual(set(ex.drawing.path_layers), {'Subject'})
        ex.layer_visible[1].value = False
        self.assertEqual(len(ex.drawing), 0)
        self.assertTrue(ex.export_button.disabled)
        ex.color_mode.value = 'single'
        self.assertEqual(ex.drawing.to_svg(), base.to_svg())

    def test_manual_color_edits_and_pending_geometry_stay_stale(self):
        ex = self.explorer
        ex.auto.value = False
        base = ex._base_drawing
        ex.color_mode.value = 'bands'
        ex.layer_count.value = 4
        self.assertIsNone(ex.drawing)
        self.assertTrue(ex.export_button.disabled)
        self.assertIs(ex._base_drawing, base)
        ex.render()
        self.assertIs(ex._base_drawing, base)
        self.assertEqual(len(ex.drawing.layer_colors), 4)
        ex.params['topo']['n_levels'].value = 8
        ex.layer_colors[0].value = '#ff0000'
        self.assertIsNone(ex._base_drawing)
        self.assertIsNone(ex.drawing)
        self.assertTrue(ex.export_button.disabled)
        ex.auto.value = True
        self.assertIsNot(ex._base_drawing, base)
        self.assertIsNotNone(ex.drawing)
        self.assertEqual(ex.drawing.layer_colors['Tone 1'], '#ff0000')

    def test_pinned_preview_is_unchanged_by_new_settings(self):
        ex = self.explorer
        ex.pin()
        pinned = bytes(ex.reference.value)
        ex.params["topo"]["n_levels"].value = 8
        self.assertEqual(bytes(ex.reference.value), pinned)
        self.assertNotEqual(bytes(ex.preview.value), pinned)

    def test_manual_layout_changes_reveal_relevant_controls_before_render(self):
        ex = self.explorer
        ex.method.value = "channels"
        ex.auto.value = False
        ex.subject_layout.value = "texture"
        self.assertEqual(ex.params["channels"]["percentile"].layout.display, "")
        self.assertEqual(ex.params["channels"]["subject_levels"].layout.display, "none")
        ex.subject_layout.value = "subject"
        self.assertEqual(ex.params["channels"]["percentile"].layout.display, "none")
        self.assertEqual(ex.params["channels"]["subject_levels"].layout.display, "")

    def test_page_settings_repaint_without_rebuilding_geometry(self):
        ex = self.explorer
        drawing = ex.drawing
        previous = bytes(ex.preview.value)
        ex.paper.value = "A5"
        ex.stroke.value = 0.6
        self.assertIs(ex.drawing, drawing)
        self.assertNotEqual(bytes(ex.preview.value), previous)
        ex.margin.value = 45  # still fits the smallest selectable paper, A6
        ex.paper.value = "A6"
        self.assertFalse(ex.export_button.disabled)

    def test_zoom_and_pan_do_not_rebuild_geometry_or_change_exports(self):
        ex = self.explorer
        drawing = ex.drawing
        settings = ex.settings()
        fit = bytes(ex.preview.value)
        before = ex.export()
        ex.zoom.value = 4.0
        self.assertFalse(ex.pan_x.disabled)
        self.assertEqual(ex.pan_controls.layout.display, "")
        self.assertNotEqual(bytes(ex.preview.value), fit)
        ex.pan_x.value = 0
        left = bytes(ex.preview.value)
        ex.pan_x.value = 100
        self.assertNotEqual(bytes(ex.preview.value), left)
        right = bytes(ex.preview.value)
        ex.pan_y.value = 100
        self.assertNotEqual(bytes(ex.preview.value), right)
        self.assertIs(ex.drawing, drawing)
        self.assertEqual(ex.settings(), settings)
        after = ex.export()
        for name in ("drawing.svg", "drawing.png", "settings.json"):
            self.assertEqual((before / name).read_bytes(), (after / name).read_bytes())
        ex.fit_button.click()
        self.assertEqual(ex.zoom.value, 1)
        self.assertEqual((ex.pan_x.value, ex.pan_y.value), (50, 50))
        self.assertTrue(ex.pan_x.disabled)
        self.assertEqual(bytes(ex.preview.value), fit)

    def test_zoom_keeps_pending_edits_stale_and_new_photos_reset_view(self):
        ex = self.explorer
        ex.auto.value = False
        ex.params["topo"]["n_levels"].value = 8
        ex.zoom.value = 3
        self.assertIsNone(ex.drawing)
        self.assertTrue(ex.export_button.disabled)
        ex.auto.value = True
        self.assertIsNotNone(ex.drawing)
        self.assertEqual(ex.zoom.value, 3)
        ex.pin()
        self.assertIn("3×", ex.reference_label.value)
        pinned = bytes(ex.reference.value)
        ex.fit_preview()
        self.assertEqual(bytes(ex.reference.value), pinned)
        ex.zoom.value = 2
        ex.load(sample_photo(120, 90))
        self.assertEqual(ex.zoom.value, 1)
        self.assertIsNotNone(ex.drawing)

    def test_export_matches_preview_paths_page_and_settings(self):
        ex = self.explorer
        ex.paper.value = "A5"
        ex.orientation.value = "portrait"
        ex.stroke.value = 0.5
        folder = ex.export()
        self.assertIsNotNone(folder, ex.status.value)
        settings = json.loads((folder / "settings.json").read_text())
        self.assertEqual(settings["method"], "topo")
        self.assertEqual(settings["page"]["stroke_mm"], 0.5)
        self.assertEqual(settings["working_dimensions"], [240, 180])
        svg = ET.parse(folder / "drawing.svg").getroot()
        self.assertEqual(svg.attrib["width"], "148mm")
        self.assertEqual(svg.attrib["height"], "210mm")
        paths = svg.findall(".//{http://www.w3.org/2000/svg}polyline")
        self.assertEqual(len(paths), len(ex.drawing))
        _, _, scale, ox, oy = ex.drawing.page_layout("A5", ex.margin.value, "portrait")
        pts = np.array([[float(n) for n in p.split(",")] for p in paths[0].attrib["points"].split()])
        np.testing.assert_allclose(pts, ex.drawing.paths[0] * scale + [ox, oy], atol=0.00051)
        with Image.open(folder / "drawing.png") as image:
            self.assertAlmostEqual(image.width / image.height, 148 / 210, places=2)
        self.assertNotEqual(ex.export(), folder)  # previous exports are preserved

    def test_adjustment_affects_hatching_and_bad_load_preserves_photo(self):
        ex = self.explorer
        ex.method.value = "hatch"
        ink = ex.drawing.pen_down
        ex.brightness.value = 0.5
        self.assertGreater(ex.drawing.pen_down, ink)
        original = ex.source
        self.assertFalse(ex.load("/path/that/does/not/exist.jpg"))
        self.assertIs(ex.source, original)

    def test_circle_controls_update_and_export_closed_paths_with_settings(self):
        ex = self.explorer
        self.assertEqual(ex.circle_options.layout.display, "none")
        ex.method.value = "circles"
        self.assertEqual(ex.circle_options.layout.display, "")
        previous = bytes(ex.preview.value)
        ex.circle_property.value = "edges"
        ex.circle_grid.value = "square"
        ex.params["circles"]["radius_scale"].value = 0.35
        previous_overlap = bytes(ex.preview.value)
        ex.params["circles"]["overlap"].value = 100
        self.assertNotEqual(bytes(ex.preview.value), previous_overlap)
        self.assertNotEqual(bytes(ex.preview.value), previous)
        self.assertIsNotNone(ex.drawing, ex.status.value)
        folder = ex.export()
        self.assertIsNotNone(folder, ex.status.value)
        settings = json.loads((folder / "settings.json").read_text())
        self.assertEqual(settings["method"], "circles")
        self.assertEqual(settings["parameters"]["property"], "edges")
        self.assertEqual(settings["parameters"]["grid"], "square")
        self.assertEqual(settings["parameters"]["radius_scale"], 0.35)
        self.assertEqual(settings["parameters"]["overlap"], 100)
        paths = ET.parse(folder / "drawing.svg").getroot().findall(".//{http://www.w3.org/2000/svg}polyline")
        self.assertEqual(len(paths), len(ex.drawing))
        self.assertGreater(len(paths), 0)
        for path in paths:
            points = path.attrib["points"].split()
            self.assertEqual(points[0], points[-1])
        ex.method.value = "topo"
        self.assertEqual(ex.circle_options.layout.display, "none")

    def test_upload_and_no_line_state(self):
        ex = self.explorer
        stream = io.BytesIO()
        sample_photo(120, 90).save(stream, format="PNG")
        ex._uploaded({"new": ({"name": "uploaded.png", "content": memoryview(stream.getvalue())},)})
        self.assertEqual(ex.source_name, "uploaded")
        self.assertEqual(ex.source.size, (120, 90))
        self.assertIsNone(ex.source_path)
        ex.load(Image.new("RGB", (120, 90), "white"))
        self.assertIsNotNone(ex.drawing)
        self.assertEqual(len(ex.drawing), 0)
        self.assertTrue(ex.export_button.disabled)
        self.assertIn("No lines", ex.status.value)

    def test_3d_controls_export_and_manual_update_keep_projected_geometry(self):
        ex = self.explorer
        ex.overlay.value = 0.5
        ex.method.value = "terrain3d"
        self.assertEqual(ex.terrain_options.layout.display, "")
        self.assertEqual(ex.circle_options.layout.display, "none")
        self.assertEqual(ex.params["terrain3d"]["street_gap"].layout.display, "none")
        self.assertTrue(ex.overlay.disabled)
        self.assertEqual(bytes(ex.preview.value), drawing_png(ex.drawing, **ex.page_settings(), dpi=85))
        landscape = ex.drawing.to_svg()
        ex.auto.value = False
        ex.terrain_style.value = "city"
        ex.terrain_base.value = False
        ex.terrain_property.value = "darkness"
        ex.params["terrain3d"]["elevation"].value = 20
        ex.params["terrain3d"]["azimuth"].value = -45
        ex.params["terrain3d"]["street_gap"].value = 30
        self.assertEqual(ex.params["terrain3d"]["street_gap"].layout.display, "")
        self.assertIsNone(ex.drawing)
        self.assertTrue(ex.export_button.disabled)
        ex.render()
        self.assertIsNotNone(ex.drawing, ex.status.value)
        self.assertNotEqual(ex.drawing.to_svg(), landscape)
        ex.zoom.value = 3
        folder = ex.export()
        self.assertIsNotNone(folder, ex.status.value)
        settings = json.loads((folder / "settings.json").read_text())
        self.assertEqual(settings["parameters"]["style"], "city")
        self.assertEqual(settings["parameters"]["property"], "darkness")
        self.assertEqual(settings["parameters"]["azimuth"], -45)
        self.assertEqual(settings["parameters"]["elevation"], 20)
        self.assertEqual(settings["parameters"]["street_gap"], 30)
        self.assertTrue(settings["parameters"]["hidden_lines"])
        self.assertFalse(settings["parameters"]["show_base"])
        reproduced = pp.terrain_3d(ex.photo, **settings["parameters"])
        self.assertEqual(reproduced.to_svg(**settings["page"]), (folder / "drawing.svg").read_text())
        self.assertEqual((folder / "drawing.png").read_bytes(), drawing_png(ex.drawing, **settings["page"], dpi=180))
        ex.auto.value = True
        clipped = ex.drawing.pen_down
        ex.terrain_hidden.value = False
        self.assertGreater(ex.drawing.pen_down, clipped)
        ex.method.value = "topo"
        self.assertFalse(ex.overlay.disabled)
        self.assertEqual(ex.overlay.value, 0.5)
        self.assertEqual(ex.terrain_options.layout.display, "none")

    def test_scribble_controls_zoom_and_export_keep_reproducible_settings(self):
        ex = self.explorer
        ex.method.value = "scribble"
        self.assertEqual(ex.circle_options.layout.display, "")
        self.assertEqual(ex.circle_grid.layout.display, "none")
        self.assertEqual(ex.circle_property.description, "Shade from")
        ex.circle_property.value = "brightness"
        ex.params["scribble"]["seed"].value = 23
        ex.params["scribble"]["irregularity"].value = 0.8
        ex.params["scribble"]["radius_variation"].value = 0.65
        ex.params["scribble"]["regular_rows"].value = 50
        self.assertIsNotNone(ex.drawing, ex.status.value)
        self.assertGreater(len(ex.drawing), 0)
        expected = ex.drawing.to_svg(**ex.page_settings())
        ex.zoom.value = 3
        folder = ex.export()
        self.assertIsNotNone(folder, ex.status.value)
        settings = json.loads((folder / "settings.json").read_text())
        self.assertEqual(settings["method"], "scribble")
        self.assertEqual(settings["parameters"]["seed"], 23)
        self.assertEqual(settings["parameters"]["property"], "brightness")
        self.assertEqual(settings["parameters"]["radius_variation"], 0.65)
        self.assertEqual(settings["parameters"]["regular_rows"], 50)
        self.assertNotIn("grid", settings["parameters"])
        self.assertEqual((folder / "drawing.svg").read_text(), expected)
        reproduced = pp.circle_scribble(ex.photo, **settings["parameters"])
        self.assertEqual(reproduced.to_svg(**settings["page"]), expected)


if __name__ == "__main__":
    unittest.main()
