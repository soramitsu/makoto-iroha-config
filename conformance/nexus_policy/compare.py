"""Check the source-selected SORA Nexus config commitment against stock Rust originals."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
DOMAIN = b"iroha:nexus:consensus-policy:v1\0"


def rust_reference(iroha, binary):
    helper = HERE.parents[2] / "iroha_config_base/conformance/build_reference.py"
    subprocess.run(
        [sys.executable, helper, "--iroha", iroha, "--source", HERE / "reference.rs", "--out", binary],
        check=True,
    )
    return binary


def uleb(value):
    result = bytearray()
    while value >= 128:
        result.append(128 | (value & 127))
        value >>= 7
    return bytes(result + bytes([value]))


def fields(data):
    at = 0
    result = []
    while at < len(data):
        start = at
        size = shift = 0
        while at < len(data):
            b = data[at]
            size |= (b & 127) << shift
            at += 1
            if b < 128:
                break
            shift += 7
        assert data[start:at] == uleb(size) and size <= len(data) - at
        result.append(data[at:at+size])
        at += size
    assert len(result) == 21
    return result


def marked_hash(data, domain=DOMAIN):
    digest = bytearray(hashlib.blake2b(domain + data, digest_size=32).digest())
    digest[-1] |= 1
    return bytes(digest)


def main(args, work):
    ref = args.rust_reference or rust_reference(args.iroha, work / "reference")
    base = HERE.parents[2]
    package = work.resolve() / "probe"
    (package / "src").mkdir(parents=True)
    (package / "src/main.mkt").write_bytes((HERE / "driver.mkt").read_bytes())
    (package / "Kamotsu.toml").write_text(
        '[package]\nname="nexus_probe"\nversion="0.1.0"\nedition="2027"\n'
        '[toolchain]\nmakoto = "0.2.0"\nproof_profile = "makoto-linear/4"\n[capabilities]\nenv = true\nfs = true\nalloc = true\nio = true\n[dependencies]\n'
        + "".join(f'{n}={{path={json.dumps(os.path.relpath(base/n, package))}}}\n'
                  for n in ("iroha_config", "norito"))
    )
    if args.native_probe:
        native = args.native_probe
    else:
        subprocess.run([args.kamotsu, "--package", package, "build"], check=True)
        native = package / "target/debug/nexus_probe"
    def probe(capture, config, remote):
        return subprocess.run([native, capture / "fees.nrt", config, remote],
                              capture_output=True, timeout=120, env={**os.environ, "PATH": ""})

    baseline = None
    for i, (config, genesis) in enumerate(args.fixture):
        capture = work / str(i)
        capture.mkdir()
        subprocess.run([ref, config, genesis, capture], check=True)
        nofees = (capture / "without-fees.bare").read_bytes()
        if baseline is None:
            baseline = nofees
        assert baseline == nofees
        catalog = (capture / "configured-catalog.bare").read_bytes()
        manifest = (capture / "manifest.digest").read_bytes()
        expected_manifest = marked_hash(b"\x01\x01\x08" + bytes(8) + b"\x01\x00",
                                        b"iroha:nexus:lane-manifest-source-set:v1\0")
        assert manifest == expected_manifest
        original = (capture / "with-fees.bare").read_bytes()
        f = fields(original)
        assert f[1] == marked_hash(catalog, b"iroha:nexus:configured-lane-catalog:v1\0")
        assert f[16] == b"\x01\x40" + b"".join(bytes((1, octet)) for octet in manifest)
        empty = fields(nofees)
        assert empty[6] == b"\0" and f[:6] == empty[:6] and f[7:] == empty[7:]
        frame = (capture / "fees.nrt").read_bytes()
        assert frame.startswith(b"NRT0") and f[6] == b"\x01" + uleb(len(frame)-40) + frame[40:]
        expected = (capture / "policy.digest").read_bytes()
        result = probe(capture, config, capture / "remote-key")
        assert result.returncode == 0
        actual = result.stdout
        assert expected == marked_hash(original) == bytes(map(int, actual.splitlines()))
        print(f"Fixture {i+1}: Rust and native digest {expected.hex()}, {len(original)} bare bytes and 21 fields.")

    config, genesis = args.fixture[0]
    cases = [
        ([1001,73,7,555,True], True),
        ([600000,60000,64,4096,False], True),
        ([1,0,1,1,True], True),
        ([0,0,1,1,True], False),
        ([600001,0,1,1,True], False),
        ([600000,60001,1,1,True], False),
        ([1,2,1,1,True], False),
        ([1,0,0,1,True], False),
        ([1,0,65,1,True], False),
        ([1,0,1,0,True], False),
        ([1,0,1,4097,True], False),
    ]
    keys = ("slot_length_ms", "max_clock_skew_ms", "proof_cache_ttl_slots", "replay_retention_slots")
    for i,(values, valid) in enumerate(cases):
        custom = work / f"changed-{i}.toml"
        custom.write_text(f"extends={json.dumps(str(config))}\n[nexus.axt]\n" +
                          "".join(f"{k}={v}\n" for k,v in zip(keys,values)) +
                          "[nexus.compliance]\naudit_only=" + str(values[4]).lower() + "\n")
        target = work / f"changed-{i}"
        target.mkdir()
        (target / "fees.nrt").write_bytes((work / "0/fees.nrt").read_bytes())
        reference = subprocess.run([ref, custom, genesis, target], capture_output=True, timeout=180)
        result = probe(target, custom, work / "0/remote-key")
        assert reference.returncode == result.returncode == (0 if valid else 2), (i,reference,result)
        if valid:
            changed = fields((target / "without-fees.bare").read_bytes())
            expected_fields = [10] if values[4] else [10,14]
            assert [j for j, pair in enumerate(zip(fields(baseline), changed)) if pair[0] != pair[1]] == expected_fields
            assert bytes(map(int,result.stdout.splitlines())) == (target / "policy.digest").read_bytes()
        else:
            assert not result.stdout
    print("Three nondefault AXT/audit configurations matched the complete Rust commitment. Eight invalid configurations were refused by both owners.")

    overrides = [
        ("nexus.staking.public_validator_mode='admin_managed'", [5]),
        ("nexus.staking.restricted_validator_mode='stake_elected'", [5]),
        ("nexus.staking.max_validators=128", [5]),
        ("nexus.staking.max_validators=1", [5]),
        ("nexus.commit.window_slots=65535", [19]),
        ("nexus.commit.window_slots=1", [19]),
        ("nexus.hf_shared_leases.drain_grace_ms=1234", [7]),
        ("nexus.hf_shared_leases.drain_grace_ms=0", [7]),
        ("nexus.hf_shared_leases.drain_grace_ms=9223372036854775807", [7]),
        ("nexus.staking.max_validators=42\nnexus.commit.window_slots=77\nnexus.hf_shared_leases.drain_grace_ms=999", [5, 7, 19]),
        ("nexus.staking.public_validator_mode='unknown'", None),
        ("nexus.staking.restricted_validator_mode=1", None),
        ("nexus.staking.max_validators=0", None),
        ("nexus.staking.max_validators=129", None),
        ("nexus.commit.window_slots=0", None),
        ("nexus.commit.window_slots=65536", None),
        ("nexus.hf_shared_leases.drain_grace_ms=-1", None),
    ]
    for i, (settings, expected_fields) in enumerate(overrides):
        target = work / f"policy-{i}"
        target.mkdir()
        custom = target / "config.toml"
        custom.write_text(f"extends={json.dumps(str(config))}\n{settings}\n")
        (target / "fees.nrt").write_bytes((work / "0/fees.nrt").read_bytes())
        stock = subprocess.run([ref, custom, genesis, target], capture_output=True, timeout=180)
        got = probe(target, custom, work / "0/remote-key")
        expected_code = 2 if expected_fields is None else 0
        assert stock.returncode == got.returncode == expected_code, (settings, stock.stderr, got.stderr)
        if expected_fields is not None:
            changed = fields((target / "without-fees.bare").read_bytes())
            assert [j for j, pair in enumerate(zip(fields(baseline), changed)) if pair[0] != pair[1]] == expected_fields
            assert bytes(map(int, got.stdout.splitlines())) == (target / "policy.digest").read_bytes()
    print("Ten staking, commit and lease configurations and seven refusals matched the Rust config reader and complete commitment.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("iroha", "kamotsu", "rust-reference", "native-probe"):
        parser.add_argument("--"+name, type=lambda p: Path(p).resolve(), required=name in ("iroha","kamotsu"))
    parser.add_argument("--fixture", nargs=2, action="append", metavar=("CONFIG","GENESIS"),
                        type=lambda p: Path(p).resolve(), required=True)
    with tempfile.TemporaryDirectory() as temp:
        main(parser.parse_args(), Path(temp))
