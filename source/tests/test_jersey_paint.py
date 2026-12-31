"""The jersey painter (web/js/jersey-paint.js), driven in node on a made-up jersey."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'overtime_roster' / 'web' / 'js' / 'jersey-paint.js'
HARNESS = Path(__file__).with_name('jersey_paint_harness.mjs')
NODE = shutil.which('node')

pytestmark = pytest.mark.skipif(NODE is None, reason='node is not installed')

SCENARIOS = ['body_stripe', 'sleeve_stripes', 'edges', 'fills', 'crest_not_mirrored', 'shoulders', 'logos', 'scaling', 'fixed_bytes',
             'looks', 'start_jersey', 'regions_of', 'letters', 'bad_designs', 'junk', 'starts',
             'lengthwise', 'hollow', 'patches', 'gear_check', 'gear_socks', 'gear_pants',
             'yoke_line', 'side_panel', 'sleeve_picture', 'one_look',
             'places_check', 'widen', 'sponsor', 'taper', 'not_drawn', 'as_before', 'upper_sleeve']


@pytest.mark.parametrize('scenario', SCENARIOS)
def test_painter(scenario):
    out = subprocess.run([NODE, str(HARNESS), str(MODULE), scenario], capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
