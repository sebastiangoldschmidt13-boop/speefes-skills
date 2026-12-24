"""The same finish for Krita, for a computer that has it: NOT RUN YET (Krita was not installed where this skill was built).

In Krita: Tools > Scripts > Scripter, open this file, set FOLDER, press Run. Or set the folder in MC_FOLDER and start it with kritarunner.
It opens FOLDER/thumbnail.psd, adds the dodge and burn layer made by finish_app.py (if there), a colour balance and an unsharp
filter layer, and writes thumbnail-krita.psd and thumbnail-krita.png. Change the values by hand on the filter layers afterwards.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import os
from krita import Krita, InfoObject, Selection

FOLDER = os.environ.get('MC_FOLDER', r'C:\put\the\result\folder\here')
BALANCE = dict(cyan_red_shadows=-3, yellow_blue_shadows=6, cyan_red_highlights=5, yellow_blue_highlights=-3, preserve_luminosity=True)
SHARPEN = dict(halfSize=2, amount=0.4, threshold=0)


def main():
    app = Krita.instance(); app.setBatchmode(True); doc = app.openDocument(os.path.join(FOLDER, 'thumbnail.psd'))
    if doc is None: raise SystemExit('Krita did not open ' + os.path.join(FOLDER, 'thumbnail.psd'))
    root = doc.rootNode(); w, h = doc.width(), doc.height(); shade = os.path.join(FOLDER, 'app', 'dodge-burn.png')
    if os.path.exists(shade):
        layer = doc.createFileLayer('dodge and burn', shade, 'ImageToSize'); layer.setBlendingMode('soft_light_svg'); root.addChildNode(layer, None)
    every = Selection(); every.select(0, 0, w, h, 255)
    for name, kind, values in (('colour balance', 'colorbalance', BALANCE), ('sharpen', 'unsharp', SHARPEN)):
        f = app.filter(kind); c = f.configuration()
        for k, v in values.items(): c.setProperty(k, v)
        f.setConfiguration(c); root.addChildNode(doc.createFilterLayer(name, f, every), None)
    doc.refreshProjection(); doc.waitForDone(); doc.saveAs(os.path.join(FOLDER, 'thumbnail-krita.psd')); doc.exportImage(os.path.join(FOLDER, 'thumbnail-krita.png'), InfoObject()); doc.close()


main()
