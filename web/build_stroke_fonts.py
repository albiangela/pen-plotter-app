"""Convert Hershey SVG font data to browser polylines, without shipping SVG assets.

Usage: python web/build_stroke_fonts.py /path/to/svg_fonts
Source: https://gitlab.com/oskay/svg-fonts (also distributed with Inkscape).
Requires fonttools, already provided by the drawing environment's Matplotlib.
"""
import argparse
import hashlib
import html
import json
from pathlib import Path
import xml.etree.ElementTree as ET

from fontTools.pens.basePen import BasePen
from fontTools.svgLib.path import parse_path


class StrokePen(BasePen):
    def __init__(self):
        super().__init__(None)
        self.paths = []

    def _moveTo(self, point):
        self.paths.append([point])

    def _lineTo(self, point):
        self.paths[-1].append(point)

    def _curveToOne(self, p1, p2, p3):
        def flatten(p0, p1, p2, p3, depth=0):
            dx, dy = p3[0]-p0[0], p3[1]-p0[1]
            distance = (dx*dx+dy*dy)**.5
            deviation = max(abs(dy*(p[0]-p0[0])-dx*(p[1]-p0[1]))/distance
                            if distance else ((p[0]-p0[0])**2+(p[1]-p0[1])**2)**.5
                            for p in (p1, p2))
            if deviation <= .25 or depth >= 16:
                self._lineTo(p3)
                return
            def mid(a, b):
                return ((a[0]+b[0])/2, (a[1]+b[1])/2)
            a, b, c = mid(p0,p1), mid(p1,p2), mid(p2,p3)
            d, e = mid(a,b), mid(b,c)
            f = mid(d,e)
            flatten(p0,a,d,f,depth+1)
            flatten(f,e,c,p3,depth+1)
        flatten(self._getCurrentPoint(),p1,p2,p3)

    def _closePath(self):
        if self.paths[-1][-1] != self.paths[-1][0]:
            self.paths[-1].append(self.paths[-1][0])

    def _endPath(self):
        pass


def build(source, destination):
    fonts, notices = {}, []
    for key, name, label in [('simple','HersheySans1','Simple single-stroke'),
                             ('cursive','HersheyScript1','Cursive single-stroke')]:
        raw = (source/(name+'.svg')).read_bytes()
        root = ET.fromstring(raw)
        font = root.find('.//{*}font')
        glyphs = {}
        for glyph in font.findall('{*}glyph'):
            character = glyph.get('unicode')
            if not character or len(character) != 1:
                continue
            pen = StrokePen()
            parse_path(glyph.get('d',''),pen)
            paths = [[[round(x,3),round(y,3)] for x,y in path] for path in pen.paths if len(path)>1]
            xs = [p[0] for path in paths for p in path]
            ys = [p[1] for path in paths for p in path]
            glyphs[character] = dict(advance=float(glyph.get('horiz-adv-x',font.get('horiz-adv-x'))),
                                    bounds=[min(xs),min(ys),max(xs),max(ys)] if xs else None, paths=paths)
        # Use the actual capital H strokes: these fonts' declared cap-height differs.
        cap = glyphs['H']['bounds'][3]-glyphs['H']['bounds'][1]
        fonts[key] = dict(label=label, name=name, capHeight=cap, glyphs=glyphs)
        notices.append(f'{name}.svg\nSHA-256: {hashlib.sha256(raw).hexdigest()}\n'+root.find('{*}metadata').text.strip())
    destination.mkdir(parents=True,exist_ok=True)
    notice = ('Hershey stroke fonts\nSource: https://gitlab.com/oskay/svg-fonts\n'
              'Converted from SVG font data to JSON-compatible polylines by web/build_stroke_fonts.py.\n'
              'The font outlines are not raster images. No original font SVG files are bundled.\n\n'+'\n\n'.join(notices)+'\n')
    (destination/'stroke-fonts.js').write_text('// Generated font data. Attribution and terms: ./font-notices.html\nexport const STROKE_FONTS = '+json.dumps(fonts,ensure_ascii=True,separators=(',',':'))+';\n')
    (destination/'font-notices.html').write_text('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Stroke font credits</title><style>body{max-width:60rem;margin:3rem auto;padding:1rem;font:1rem/1.6 system-ui}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style><a href="./">Back to studio</a><h1>Stroke font credits</h1><pre>'+html.escape(notice)+'</pre></html>')
    print('Converted',len(fonts),'fonts;',sum(len(f['glyphs']) for f in fonts.values()),'glyphs.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path)
    args = parser.parse_args()
    build(args.source,Path(__file__).parent/'dist')
