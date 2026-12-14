"""Рендер BPMN 2.0 XML в SVG через bpmn-js в headless Chrome (вспомогательно).

Проще всего: открыть .bpmn в https://demo.bpmn.io или Camunda Modeler → Export as SVG/PNG.
Этот скрипт нужен для пакетной пересборки:
    npm install bpmn-js@18 --prefix /tmp/bpmnjs
    pip install playwright        # и установленный Google Chrome
    python3 docs/diagrams/tools/render_bpmn.py docs/diagrams/bpmn-main-process.bpmn docs/images/bpmn-main-process.svg --dist /tmp/bpmnjs/node_modules/bpmn-js/dist
    rsvg-convert -z 1.5 -b white docs/images/bpmn-main-process.svg -o docs/images/bpmn-main-process.png
"""
import argparse
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

ap = argparse.ArgumentParser()
ap.add_argument('src'); ap.add_argument('dst'); ap.add_argument('--dist', required=True)
a = ap.parse_args()
dist = Path(a.dist)
with sync_playwright() as p:
    b = p.chromium.launch(channel='chrome', headless=True)
    page = b.new_page(viewport={'width': 3200, 'height': 1200})
    page.set_content('<html><head><meta charset="utf-8"><style>html,body,#c{width:100%;height:100%;margin:0}'
                     '.djs-container svg{font-family:"DejaVu Sans"}</style></head><body><div id="c"></div></body></html>')
    page.add_style_tag(path=str(dist / 'assets' / 'diagram-js.css'))
    page.add_style_tag(path=str(dist / 'assets' / 'bpmn-js.css'))
    page.add_script_tag(path=str(dist / 'bpmn-viewer.production.min.js'))
    res = page.evaluate("""async (xml) => { const v = new BpmnJS({container: '#c'});
        const r = await v.importXML(xml); const {svg} = await v.saveSVG();
        return {warnings: r.warnings.map(w => w.message), svg}; }""", Path(a.src).read_text(encoding='utf-8'))
    Path(a.dst).write_text(res['svg'], encoding='utf-8')
    print('warnings:', json.dumps(res['warnings'], ensure_ascii=False))
    b.close()
