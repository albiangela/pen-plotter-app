"""Import SVGs from other programs in a real browser; layers become pen passes. Plotting uses fake USB."""
import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import xml.etree.ElementTree as ET

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from playwright.async_api import async_playwright
from axidraw_job import Machine, validate_svg
from studio_server import Studio, StudioServer
from test_studio_server import DriverFactory, fake_devices

NS={'s':'http://www.w3.org/2000/svg'}

INKSCAPE='''<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape"
  xmlns:sodipodi="http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd" width="210mm" height="297mm" viewBox="0 0 210 297">
  <sodipodi:namedview id="base" inkscape:zoom="0.5"/>
  <defs><linearGradient id="grad"><stop offset="0" stop-color="red"/></linearGradient></defs>
  <g inkscape:groupmode="layer" inkscape:label="Black outline" id="layer1" style="display:inline">
    <path d="M 20,20 L 190,20 L 190,277" style="fill:none;stroke:#000000;stroke-width:0.5"/>
    <g inkscape:groupmode="layer" inkscape:label="Sub detail" id="layer4"><circle cx="50" cy="50" r="10" style="fill:none;stroke:#000"/></g>
    <text x="10" y="10">Title</text>
  </g>
  <g inkscape:groupmode="layer" inkscape:label="Red fill" id="layer2" transform="translate(5,5)">
    <rect x="30" y="30" width="40" height="20" style="fill:url(#grad);stroke:#ff0000"/>
    <polyline points="0,0 10,10 20,0" fill="none" stroke="rgb(255,0,0)"/>
  </g>
  <g inkscape:groupmode="layer" inkscape:label="Hidden guides" id="layer3" style="display:none">
    <line x1="0" y1="0" x2="210" y2="297" stroke="blue"/>
  </g>
</svg>'''

ILLUSTRATOR='''<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd" [
  <!ENTITY ns_svg "http://www.w3.org/2000/svg">
  <!ENTITY ns_xlink "http://www.w3.org/1999/xlink">
]>
<svg version="1.1" xmlns="&ns_svg;" xmlns:xlink="&ns_xlink;" x="0px" y="0px" width="595.28px" height="841.89px" viewBox="0 0 595.28 841.89">
<style type="text/css">
  .st0{fill:none;stroke:#E30613;stroke-miterlimit:10;}
  .st1{fill:none;stroke:#1D71B8;}
  @media print { .st0 { stroke: green; } }
</style>
<defs><symbol id="star" viewBox="0 0 10 10"><polygon points="5,0 6,4 10,4 7,6 8,10 5,8 2,10 3,6 0,4 4,4"/></symbol></defs>
<g id="Red_x5F_pen">
  <path class="st0" d="M100,100 C150,50 200,150 250,100"/>
  <line class="st0" x1="100" y1="200" x2="400" y2="200"/>
</g>
<g id="Blue_pen" data-name="Blue pen">
  <rect class="st1" x="300" y="300" width="100" height="100"/>
  <use xlink:href="#star" x="50" y="600" class="st1"/>
  <image href="photo.png" width="10" height="10"/>
</g>
</svg>'''

COLORS='''<svg xmlns="http://www.w3.org/2000/svg" width="200mm" height="150mm" viewBox="0 0 200 150">
  <g fill="none" stroke-width="0.4">
    <path d="M10 10 L 190 10" stroke="#ff0000"/><path d="M10 20 L 190 20" stroke="#00f"/>
    <path d="M10 30 L 190 30" stroke="red"/><path d="M10 40 L 190 40" stroke="blue"/>
  </g>
</svg>'''


