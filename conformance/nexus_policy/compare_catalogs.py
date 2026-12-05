"""Compare source-selected Makoto peer profiles to stock Rust catalog policies on a disposable operator graph."""
import argparse
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile


def lane(index, alias, extra=''):
    return f'[[nexus.lane_catalog]]\nindex={index}\nalias={json.dumps(alias)}\n{extra}\n'


def space(alias, extra=''):
    return f'[[nexus.dataspace_catalog]]\nalias={json.dumps(alias)}\n{extra}\n'


def cases():
    default = lane(0, 'default')
    bank = 'manifest_hash="0100000000000000' + '00'*24 + '"\nid=1\n'
    spaces = space('universal') + space('bank', bank + 'fault_tolerance=42')
    owned = lane(1, 'clearing', 'dataspace="bank"\nvisibility="restricted"\nshard_id=4294967295')
    long_alias = 'x'*128
    rows = lane(3, long_alias) + default + owned
    return [
        ('default-array', 1, 'lane_catalog=[]\ndataspace_catalog=[]\n', True, True),
        ('multiple', 2, default + lane(1, 'second'), True, True),
        ('unordered-sparse', 8, rows + spaces, True, True),
        ('sorted-sparse', 8, spaces + default + owned + lane(3, long_alias), True, True),
        ('alias-trim', 1, lane(0, ' default ', 'description="informational"\nmetadata={}'), True, True),
        ('missing-lane-zero', 2, lane(1, 'alternate'), False, False),
        ('duplicate-lane-id', 2, default + lane(0, 'other'), False, False),
        ('duplicate-lane-alias', 2, default + lane(1, ' default '), False, False),
        ('index-outside-geometry', 2, default + lane(2, 'outside'), False, False),
        ('missing-owner', 2, default + owned, False, False),
        ('missing-universal', 2, default + owned + space('bank', bank), False, False),
        ('restricted-universal', 1, lane(0, 'default', 'visibility="restricted"'), False, False),
        ('mixed-visibility', 3, default + owned + lane(2, 'other', 'dataspace="bank"') + spaces, False, False),
        ('id-without-manifest', 1, default + space('universal') + space('bank', 'id=1'), False, False),
        ('manifest-id-mismatch', 1, default + space('universal') + space('bank', bank.replace('id=1', 'id=2')), False, False),
        ('duplicate-space-id', 1, default + spaces + space('other', bank), False, False),
        ('duplicate-space-alias', 1, default + spaces + space('bank', bank.replace('0100', '0200').replace('id=1', 'id=2')), False, False),
        ('space-committee-zero', 1, default + space('universal', 'fault_tolerance=0'), False, False),
        ('space-committee-too-large', 1, default + space('universal', 'fault_tolerance=43'), False, False),
        ('untyped-metadata', 1, lane(0, 'default', 'metadata={ documentation="example" }'), True, False),
        ('alias-workspace-bound', 1, lane(0, 'x' * 513), True, False),
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixture', required=True, type=Path)
    parser.add_argument('--node', required=True, type=Path)
    parser.add_argument('--stock-policy', required=True, type=Path)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    fixture = args.fixture.resolve(strict=True)
    node = args.node.resolve(strict=True)
    oracle = args.stock_policy.resolve(strict=True)
    genesis = fixture / 'genesis.signed.nrt'
    sha = hashlib.sha256(genesis.read_bytes()).hexdigest()
    remote = (fixture / 'remote-key.txt').read_text().strip()
    raw = (fixture / 'remote-key-raw.hex').read_text().strip()
    baseline = json.loads((fixture / 'policies.json').read_bytes())
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)

        def run(case):
            label, count, fields, stock_ok, makoto_ok = case
            dest = root / label
            dest.mkdir()
            config = dest / 'config.toml'
            config.write_text(f"extends={json.dumps(str(fixture / 'observer.toml'))}\n[nexus]\nlane_count={count}\n" + fields)
            stock = subprocess.run([oracle, 'policy', config, genesis, remote], capture_output=True, timeout=360)
            if (stock.returncode == 0) != stock_ok:
                raise ValueError((label, 'stock', stock.returncode, stock.stderr[-240:]))
            selection = baseline.copy()
            if stock_ok:
                if len(stock.stdout) != 118 + 32 * stock.stdout[117] or stock.stdout[:48].hex() != raw:
                    raise ValueError((label, 'stock wire'))
                selection['nexus_policy'] = stock.stdout[48:80].hex()
            policy = dest / 'policies.json'
            policy.write_text(json.dumps(selection))
            out = dest / 'output'
            out.mkdir()
            native = subprocess.run([node, 'peer-profile', config, genesis, sha, raw, policy, out], capture_output=True, env={**os.environ, 'PATH': ''}, timeout=180)
            if native.returncode != (0 if makoto_ok else 3) or (out / 'peer.profile').is_file() != makoto_ok:
                raise ValueError((label, 'native', native.returncode, native.stdout, native.stderr))
            print(f'{label}: Rust {stock.returncode}, Makoto {native.returncode}', flush=True)
            return (label, {'rust_accepted': stock_ok, 'makoto_accepted': makoto_ok, 'policy': selection['nexus_policy'] if stock_ok else None})
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
            results = dict(executor.map(run, cases()))
        if results['unordered-sparse']['policy'] != results['sorted-sparse']['policy']:
            raise ValueError('catalog reorder changed policy')
        if args.report:
            args.report.write_text(json.dumps(results, indent=2) + '\n')


if __name__ == "__main__":
    main()
