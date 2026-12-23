"""Synthetic `.cimspkg` packages and fake NHL24PC game trees for the Mods tests: no live S:/ and no 17 GB package."""
import hashlib
import json
import os
import pathlib
import struct
import zlib

MAGIC = b'CIMSPKG1'
_STOCK = {}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def _sfo(values):
    """A minimal param.sfo that builds._sfo can read."""
    keys, data = b'', b''
    table = b''
    for key, value in values.items():
        kb = key.encode() + b'\0'
        vb = value.encode() + b'\0'
        table += struct.pack('<HHIII', len(keys), 0x0204, len(vb), len(vb), len(data))
        keys += kb
        data += vb + b'\0' * ((4 - len(vb) % 4) % 4)
    header_len = 20 + 16 * len(values)
    keys_at = header_len
    data_at = keys_at + len(keys)
    return struct.pack('<4s4I', b'\0PSF', 0x0101, keys_at, data_at, len(values)) + table + keys + data


def _default_ranges(stock, mod, action):
    if action == 'add':
        return [[0, len(mod)]] if mod else []
    if action == 'delete':
        return []
    if action == 'put':
        return [[0, len(mod)]] if mod else []
    spans = []
    n = min(len(stock), len(mod))
    start = None
    for i in range(n):
        if stock[i] != mod[i]:
            if start is None:
                start = i
        elif start is not None:
            spans.append([start, i - start])
            start = None
    if start is not None:
        spans.append([start, n - start])
    if len(mod) > len(stock):
        spans.append([len(stock), len(mod) - len(stock)])
    if not spans and mod:
        spans = [[0, len(mod)]]
    return spans


def make_package(path, files, name='Center Ice mod', version='2026.12.15', format=1,
                 requires='NHL24PC V3.2 with NHL 24 1.00 (CUSA37933) and the 1.60 update',
                 created='2026-12-15 10:38:14Z', notes='A test package.', mutate=None):
    """Build a real small CIMSPKG1 package. `files`: [{path, action, stock_bytes, mod_bytes, ranges, ...}].

    Entry fields the spec gives in lowercase (stock_size, mod_size, stock_sha256, mod_sha256, blob_offset,
    blob_length, ranges, blob) override the derived ones for rejection tests. `mutate(manifest)` can change the
    manifest before it is written (the return value replaces it when it is a dict).
    """
    path = os.path.abspath(str(path))
    blobs = []
    specs = []
    stock_map = {}
    offset = 8
    for spec in files:
        action = spec.get('action', 'patch')
        stock = spec.get('stock_bytes', b'')
        mod = spec.get('mod_bytes', b'')
        ranges = spec.get('ranges')
        if ranges is None:
            ranges = _default_ranges(stock, mod, action)
        ranges = [list(r) for r in ranges]
        if 'blob' in spec:
            blob = spec['blob']
        elif action == 'delete':
            blob = b''
        else:
            raw = b''.join(mod[off:off + length] for off, length in ranges)
            co = zlib.compressobj(1, zlib.DEFLATED, -15)
            blob = co.compress(raw) + co.flush()
        blob_offset = spec.get('blob_offset', offset)
        blob_length = spec.get('blob_length', len(blob))
        entry = {
            'Path': spec['path'],
            'Action': action,
            'StockSize': spec.get('stock_size', len(stock) if action in ('patch', 'delete') else 0),
            'StockSha256': spec.get('stock_sha256', sha(stock) if action in ('patch', 'delete') else None),
            'ModSize': spec.get('mod_size', 0 if action == 'delete' else len(mod)),
            'ModSha256': spec.get('mod_sha256', None if action == 'delete' else sha(mod)),
            'BlobOffset': blob_offset,
            'BlobLength': blob_length,
            'Ranges': spec.get('ranges', ranges),
        }
        if entry['Path'].lower().startswith(('game\\', 'game-update\\')) and '..' not in entry['Path']:
            norm = entry['Path'].replace('/', '\\')
            if action in ('patch', 'delete') or (action == 'put' and 'stock_bytes' in spec):
                stock_map[norm] = stock
            elif action == 'add' or action == 'put':
                stock_map[norm] = None
        specs.append((spec, entry, blob))
        if action != 'delete':
            blobs.append(blob)
            offset += spec.get('blob_length', len(blob))
    manifest = {'Format': format, 'Name': name, 'Version': version, 'Created': created, 'Notes': notes,
                'Requires': requires, 'Files': [entry for _s, entry, _b in specs]}
    if mutate is not None:
        out = mutate(manifest)
        if isinstance(out, dict):
            manifest = out
    manifest_bytes = json.dumps(manifest, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'wb') as f:
        f.write(MAGIC)
        for _spec, entry, blob in specs:
            if entry.get('Action') != 'delete':
                f.write(blob)
        f.write(manifest_bytes)
        f.write(struct.pack('<q', len(manifest_bytes)))
        f.write(MAGIC)
    os.replace(tmp, path)
    _STOCK[path] = stock_map
    return path


def make_game(root, version='01.00', title='CUSA37933', region='us', update=None):
    """A made-up NHL24PC root with game/ and optionally game-UPDATE/ (update='': update dir without param.sfo)."""
    root = pathlib.Path(root)
    game = root / 'game'
    (game / 'Data' / 'Gen4b').mkdir(parents=True, exist_ok=True)
    (game / 'sce_sys').mkdir(parents=True, exist_ok=True)
    (game / 'eboot.bin').write_bytes(b'fake-eboot')
    (game / 'sce_sys' / 'param.sfo').write_bytes(_sfo({'APP_VER': version, 'TITLE_ID': title,
                                                       'CONTENT_ID': 'UP0000-CUSA37933_00-TEST', 'CATEGORY': 'gd'}))
    product = title
    game_region = region
    (game / 'package.mft').write_text(f'ProductCode {product}\nGameRegion {game_region}\n', encoding='utf-8')
    if update is not None:
        upd = root / 'game-UPDATE'
        (upd / 'Patch' / 'Gen4b').mkdir(parents=True, exist_ok=True)
        if update:
            (upd / 'sce_sys').mkdir(parents=True, exist_ok=True)
            (upd / 'sce_sys' / 'param.sfo').write_bytes(_sfo({'APP_VER': update, 'TITLE_ID': title,
                                                              'CONTENT_ID': 'UP0000-CUSA37933_00-TEST', 'CATEGORY': 'gp'}))
    return pathlib.Path(root)


def set_stock(root, package):
    """Write the package's expected stock files into the fake tree so Check finds all Stock."""
    root = pathlib.Path(root)
    if isinstance(package, (str, os.PathLike)):
        pkg = str(package)
    else:
        pkg = package['package']['path']
    mapping = _STOCK.get(os.path.abspath(str(pkg)))
    if mapping is None:
        raise AssertionError(f'fake_mods has no stock bytes for {pkg}; build it with make_package first')
    for rel, data in mapping.items():
        target = root.joinpath(*rel.split('\\'))
        if data is None:
            if target.exists():
                target.unlink()
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)


def tree_hashes(root):
    root = pathlib.Path(root)
    out = {}
    for p in sorted(root.rglob('*')):
        if p.is_file():
            data = p.read_bytes()
            rel = p.relative_to(root).as_posix()
            out[rel] = (len(data), sha(data))
    return out


def read_snapshot(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)
