"""The preview frame's state machine (assets/scorebug/preview/preview.html), driven in node with a fake Ruffle."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FRAME = ROOT / 'overtime_roster' / 'assets' / 'scorebug' / 'preview' / 'preview.html'
HARNESS = Path(__file__).with_name('preview_frame_harness.mjs')
NODE = shutil.which('node')

pytestmark = pytest.mark.skipif(NODE is None, reason='node is not installed')


def run(scenario):
    out = subprocess.run([NODE, str(HARNESS), str(FRAME), scenario], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    data = json.loads(out.stdout)
    return data['log'], data['parentPosts']


def kinds(log, name):
    return [entry for entry in log if entry[0] == name]


def test_idle_pauses_and_plays_without_reloading():
    log, posts = run('idle')
    assert [p['type'] for p in posts if p['type'] != 'ot24-preview-ready'] == ['ot24-preview-shown', 'ot24-preview-shown']
    assert [e[:2] for e in kinds(log, 'pause')] == [['pause', 1], ['pause', 1]]
    assert [e[:2] for e in kinds(log, 'play')] == [['play', 1], ['play', 1]]
    assert ['loads-while-idle', 1] in log                  # the query sent while idle was held back
    assert len(kinds(log, 'load')) == 2                    # and loaded once when the page came back
    assert [p['seq'] for p in posts if p['type'] == 'ot24-preview-shown'] == [1, 2]


def test_frame_answers_the_parent_origin_after_its_first_message():
    _log, posts = run('idle')
    assert posts[0]['type'] == 'ot24-preview-ready' and posts[0]['origin'] == '*'
    assert {p['origin'] for p in posts[1:]} == {'http://127.0.0.1:1'}


def test_missing_ruffle_reports_failure_and_does_not_throw():
    _log, posts = run('noruffle')
    assert [p['type'] for p in posts] == ['ot24-preview-ready', 'ot24-preview-failed', 'ot24-preview-failed']


def test_a_load_that_never_finishes_fails_and_the_next_query_still_loads():
    log, posts = run('hang')
    types = [(p['type'], p['seq']) for p in posts[1:]]
    assert types == [('ot24-preview-shown', 1), ('ot24-preview-failed', 2), ('ot24-preview-shown', 3)]
    assert ['remove', 2] in log                            # the stuck player is removed


def test_a_failed_load_keeps_the_good_picture_and_a_retry_is_not_ignored():
    log, posts = run('failure-keeps-picture')
    types = [(p['type'], p['seq']) for p in posts[1:]]
    assert types == [('ot24-preview-shown', 1), ('ot24-preview-failed', 2), ('ot24-preview-shown', 2),
                     ('ot24-preview-shown', 1)]
    assert log.index(['remove', 2]) < log.index(['load', 3, 'espn.swf?v=1', 20, '2'])   # the failed player is dropped
    assert log.index(['load', 3, 'espn.swf?v=1', 20, '2']) < log.index(['remove', 1])   # the good one stays until a retry shows
    assert len(kinds(log, 'load')) == 4                    # q1, q2 (failed), q2 again, then q1 (q2 is showing now)


def test_rapid_queries_coalesce_to_the_newest():
    log, posts = run('coalesce')
    loads = kinds(log, 'load')
    assert len(loads) == 2 and loads[-1][4] == '5'
    assert [p['seq'] for p in posts if p['type'] == 'ot24-preview-shown'] == [1, 5]


def test_a_cold_first_load_is_retried_once_before_it_is_reported():
    log, posts = run('cold-retry')
    assert [(p['type'], p['seq']) for p in posts[1:]] == [('ot24-preview-shown', 1)]   # no failure in between
    assert len(kinds(log, 'load')) == 2 and ['remove', 1] in log


def test_a_cold_first_load_that_fails_twice_reports_failure_once():
    log, posts = run('cold-fail')
    assert [(p['type'], p['seq']) for p in posts[1:]] == [('ot24-preview-failed', 1)]
    assert len(kinds(log, 'load')) == 2
