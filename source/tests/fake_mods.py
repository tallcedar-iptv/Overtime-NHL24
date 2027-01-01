"""Synthetic `.cimspkg` packages and fake NHL24PC game trees for the Mods tests: no live S:/ and no 17 GB package."""
import hashlib
import json
import os
import pathlib
import lzma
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


OP = struct.Struct('<BHQI')


def make_slim(path, files, sources=(), mutate=None, streams_of=1 << 20, name='Center Ice mod', version='2026.12.22'):
    """A real small format 2 package. `files`: [{path, action, stock_bytes, mod_bytes, ranges, steps}]; steps are
    ('fresh', n), ('stock', source path, at, n) or ('done', file path, at, n), together the bytes of the ranges.
    `sources`: [(path, stock bytes)]. A file without steps is all fresh."""
    path = os.path.abspath(str(path))
    numbers = {p.lower(): i for i, (p, _b) in enumerate(sources)}
    index = {f['path'].lower(): i for i, f in enumerate(files)}
    used = {i: [] for i in range(len(sources))}
    ops, fresh, entries, stock_map = [], bytearray(), [], {}
    for f in files:
        action, stock, mod = f.get('action', 'patch'), f.get('stock_bytes', b''), f.get('mod_bytes', b'')
        ranges = [list(r) for r in f.get('ranges', _default_ranges(stock, mod, action))]
        data = b''.join(mod[a:a + n] for a, n in ranges)
        steps = f.get('steps') or ([('fresh', len(data))] if data else [])
        at = 0
        for step in steps:
            n = step[-1]
            if step[0] == 'fresh':
                ops.append((0, 0, 0, n))
                fresh += data[at:at + n]
            elif step[0] == 'stock':
                which = numbers[step[1].lower()]
                used[which].append((step[2], step[2] + n))
                ops.append((1, which, step[2], n))
            else:
                ops.append((2, index[step[1].lower()], step[2], n))
            at += n
        entry = {'Path': f['path'], 'Action': action, 'StockSize': len(stock) if action in ('patch', 'delete') else 0,
                 'StockSha256': sha(stock) if action in ('patch', 'delete') else None,
                 'ModSize': 0 if action == 'delete' else len(mod), 'ModSha256': None if action == 'delete' else sha(mod),
                 'Ranges': ranges, 'Ops': len(steps)}
        if action == 'patch':
            entry['KeepSha256'] = sha(b'')
        entries.append(entry)
        stock_map[f['path'].replace('/', '\\')] = stock if action in ('patch', 'delete') else None
    listed = []
    for i, (p, data) in enumerate(sources):
        spans = []
        for a, b in sorted(used[i]):
            if spans and a <= spans[-1][1]:
                spans[-1][1] = max(spans[-1][1], b)
            else:
                spans.append([a, b])
        listed.append({'Path': p, 'Size': len(data), 'Sha256': sha(data),
                       'UsedSha256': sha(b''.join(data[a:b] for a, b in spans))})
        stock_map.setdefault(p.replace('/', '\\'), data)
    body, streams = bytearray(), []
    for at in range(0, len(fresh), streams_of):
        part = bytes(fresh[at:at + streams_of])
        small = lzma.compress(part)
        streams.append({'Offset': 8 + len(body), 'Length': len(small), 'Size': len(part)})
        body += small
    raw = b''.join(OP.pack(*o) for o in ops)
    small = lzma.compress(raw)
    op_list = {'Offset': 8 + len(body), 'Length': len(small), 'Size': len(raw)}
    body += small
    manifest = {'Format': 2, 'Name': name, 'Version': version, 'Created': '2026-12-22 10:00:00Z', 'Notes': 'Test.',
                'Requires': 'NHL 24 1.00 and 1.60', 'Files': entries, 'Sources': listed, 'Streams': streams,
                'OpList': op_list}
    if mutate is not None:
        mutate(manifest)
    listing = json.dumps(manifest).encode('utf-8')
    with open(path, 'wb') as out:
        out.write(MAGIC + bytes(body) + listing + struct.pack('<q', len(listing)) + MAGIC)
    _STOCK[path] = stock_map
    return path


def to_format2(src, dst, root, piece=32):
    """The same package as `src` (format 1) in format 2: stock bytes copied where they are the same, earlier ones too."""
    from overtime_roster.app import mods_pkg, mods_scan
    package = mods_pkg.read_package(str(src))
    root = pathlib.Path(root)
    files, sources, seen = [], {}, {}
    for e in package['entries']:
        where = root.joinpath(*e['path'].split('\\'))
        stock = where.read_bytes() if e['action'] in ('patch', 'delete') else b''
        mod = bytearray(stock[:e['mod_size']].ljust(e['mod_size'], b'\0'))
        for off, data in mods_scan.inflate(str(src), e):
            mod[off:off + len(data)] = data
        steps = []
        for off, length in e['ranges']:
            for at in range(off, off + length, piece):
                n = min(piece, off + length - at)
                bit = bytes(mod[at:at + n])
                if e['action'] == 'patch' and stock[at:at + n] == bit:
                    sources[e['path']] = stock
                    steps.append(('stock', e['path'], at, n))
                elif bit in seen:
                    steps.append(('done', *seen[bit], n))
                else:
                    steps.append(('fresh', n))
                    seen[bit] = e['path'], at
        files.append({'path': e['path'], 'action': e['action'], 'stock_bytes': stock, 'mod_bytes': bytes(mod),
                      'ranges': e['ranges'], 'steps': steps})
    return make_slim(dst, files, list(sources.items()), streams_of=4096, name=package['name'],
                     version=package['version'])
