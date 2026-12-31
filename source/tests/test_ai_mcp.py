"""The MCP server around the AI actions: a strange client gets an error and the server goes on."""
import io
import json
import pathlib
import subprocess
import sys

from overtime_roster.ai import mcp

SOURCE = pathlib.Path(mcp.__file__).parents[2]


def talk(*lines):
    out = io.StringIO()
    mcp.serve(mcp.Server(), io.StringIO(''.join(l if l.endswith('\n') else l + '\n' for l in lines)), out)
    return [json.loads(x) for x in out.getvalue().splitlines()]


def call(mid, name, args=None):
    return json.dumps({'jsonrpc': '2.0', 'id': mid, 'method': 'tools/call', 'params': {'name': name, 'arguments': args}})


def test_lists_the_actions():
    r = talk(json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'}))[0]
    assert {t['name'] for t in r['result']['tools']} >= {'app_status', 'find_settings', 'draft_tuning'}


def test_strange_clients_get_errors_and_the_server_lives():
    replies = talk(
        '{not json',
        '[1, 2, 3]',
        json.dumps({'jsonrpc': '2.0', 'id': 2, 'method': 'nope'}),
        json.dumps({'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call', 'params': 'text'}),
        call(4, 'write_eboot'),
        call(5, 'read_draft', {'name': '../../secret'}),
        call(6, 'last_log', {'which': 'error', 'extra': 1}),
        call(7, 'last_log', {'which': 'error', 'lines': 'many'}),
        call(8, 'find_settings', {'words': 'x' * 5000}),
        json.dumps({'jsonrpc': '2.0', 'id': {'odd': 1}, 'method': 'ping'}),
        json.dumps({'jsonrpc': '2.0', 'method': 'notifications/initialized'}),
        json.dumps({'jsonrpc': '2.0', 'id': 9, 'method': 'ping'}),
    )
    assert replies[0]['error']['code'] == -32700
    assert replies[1]['error']['code'] == -32600
    assert replies[2]['error']['code'] == -32601
    assert replies[3]['error']['code'] == -32602
    assert replies[4]['error']['code'] == -32602
    for r in replies[5:9]:
        assert r['result']['isError'] is True
    assert replies[9]['error']['code'] == -32600
    assert replies[10] == {'jsonrpc': '2.0', 'id': 9, 'result': {}}       # the notification got no answer
    assert len(replies) == 11


def test_a_huge_line_is_refused():
    replies = talk('x' * (mcp.LONGEST_LINE + 10), json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'ping'}))
    assert replies[0]['error']['message'] == 'Message too long'
    assert replies[1]['result'] == {}


def test_a_bug_in_an_action_does_not_end_the_server(monkeypatch):
    from overtime_roster.ai import actions
    broken = actions.Action('list_presets', 'x' * 50, actions._schema(), lambda bridge: 1 / 0)
    monkeypatch.setitem(actions.BY_NAME, 'list_presets', broken)
    replies = talk(call(1, 'list_presets'), json.dumps({'jsonrpc': '2.0', 'id': 2, 'method': 'ping'}))
    assert replies[0]['result']['isError'] and 'ZeroDivisionError' in replies[0]['result']['content'][0]['text']
    assert replies[1]['result'] == {}


def test_runs_as_a_program_over_standard_input_and_output(tmp_path):
    lines = [json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2025-06-18'}}),
             call(2, 'app_status')]
    env = {'OT24_APP_DIR': str(tmp_path / 'app'), 'OT24_VRAM_ROOT': str(tmp_path / 'none'), 'PATH': ''}
    done = subprocess.run([sys.executable, '-m', 'overtime_roster.ai.mcp'], cwd=SOURCE, env=env, input='\n'.join(lines) + '\n',
                          capture_output=True, text=True, timeout=60)
    replies = [json.loads(x) for x in done.stdout.splitlines()]
    assert replies[0]['result']['serverInfo']['name'] == 'overtime-nhl24'
    status = json.loads(replies[1]['result']['content'][0]['text'])
    assert status['app'] == 'Overtime NHL 24' and status['builds'] == []
