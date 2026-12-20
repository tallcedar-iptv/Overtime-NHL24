"""Writes that survive a power cut (app/durable.py)."""
import os

from overtime_roster.app import durable


def test_replace_puts_the_whole_new_file_in_and_leaves_no_temporary(tmp_path):
    path, tmp = tmp_path / 'a.json', tmp_path / 'a.json.tmp'
    path.write_text('old')
    tmp.write_text('new')
    durable.replace(str(tmp), str(path))
    assert path.read_text() == 'new' and not tmp.exists()


def test_flush_tree_reaches_every_file(tmp_path, monkeypatch):
    (tmp_path / 'sce_sys').mkdir()
    for rel in ('INDEX', 'DATA', os.path.join('sce_sys', 'param.sfo')):
        (tmp_path / rel).write_bytes(b'x')
    flushed = []
    monkeypatch.setattr(durable, 'flush', lambda p: flushed.append(os.path.relpath(p, tmp_path)))
    durable.flush_tree(str(tmp_path))
    assert sorted(flushed) == sorted(['INDEX', 'DATA', os.path.join('sce_sys', 'param.sfo')])
