"""What makes the pictures of a design (ai/makers.py): SVG by Edge, PhotoCraft, a picture service. Nothing here goes to the internet."""
import base64
import http.server
import json
import os
import threading

import pytest

from overtime_roster.ai import actions, design as D, makers as M, painter as P, secret
from overtime_roster.app import paths, suite_image
from test_ai_design import game, made_up_game  # noqa: F401 (fixtures)

BOX = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 8 8">{}</svg>'
TARGET = 'OvertimeNHL24/test-only'
edge = pytest.mark.skipif(not M.find_edge(), reason='no Edge or Chrome here')
craft = pytest.mark.skipif(not M.find_photocraft(), reason='PhotoCraft is not installed here')


@pytest.fixture
def made(game):
    b = actions.Bridge()
    actions.BY_NAME['start_design'].run(b, name='rink', slots=['tex/centerice', 'tex/crest'])
    return b


def do(b, action, /, **k):
    return actions.BY_NAME[action].run(b, **k)


def picture(file='centerice.png'):
    return suite_image.read_image(os.path.join(D._design_dir('rink'), file))


def clean(inner, pic=lambda ref: b''):
    return M.clean_svg(BOX.format(inner), pic)


@edge
@pytest.mark.parametrize('side', [512, 1024, 2048])
def test_the_same_svg_gives_the_same_png(side):
    svg = clean('<circle cx="4" cy="4" r="3" fill="#1FE3DF"/><text x="4" y="5" font-size="2" text-anchor="middle">A</text>')
    one, two = M.render(svg, side, side), M.render(svg, side, side)
    a, b = suite_image.read_image(one), suite_image.read_image(two)
    assert (a['w'], a['h']) == (side, side) and a['rgba'] == b['rgba']
    assert a['rgba'][3] == 0 and a['rgba'][(side * (side // 2) + side // 4) * 4:][:4] == bytes((0x1f, 0xe3, 0xdf, 255))


@pytest.mark.parametrize('inner', [
    '<script>alert(1)</script>', '<image href="https://example.com/a.png"/>', '<image href="file:///C:/a.png"/>', '<foreignObject/>',
    '<rect onload="x()" width="1"/>', '<rect fill="url(https://example.com)"/>', '<rect style="fill:url(//x)"/>', '<style>*{}</style>',
    '<use href="other.svg#a"/>', '<rect style="background:u\\72l(x)"/>', '<a href="#x"/>', '<image href="data:image/png;base64,AAAA"/>',
    '<g id="a"><use href="#a"/></g>', '<rect style="@import x"/>', '<animate/>', '<image href="photo:../../x.png"/>'])
def test_what_an_svg_may_not_have(made, inner):
    folder, item = M._item('rink', 'centerice.png')
    with pytest.raises(actions.ActionError):
        M.clean_svg(BOX.format(inner), lambda ref: M._picture(ref, made, folder, item))


def test_bombs_are_refused_before_anything_is_drawn():
    laughs = '<g id="a0"><rect width="1" height="1"/></g>' + ''.join(
        f'<g id="a{i}">' + f'<use href="#a{i - 1}"/>' * 10 + '</g>' for i in range(1, 9)) + '<use href="#a8"/>'
    for inner in (laughs, '<g/>' * 6000, '<g>' * 300 + '</g>' * 300):
        with pytest.raises(actions.ActionError):
            clean(inner)
    with pytest.raises(actions.ActionError):
        M.clean_svg('<!DOCTYPE svg [<!ENTITY a "b">]>' + BOX.format('&a;'), None)


@edge
def test_a_slow_picture_is_stopped():
    with pytest.raises(actions.ActionError, match='stopped'):
        M.render(clean('<rect width="8" height="8"/>'), 512, 512, seconds=0.01)


@edge
def test_draw_svg_puts_the_picture_in_the_draft_and_keeps_the_see_through_part(made):
    before = picture()['rgba']
    said = do(made, 'draw_svg', design='rink', file='centerice.png', svg=BOX.format('<rect width="8" height="8" fill="#ff0000"/>'))
    assert said['w'] == 8 and picture()['rgba'] == bytes((255, 0, 0, 255)) * 64
    do(made, 'draw_svg', design='rink', file='centerice.png', svg=BOX.format('<rect width="8" height="8" fill="#00ff00"/>'), keep_see_through=True)
    now = picture()['rgba']
    assert now[3::4] == before[3::4] and now[1::4] == b'\xff' * 64
    do(made, 'draw_svg', design='rink', file='centerice.png', svg=BOX.format('<image href="original:" width="8" height="8"/>'))
    assert do(made, 'check_design', design='rink')['problems'] == []


@edge
def test_a_photo_the_player_gave_can_be_laid_out(made):
    os.makedirs(paths.app_path('terminal', 'photos'))
    with open(paths.app_path('terminal', 'photos', 'logo.png'), 'wb') as f:
        f.write(suite_image.write_png(2, 2, bytes((0, 0, 255, 255)) * 4))
    assert do(made, 'makers')['photos'] == ['photo:logo.png']
    do(made, 'draw_svg', design='rink', file='crest.png', svg=BOX.format('<image href="photo:logo.png" x="0" y="0" width="8" height="8"/>'))
    assert picture('crest.png')['rgba'][:4] == bytes((0, 0, 255, 255))


def test_without_photocraft_and_without_a_key_the_ai_knows(made, monkeypatch):
    monkeypatch.setattr(M, 'find_photocraft', lambda: '')
    monkeypatch.setattr(secret, 'load', lambda target='': '')
    m = do(made, 'makers')
    assert not m['photocraft']['ready'] and not m['paint']['ready'] and m['photocraft']['commands'] == []
    with pytest.raises(actions.ActionError, match='not installed'):
        do(made, 'photocraft', design='rink', file='centerice.png', steps=[{'command': 'edit.fill'}])
    with pytest.raises(actions.ActionError, match='costs money'):
        do(made, 'paint', design='rink', name='ice', prompt='x')


@craft
def test_photocraft_makes_a_picture(made):
    do(made, 'photocraft', design='rink', file='centerice.png', start='blank', steps=[
        {'command': 'edit.fill', 'params': {'contents': 'color', 'color': '#1fe3df'}}])
    assert picture()['rgba'][:4] == bytes((0x1f, 0xe3, 0xdf, 255))
    with pytest.raises(actions.ActionError, match='refused'):
        do(made, 'photocraft', design='rink', file='centerice.png', steps=[{'command': 'edit.fill', 'params': {'contents': 'nonsense'}}])


@pytest.mark.parametrize('step', [{'command': 'file.placeEmbedded', 'params': {}}, {'command': 'edit.fill', 'params': {'path': 'x'}}, 'edit.fill',
                                  {'command': 'edit.fill', 'params': {'a': 'C:\\x'}}, {'command': 'type.create', 'params': {'font': 'x.ttf'}}])
def test_photocraft_gets_no_files_and_no_other_commands(made, monkeypatch, step):
    monkeypatch.setattr(M, 'find_photocraft', lambda: 'x.exe')
    monkeypatch.setattr(M, '_run', lambda *a, **k: pytest.fail('it was started'))
    with pytest.raises(actions.ActionError):
        do(made, 'photocraft', design='rink', file='centerice.png', steps=[step])


@pytest.mark.skipif(os.name != 'nt', reason='Windows')
def test_the_key_is_kept_by_windows():
    try:
        secret.save('sk-test-ü-123', TARGET)
        assert secret.load(TARGET) == 'sk-test-ü-123'
    finally:
        secret.forget(TARGET)
    assert secret.load(TARGET) == ''


@pytest.fixture
def service(monkeypatch):
    """A picture service on this PC, and a key store in memory."""
    keys, seen, answer = {}, [], {}

    class Answer(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append((dict(self.headers), json.loads(self.rfile.read(int(self.headers['Content-Length'])))))
            self.send_response(answer.get('code', 200))
            self.end_headers()
            self.wfile.write(json.dumps(answer.get('body', {})).encode())

        def log_message(self, *a):
            pass
    server = http.server.HTTPServer(('127.0.0.1', 0), Answer)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(secret, 'save', lambda k, target='': keys.update(k=k))
    monkeypatch.setattr(secret, 'load', lambda target='': keys.get('k', ''))
    monkeypatch.setattr(secret, 'forget', lambda target='': keys.clear())
    yield {'url': f'http://127.0.0.1:{server.server_port}/v1/images/generations', 'seen': seen, 'answer': answer}
    server.shutdown()


def test_paint_sends_only_the_prompt_and_counts(made, service, monkeypatch):
    png = suite_image.write_png(2, 2, b'\xff' * 16)
    service['answer']['body'] = {'data': [{'b64_json': base64.b64encode(png).decode()}]}
    P.set_painter(service['url'], 'some/model-1', 'sk-12345678')
    said = do(made, 'paint', design='rink', name='ice', prompt='old wood')
    assert said['picture'] == 'art:ice.png' and said['left_today'] == M.A_DAY - 1
    headers, body = service['seen'][0]
    assert body == {'model': 'some/model-1', 'prompt': 'old wood'} and headers['Authorization'] == 'Bearer sk-12345678'
    with open(paths.app_path(P.CONFIG), encoding='utf-8') as f:
        assert 'sk-12345678' not in f.read()
    monkeypatch.setattr(M, 'A_DAY', 1)
    with pytest.raises(actions.ActionError, match='limit for a day'):
        do(made, 'paint', design='rink', name='ice2', prompt='x')
    assert len(service['seen']) == 1
    P.forget_painter()
    assert P.painter() == {} and secret.load() == ''


@pytest.mark.parametrize('code,body,words', [(401, {}, 'refused'), (200, {'data': []}, 'does not know'), (200, {'data': [{'b64_json': 'AAAA'}]}, 'not send'),
                                             (200, {'data': [{'url': 'file:///C:/x'}]}, 'does not know')])
def test_bad_answers_of_a_service(made, service, code, body, words):
    service['answer'].update(code=code, body=body)
    P.set_painter(service['url'], 'm', 'sk-12345678')
    with pytest.raises(actions.ActionError, match=words):
        do(made, 'paint', design='rink', name='ice', prompt='x')


def test_a_kept_key_does_not_go_to_another_address(service):
    P.set_painter('https://one.example/v1', 'm', 'sk-12345678')
    P.set_painter('https://one.example/v1', 'm2', '')
    for bad in ('https://two.example/v1', 'http://one.example/v1', 'ftp://x', 'https://a:b@one.example/v1'):
        with pytest.raises(ValueError):
            P.set_painter(bad, 'm', '')
    assert P.painter()['model'] == 'm2'


def test_many_pictures_in_one_svg_are_read_once_and_counted(monkeypatch):
    png, asked = M.design_folder.PNG_SIG + b'x' * 1000, []

    def pic(ref):
        asked.append(ref)
        return png
    one = '<image href="original:" width="1" height="1"/>'
    M.clean_svg(BOX.format(one * M.MOST_IMAGES), pic)
    assert asked == ['original:']
    with pytest.raises(actions.ActionError, match='more than'):
        M.clean_svg(BOX.format(one * (M.MOST_IMAGES + 1)), pic)
    monkeypatch.setattr(M, 'MOST_INSIDE', 5000)
    with pytest.raises(actions.ActionError, match='too large together'):
        M.clean_svg(BOX.format(one * 5), pic)
    assert M.NAME.fullmatch('_DSC0042.jpg') and not M.NAME.fullmatch('../x.jpg') and not M.NAME.fullmatch('.x.jpg')
