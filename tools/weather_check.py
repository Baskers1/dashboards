#!/usr/bin/env python3
"""Load built weather pages in a browser: python3 tools/weather_check.py <folder of pages> [<file for areas that pass>]
Each page must open at 390px wide with no script error, no sideways scroll, and today's date in #today (London)."""
import datetime as dt, functools, http.server, os, sys, threading
from pathlib import Path
from zoneinfo import ZoneInfo
from playwright.sync_api import sync_playwright

root = Path(sys.argv[1]).resolve()


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


if not list(root.glob('*/index.html')):
    sys.exit(f'no pages to check in {root}')

srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Quiet, directory=str(root)))
threading.Thread(target=srv.serve_forever, daemon=True).start()
now, bad, good = dt.datetime.now(ZoneInfo('Europe/London')), 0, []
with sync_playwright() as p:
    b = p.chromium.launch(channel=os.environ.get('BROWSER_CHANNEL') or None)  # 'chrome' uses the Chrome already installed
    for page in sorted(root.glob('*/index.html')):
        area, errors = page.parent.name, []
        ctx = b.new_context(viewport={'width': 390, 'height': 800}, timezone_id='Europe/London', locale='en-GB')
        pg = ctx.new_page()
        pg.on('pageerror', lambda e: errors.append('script error: ' + str(e)[:120]))
        pg.goto(f'http://127.0.0.1:{srv.server_port}/{area}/index.html')
        pg.wait_for_timeout(1500)
        text = pg.evaluate("(document.getElementById('today') || {}).textContent || ''")
        if str(now.day) not in text or now.strftime('%b') not in text:
            errors.append(f'#today reads "{text[:40]}"')
        if pg.evaluate('document.documentElement.scrollWidth > window.innerWidth'):
            errors.append('scrolls sideways')
        print(area, 'ok' if not errors else 'FAIL: ' + '; '.join(errors))
        bad += bool(errors)
        good += [] if errors else [area]
        ctx.close()
    b.close()
if len(sys.argv) > 2:  # written last: a check that crashes leaves no list, so nothing is published
    Path(sys.argv[2]).write_text(''.join(a + '\n' for a in good))
sys.exit(bool(bad))
