"""Words on the 0.2.0 pages: the tab is called Settings, and Home calls the suite page Center ice."""
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
APP = ROOT / 'overtime_roster' / 'app'
WEB = ROOT / 'overtime_roster' / 'web' / 'js'

OLD = ('in Setup', 'on Setup', 'Setup >', 'Setup tab', "Setup's", 'Go to Setup', 'Open Setup')


def test_no_message_still_calls_the_settings_tab_setup():
    offenders = []
    files = sorted(APP.glob('*.py')) + sorted(WEB.rglob('*.js'))
    for path in files:
        for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
            if any(text in line for text in OLD):
                offenders.append(f'{path.relative_to(ROOT)}:{number}: {line.strip()}')
    assert offenders == [], '\n'.join(offenders)


def test_home_calls_the_suite_page_center_ice():
    text = (WEB / 'home-rules.js').read_text(encoding='utf-8')
    assert 'Centre ice' not in text
    assert "{ type: 'suite', id: 'centerice', label: 'Center ice', hint: 'Center ice picture' }," in text
