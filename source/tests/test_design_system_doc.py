"""The second look design system is the shared rule for every later page; keep its answers and budget checked."""
import pathlib

DOC = (pathlib.Path(__file__).parents[1] / 'docs' / 'DESIGN-SYSTEM.md').read_text(encoding='utf-8')


def section(name):
    return DOC.split(f'## {name}\n', 1)[1].split('\n## ', 1)[0]


def test_required_sections_and_palette():
    for name in ('Page frame', 'Navigation', 'Controller', 'Brand and art', 'List', 'Row', 'Button',
                 'Switch', 'Dialog', 'Cards and wells', 'Colours', 'Sizes', 'Spacing', 'Focus', 'Motion',
                 'Text', 'Rare actions', 'Warnings'):
        assert f'## {name}\n' in DOC, name
    for colour in ('#1FE3DF', '#02191C', '#FFFFFF', '#1B1A30', '#6A2FA3', '#43237F', '#2A2466',
                   '#7A45BD', '#1F1548', '#2F55A8', '#213D85', '#1B2B63', '#4467C4', '#111F4A',
                   '#14707A', '#13505F', '#143A4D', '#1A7480', '#0A2A36', '#F8C53A', '#FF5A6A',
                   '#3DD68C'):
        assert colour in DOC, colour


def test_look_answers():
    rare = section('Rare actions')
    assert '`Tools`' in rare and '`Details`' in rare and 'Options' in rare
    controller = section('Controller')
    for key in ('L1', 'R1', 'L2', 'R2', 'Options', 'Square', 'Triangle'):
        assert key in controller, key
    focus = section('Focus')
    assert 'teal' in focus.lower() and 'outline' in focus.lower()
    warning = section('Warnings')
    assert 'warning looks like' in warning.lower()
    assert '`!`' in warning and '#F8C53A' in warning and 'never colour alone' in warning
    art = section('Brand and art')
    assert 'original' in art.lower() and 'never redraw' in art.lower()
    assert 'jersey' in section('Page frame').lower() or 'jersey' in DOC.lower()


def test_token_budget():
    assert len(DOC.split()) <= 2000
