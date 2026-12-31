"""The Assistant window: the line to copy is right for any folder, and the test really starts the bridge."""
import json
import os
import shutil
import subprocess
import sys

import pytest

import jobwait
from overtime_roster.app import assistant_ctl as A
from test_tuner import app

FOLDERS = ['C:\\Apps\\Overtime', 'C:\\Users\\Zoë Müller\\My Games\\Overtime NHL 24', "D:\\it's here\\ot", 'E:\\$cash & more\\ot']


def shown(ctl):
    return ctl.host.sources['assistant']()


@pytest.mark.parametrize('folder', FOLDERS)
@pytest.mark.parametrize('shell', ['powershell', 'cmd'])
def test_a_shell_reads_the_line_as_the_exact_path(tmp_path, monkeypatch, folder, shell):
    if os.name != 'nt' or not shutil.which(shell) or shell == 'cmd' and '$' in folder:
        pytest.skip('this shell or folder is not for this test')
    exe = folder + '\\OvertimeNHL24.exe'
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr(sys, 'executable', exe)
    out = tmp_path / 'args.json'
    (tmp_path / 'show.py').write_text(f'import sys, json\nopen({str(out)!r}, "w").write(json.dumps(sys.argv[1:]))\n')
    # as npm installs a program: a .ps1 and a .cmd that hand their arguments on
    (tmp_path / 'claude.ps1').write_text(f'& "{sys._base_executable}" "{tmp_path / "show.py"}" $args\n', encoding='utf-8-sig')
    (tmp_path / 'claude.cmd').write_text(f'@"{sys._base_executable}" "{tmp_path / "show.py"}" %*\n')
    line = A.line('claude', 'mcp add -s user')
    env = dict(os.environ, PATH=str(tmp_path) + os.pathsep + os.environ['PATH'])
    if shell == 'powershell':
        script = tmp_path / 'go.ps1'
        script.write_text(line, encoding='utf-8-sig')
        subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(script)], env=env, check=True, timeout=60)
    else:
        subprocess.run(f'cmd /d /c {line}', env=env, check=True, timeout=60)
    assert json.loads(out.read_text()) == ['mcp', 'add', '-s', 'user', 'overtime', '--', exe, '--bridge']


def test_the_window_says_what_is_there(monkeypatch):
    monkeypatch.setattr(A, 'there', lambda tool: tool == 'pi')
    ctl, api = app()
    assert shown(ctl) == {'open': False}
    api.assistant_open()
    s = shown(ctl)
    assert [(t['id'], t['there']) for t in s['tools']] == [('claude', False), ('pi', True)]
    assert all('bridge' in t['line'] and '"--"' in t['line'] for t in s['tools'])
    api.assistant_close()
    assert shown(ctl) == {'open': False}


def test_the_test_button_starts_the_real_bridge():
    ctl, api = app()
    api.assistant_open()
    api.assistant_test()
    jobwait.settle(ctl, 90)
    assert shown(ctl)['state'] == 'good' and 'It answers' in shown(ctl)['text']


@pytest.mark.parametrize('code', ['pass', 'print("hello")', 'print(\'{"id": 1, "result": {}}\')'])
def test_a_bridge_that_says_nothing_useful_is_said(monkeypatch, code):
    monkeypatch.setattr(A, 'command', lambda: [sys.executable, '-c', code])
    ctl, api = app()
    api.assistant_open()
    api.assistant_test()
    jobwait.settle(ctl)
    assert shown(ctl)['state'] == 'bad' and shown(ctl)['text'] == A.MSG_SILENT


def test_no_guides_button_without_an_address(monkeypatch):
    monkeypatch.setattr(A, 'SKILLS_URL', '')
    monkeypatch.setattr(A.webbrowser, 'open', lambda url: pytest.fail('nothing may open'))
    ctl, api = app()
    api.assistant_open()
    assert shown(ctl)['skills'] == ''
    api.assistant_skills()


def test_the_window_opens_in_a_fresh_program():
    """Nothing of ai/ was loaded before: the first import must not go round in a circle."""
    source = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    code = 'from overtime_roster.app import assistant_ctl as a; a.AssistantCtl._painter(); a.AssistantCtl._terminal()'
    done = subprocess.run([sys.executable, '-c', code], cwd=source, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr


def test_a_picture_service_is_saved_without_its_key_on_the_page(monkeypatch):
    from overtime_roster.ai import secret
    keys = {}
    monkeypatch.setattr(secret, 'save', lambda k: keys.update(k=k))
    monkeypatch.setattr(secret, 'load', lambda: keys.get('k', ''))
    monkeypatch.setattr(secret, 'forget', keys.clear)
    ctl, api = app()
    api.assistant_open()
    api.painter_save('http://example.com', 'm', 'sk-12345678')
    assert shown(ctl)['state'] == 'bad' and not keys
    api.painter_save('https://example.com/v1/images/generations', 'm', 'sk-12345678')
    assert shown(ctl)['painter']['model'] == 'm' and 'sk-12345678' not in json.dumps(shown(ctl))
    api.painter_forget()
    assert shown(ctl)['painter'] is None and not keys
