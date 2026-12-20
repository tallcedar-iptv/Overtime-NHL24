"""What the player typed for a field of nhl24_core (docs/CORE24.md "Field"), checked before it goes to the core: the value,
or a sentence that says what to type instead. The core checks again; this says it beside the field."""
import datetime
import unicodedata

PUNCTUATION = set(" '-.,!\"")       # what names in the game's own rosters have besides letters
LAST_LATIN = 0x17F                  # Latin, with the accents the game's own rosters use


def odd_letter(text):
    """The first character no name in the game's own rosters is made of, or ''."""
    return next((c for c in text if not (c in PUNCTUATION or (c.isalpha() and ord(c) <= LAST_LATIN))), '')


def name(raw, label, most=24):
    text = ' '.join(unicodedata.normalize('NFC', str(raw or '')).replace('\u2019', "'").split())
    if not text:
        return None, f'{label} is empty. Type a name.'
    odd = odd_letter(text)
    if odd:
        what = f'"{odd}"' if odd.isprintable() else 'a hidden character'
        return None, f'{label} has {what} in it. Use Latin letters: no name in the game has anything else.'
    size = len(text.encode('utf-8'))
    if size > most:
        return None, (f'{label} is {size - most} too long. {most} letters fit'
                      + (', and an accented letter counts as two.' if size > len(text) else '.'))
    return text, ''


def whole(raw):
    """A whole number from what was typed or from a spreadsheet's cell (88, '88', 88.0); None for anything else."""
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, float):
        return int(raw) if raw.is_integer() else None
    if isinstance(raw, int):
        return raw
    text = str(raw).strip()
    if text.endswith('.0'):
        text = text[:-2]
    digits = text[1:] if text[:1] in '+-' else text
    return int(text) if digits.isascii() and digits.isdigit() and len(digits) < 9 else None


def value(field, raw):
    """(value, '') or (None, what is wrong)."""
    label, kind = field['label'], field['kind']
    if kind == 'text':
        return name(raw, label, field['max_bytes'])
    if kind == 'int':
        n = whole(raw)
        unit = {'in': ' inches', 'lb': ' pounds'}.get(field.get('unit'), '')
        if n is None:
            return None, f"{label}: type a whole number from {field['low']} to {field['high']}{unit}."
        if not field['low'] <= n <= field['high']:
            return None, f"{label} goes from {field['low']} to {field['high']}{unit}."
        return n, ''
    if kind == 'choice':
        for o in field['options']:
            if str(o['value']) == str('' if raw is None else raw):
                return o['value'], ''
        return None, f'{label}: pick one of the choices.'
    try:
        day = datetime.date.fromisoformat(str(raw or '').strip())
    except ValueError:
        return None, f'{label}: type a real date as year-month-day, like 1997-01-13.'
    if not field['low'] <= day.isoformat() <= field['high']:
        return None, f"{label} goes from {field['low']} to {field['high']}."
    return day.isoformat(), ''


def number_taken(number, free, who=''):
    """Said when another player of the club wears it."""
    near = sorted(sorted(free, key=lambda n: (abs(n - number), n))[:3])
    return (f"#{number} is taken{f' by {who}' if who else ''}."
            + (f" Free near it: {', '.join(map(str, near))}." if near else ''))