async def main():
    artifacts=Path(tempfile.mkdtemp(prefix='photo-ink-svg-import-'))
    errors=[]
    with tempfile.TemporaryDirectory() as state_dir:
        factory=DriverFactory()
        studio=Studio(state_dir,factory,fake_devices)
        with StudioServer(0,studio) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                async with async_playwright() as playwright:
                    browser=await playwright.chromium.launch(headless=True,**({'executable_path':os.environ['PHOTO_INK_CHROME']} if os.environ.get('PHOTO_INK_CHROME') else {}))
                    page=await browser.new_page(viewport={'width':1440,'height':1000})
                    page.on('pageerror',lambda error:errors.append(str(error)))
                    await page.route('https://cdn.jsdelivr.net/**',lambda route:route.abort())
                    await page.goto(f'http://127.0.0.1:{server.server_port}/')
                    await page.wait_for_function("document.querySelector('#local-status').textContent.includes('USB device detected')")
                    assert await page.locator('#svg-open').is_visible()

                    async def imported(svg,name):
                        return await page.evaluate('''async ([svg,name])=>{const {importSvg}=await import('./svg-import.js');return importSvg(svg,name);}''',[svg,name])

                    # Inkscape: named layers, sublayer stays in its parent, hidden layer skipped, styles resolved.
                    result=await imported(INKSCAPE,'poster.svg')
                    assert result['mode']=='layers',result['mode']
                    assert [p['name'] for p in result['passes']]==['Black outline','Red fill'],result['passes']
                    assert [p['marks'] for p in result['passes']]==[2,2]
                    assert [p['color'] for p in result['passes']]==['#000000','#ff0000']
                    assert round(result['width'])==210 and round(result['height'])==297
                    assert any('Hidden guides' in w for w in result['warnings']) and any('text' in w for w in result['warnings']),result['warnings']
                    red=ET.fromstring(result['passes'][1]['svg'])
                    assert red.attrib['width']=='210mm' and red.attrib['viewBox']=='0 0 210 297'
                    assert red.find('s:g',NS).get('transform')=='translate(5,5)'
                    assert red.find('.//s:rect',NS).get('stroke')=='#ff0000' and red.find('.//s:rect',NS).get('fill')=='none'
                    assert not red.findall('.//s:path',NS) and not red.findall('.//s:line',NS)
                    for p in result['passes']:validate_svg(p['svg'],Machine(model='A4'))

                    # Illustrator: entities, 72 px/in page, CSS classes, escaped ids, <use> of a symbol.
                    result=await imported(ILLUSTRATOR,'ai-export.svg')
                    assert result['mode']=='groups',result['mode']
                    assert [p['name'] for p in result['passes']]==['Red_pen','Blue pen'],result['passes']
                    assert [p['marks'] for p in result['passes']]==[2,2]
                    assert [p['color'] for p in result['passes']]==['#e30613','#1d71b8']
                    assert abs(result['width']-210)<.1 and abs(result['height']-297)<.1,(result['width'],result['height'])
                    assert any('72 pixels' in w for w in result['warnings']) and any('embedded images' in w for w in result['warnings']),result['warnings']
                    blue=ET.fromstring(result['passes'][1]['svg'])
                    star=blue.find('.//s:polygon',NS)
                    assert star is not None
                    use_group=[g for g in blue.iter('{http://www.w3.org/2000/svg}g') if g.get('transform')=='translate(50 600)']
                    assert use_group and use_group[0].get('stroke')=='#1D71B8'
                    assert ET.fromstring(result['passes'][0]['svg']).find('.//s:path',NS).get('stroke')=='#E30613'
                    for p in result['passes']:validate_svg(p['svg'],Machine(model='A4'))

                    # A single-layer file is split by stroke color (named and hex colors match).
                    result=await imported(COLORS,'generated.svg')
                    assert result['mode']=='colors'
                    assert [(p['color'],p['marks']) for p in result['passes']]==[('#ff0000',2),('#0000ff',2)],result['passes']

                    # Photo / Ink's own exports keep their page box, transforms and color layers.
                    own='<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" width="200mm" height="150mm" viewBox="0 0 400 400"><g id="layer-1" inkscape:groupmode="layer" inkscape:label="Subject" stroke="#0f7c80"><g transform="translate(20 30)" fill="none" stroke-width="0.6"><polyline points="40,40 120,40"/></g></g><g id="layer-2" inkscape:groupmode="layer" inkscape:label="Background" stroke="#64748b"><polyline points="1,1 9,9" fill="none"/></g></svg>'
                    result=await imported(own,'photo-ink.svg')
                    assert [(p['name'],p['color']) for p in result['passes']]==[('Subject','#0f7c80'),('Background','#64748b')]
                    first=ET.fromstring(result['passes'][0]['svg'])
                    assert first.attrib=={'width':'200mm','height':'150mm','viewBox':'0 0 400 400'},first.attrib
                    assert first.find('.//s:g[@transform]',NS).get('transform')=='translate(20 30)'

                    # Unsafe content never survives, and entity tricks are refused.
                    await page.evaluate('''async svg=>{
                      const {importSvg}=await import('./svg-import.js');
                      const bad=svg.replace('<g fill','<script>alert(1)</script><g onclick="alert(1)" fill');
                      const out=importSvg(bad,'x.svg').passes.map(p=>p.svg).join('');
                      if(/script|onclick/.test(out))throw Error('Unsafe content kept');
                      let rejected=false;try{importSvg('<!DOCTYPE svg [<!ENTITY a "&b;&b;">]><svg xmlns="http://www.w3.org/2000/svg" width="10mm" height="10mm"><path d="M0 0L1 1"/></svg>','x');}catch{rejected=true;}
                      if(!rejected)throw Error('Nested entity accepted');
                    }''',COLORS)

                    # Full UI flow: open from the top bar, untick a layer, then plot the remaining passes.
                    await page.locator('#svg-input').set_input_files({'name':'poster.svg','mimeType':'image/svg+xml','buffer':INKSCAPE.encode()})
                    await page.locator('#local-imported').wait_for(state='visible')
                    assert await page.locator('#local-source').input_value()=='imported'
                    assert await page.locator('#local-imported-passes li').count()==2
                    assert '2 pen passes ticked' in await page.locator('#local-imported-note').text_content()
                    assert await page.locator('#imported-image').is_visible()
                    assert 'Imported SVG · 210.0 × 297.0 mm' in await page.locator('#page-dimensions').text_content()
                    assert await page.locator('#layer-legend span').all_text_contents()==['Black outline · 2','Red fill · 2']
                    await page.screenshot(path=str(artifacts/'imported-page.png'))
                    await page.locator('.workflow [data-stage="source"]').click()
                    assert not await page.locator('#imported-image').is_visible()
                    assert 'Imported' not in await page.locator('#page-dimensions').text_content()
                    await page.locator('.workflow [data-stage="plot"]').click()
                    assert await page.locator('#imported-image').is_visible()
                    await page.locator('#local-imported').scroll_into_view_if_needed()
                    await page.locator('#local-imported').screenshot(path=str(artifacts/'imported-panel.png'))
                    await page.locator('#local-imported-passes input[type=checkbox]').nth(0).uncheck()
                    assert '1 pen pass ticked' in await page.locator('#local-imported-note').text_content()
                    await page.locator('#local-imported-passes input[type=checkbox]').nth(0).check()
                    await page.locator('#local-estimate').click()
                    await page.wait_for_function("document.querySelector('#local-estimation').textContent.includes('Last estimate')")
                    await page.locator('#local-send').click()
                    await page.locator('#local-start').wait_for(state='visible')
                    assert [p['name'] for p in studio.current['passes']]==['Black outline','Red fill']
                    assert [p['color'] for p in studio.current['passes']]==['#000000','#ff0000']
                    assert 'Black outline' in await page.locator('#local-job-status').text_content()

                    # The line selector also keeps the layers as passes.
                    await page.locator('#selection-open').click()
                    await page.locator('#selection-file').set_input_files({'name':'ai-export.svg','mimeType':'image/svg+xml','buffer':ILLUSTRATOR.encode()})
                    await page.wait_for_function("document.querySelector('#selection-summary').textContent.includes('of 4 lines')")
                    options=await page.locator('#selection-pass option').all_text_contents()
                    assert options==['All pen passes · full drawing','1. Red_pen only','2. Blue pen only'],options
                    await page.screenshot(path=str(artifacts/'selector-imported.png'))
                    assert not errors,errors
                    await browser.close()
            finally:
                factory.release.set()
                if studio.worker:studio.worker.join(3)
                server.shutdown();thread.join(3)
    print(f'SVG import browser checks passed. Artifacts: {artifacts}')


if __name__=='__main__':asyncio.run(main())
