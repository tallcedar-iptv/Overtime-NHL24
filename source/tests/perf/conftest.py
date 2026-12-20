import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))          # standin.py: the emulator's log format in one place

if sys.platform != 'win32':
    collect_ignore_glob = ['test_*.py']


@pytest.fixture
def user_dir(tmp_path):
    (tmp_path / 'user' / 'log').mkdir(parents=True)
    return tmp_path / 'user'
