# Acknowledgments

The dark studio layout, staged workflow, and separation of artwork from physical plot jobs were informed by [Adrien Le Falher's PlotterForge](https://github.com/AdrienLF/plotterforge), an MIT-licensed project. The review used commit `35a287f03ca17d63a63be1773406d23471e8964b`. Photo / Ink's drawing engine, browser implementation, and AxiDraw helper are maintained here independently. PlotterForge's photographs and preview assets are not included.

Voronoi stippling follows the weighted-centroid approach described by [Adrian Secord](https://www.cs.ubc.ca/labs/imager/tr/2002/secord2002b/). Local AxiDraw operations use the vendor's [official Python API](https://axidraw.com/doc/py_api/).

Text writing uses Hershey Sans 1-stroke and Hershey Script 1-stroke from Windell Oskay's [SVG Fonts collection](https://gitlab.com/oskay/svg-fonts), distributed with Inkscape. The vector font data was converted to JavaScript polylines with `web/build_stroke_fonts.py`; original font SVGs and preview images are not bundled. The original Hershey/James Hurt attribution and redistribution terms, source credits, and source-file hashes are included in [the font notices](web/dist/font-notices.html). The text layout and SVG generation code is implemented independently in `web/dist/text-writer.js`.
