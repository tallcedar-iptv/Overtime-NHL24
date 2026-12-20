"""What changed between two databases, by what the rows mean and not by where they stand."""
from nhl24_core import codec

KEYS = {'ubPc': 'wBIz', 'dSvy': 'wBIz', 'mHuy': 'wBIz', 'xmja': 'wBIz', 'fMVl': 'wBIz', 'eGlu': 'XSWT', 'ZBac': 'vfEq',
        'VoEQ': 'XSWT'}


def rows(db, table):
    key = KEYS.get(table.tag)
    key = next((f for f in table.fields if f[0] == key), None)
    out = {}
    for r in range(table.count):
        a = table.rows + r * table.row_size
        v = int.from_bytes(db[a:a + table.row_size], 'little')
        out[v >> key[2] & (1 << key[3]) - 1 if key else r] = v
    return out


def diff(a, b):
    """{table: {'added': n, 'removed': n, 'fields': {tag}, 'rows': {key}}} of the tables that differ."""
    ta, tb, out = codec.tables(a), codec.tables(b), {}
    assert list(ta) == list(tb)
    for tag in codec.changed_tables(a, b):
        ra, rb = rows(a, ta[tag]), rows(b, tb[tag])
        both = [k for k in ra if k in rb and ra[k] != rb[k]]
        known = 0
        fields = set()
        for name, _k, off, bits in ta[tag].fields:
            mask = (1 << bits) - 1 << off
            known |= mask
            if any((ra[k] ^ rb[k]) & mask for k in both):
                fields.add(name)
        assert not any((ra[k] ^ rb[k]) & ~known for k in both), f'{tag}: bits outside every field changed'
        out[tag] = {'added': len(rb.keys() - ra.keys()), 'removed': len(ra.keys() - rb.keys()), 'fields': fields,
                    'rows': set(both)}
    return out


def sound(folder):
    """The slot's database, after every check a saved slot must pass, by this engine and by the roster tool's checker."""
    from nhl24_core.vendor.rostertool import verify_crc
    save = codec.SaveFile(str(folder))
    assert codec.bad_crcs(save.db) == []
    assert codec.bad_values(save.db, save.meta) == []
    assert verify_crc.check_index(str(folder))
    for t in codec.tables(save.db).values():
        assert t.count <= t.capacity
        if t.tag in KEYS:
            assert len(rows(save.db, t)) == t.count, f'{t.tag}: a key twice'
    return save.db
