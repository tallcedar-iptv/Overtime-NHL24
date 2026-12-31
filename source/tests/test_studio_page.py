"""The Jersey Studio page and the slider row, drawn with React in jsdom with a made-up jersey (tests/studio_page_harness.mjs).

Needs node and jsdom: set OT24_JSDOM to a folder where `npm install jsdom` was run."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / 'overtime_roster' / 'web' / 'js'
HARNESS = Path(__file__).with_name('studio_page_harness.mjs')
NODE = shutil.which('node')
JSDOM = os.environ.get('OT24_JSDOM', '')

pytestmark = pytest.mark.skipif(NODE is None or not (Path(JSDOM) / 'node_modules' / 'jsdom').is_dir(),
                                reason='node or jsdom is not here (set OT24_JSDOM)')


@pytest.mark.parametrize('scenario', ['slider', 'defaults', 'load_errors', 'close_while_painting', 'look_alike', 'home_only', 'undo_drag',
                                      'new_jersey_words', 'assistant_words', 'gear'])
def test_studio_page(scenario):
    out = subprocess.run([NODE, str(HARNESS), str(WEB), scenario], capture_output=True, text=True, timeout=120,
                         env={**os.environ, 'OT24_JSDOM': JSDOM})
    assert out.returncode == 0, out.stdout + out.stderr
