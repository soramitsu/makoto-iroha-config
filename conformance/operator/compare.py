"""Compare the complete native observer projection with Rust's stock node configuration reader."""
import argparse
import binascii
import json
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent


def literal(tag, value):
    body = f"{tag}:{value}"
    return f"{body}#{binascii.crc_hqx(body.encode(), 0xffff):04X}"


def run(args):
    subprocess.run([args.kamotsu, "--package", HERE, "build"], check=True)
    native = HERE / "target/debug/operator_vectors"
    public_key, pop = subprocess.check_output([args.rust_reference, "public-fixture"], text=True).splitlines()
    raw = public_key[6:]
    counts = [0, 0]

    def check(title, path, valid, *, source=raw):
        got = []
        for exe in [args.rust_reference, native]:
            result = subprocess.run([exe, path, source], capture_output=True, timeout=30)
            got.append((result.returncode, result.stdout))
        if got[0] != got[1] or got[0][0] != (0 if valid else 2) or valid and len(got[0][1]) < 512:
            raise AssertionError((title, [(x, len(data)) for x, data in got], valid))
        counts[not valid] += 1
        return got[0][1]

    if args.stock_config:
        check("external Kagami observer", args.stock_config, True, source=args.stock_source)
    fixtures = args.iroha / "crates/iroha_config/tests/fixtures"
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        # Reuse the repository's stock base fixture by reference. Only the extra remote key and
        # its public proof of possession are materialized in overlays.
        ancestor = fixtures / "base.toml"
        profile = d / "observer.toml"
        profile.write_text(f'extends={json.dumps(str(ancestor))}\ntrusted_peers=["{public_key}@source.Example:1445"]\n'
                           f'trusted_peers_pop=[{{public_key="{public_key}",pop_hex="{pop}"}}]\n[sumeragi]\nrole="observer"\n')
        baseline = check("Iroha stock base + typed observer/peer", profile, True)
        path = d / "input.toml"

        def overlay(title, text, valid=True, source=raw):
            path.write_text('extends="observer.toml"\n' + text + '\n')
            return check(title, path, valid, source=source)

        for name, section, valid in [
            ("node hostname", '[network]\npublic_address="Node_0.Example:65535"', True),
            ("IPv6 local", '[network]\npublic_address="[2001:db8:0:0:1:0:0:1]:42"', True),
            ("CRC local", '[network]\npublic_address="addr:127.0.0.1:1337#8F79"', False),
            ("local malformed", '[network]\npublic_address="bad host:1337"', False),
            ("plain host invalid TCP port", '[network]\npublic_address="node:65536"', False),
            ("hub", '[network]\nrelay_mode="hub"', True),
            ("spoke with hub", '[network]\nrelay_mode="spoke"\nrelay_hub_addresses=["host.example:12"]', True),
            ("missing relay hub", '[network]\nrelay_mode="spoke"', False),
            ("assist with hub", '[network]\nrelay_mode="assist"\nrelay_hub_addresses=["127.0.0.1:12"]', True),
            ("unknown role", '[sumeragi]\nrole="other"', False),
            ("validator", '[sumeragi]\nrole="validator"', False),
            ("nested trust", '[network.soranet_handshake]\ntrust_gossip=false', True),
            ("top-level trust", '[network]\ntrust_gossip=false', True),
            ("idle minimum", '[network]\nidle_timeout_ms=1', True),
            ("idle seconds", '[network]\nidle_timeout_ms=16_987', True),
            ("invalid chain", 'chain="x "', False),
            ("flags", '[confidential]\nenabled=false\nassume_valid=false\nverifier_backend="custom-verifier"\n[crypto]\nenable_sm_openssl_preview=false', True),
            ("unavailable OpenSSL SM preview",'[crypto]\nenable_sm_openssl_preview=true',False),
            ("wrong auth key", 'public_key="ed0120' + '00'*32 + '"', False),
            ("invalid BLS point", 'public_key="ea0130' + '80'+'00'*47 + '"', False),
            ("bad issuer", '[genesis]\npublic_key="ed0120' + '00'*32 + '"', False),
            ("unmarked hash", '[genesis]\nexpected_hash="' + literal("hash","00"*32) + '"', False),
            ("lowercase hash", '[genesis]\nexpected_hash="' + literal("hash","aa"*31+"01") + '"', False),
            ("negotiated alternative", '[network.soranet_handshake]\nkem_id=2', False),
            ("suite precedence", '[network.soranet_handshake]\nkem_id=2\nkem_suite="mlkem768"', True),
            ("unknown suite", '[network.soranet_handshake]\nkem_suite="MLKEM768"', False),
            ("nondefault sig", '[network.soranet_handshake]\nsig_id=2', False),
            ("resume override", '[network.soranet_handshake]\nresume_hash="aa"', False),
            ("changed descriptor", '[network.soranet_handshake]\ndescriptor_commit="'+'11'*32+'"', False),
            ("changed client caps", '[network.soranet_handshake]\nclient_capabilities="010203"', False),
            ("changed relay caps", '[network.soranet_handshake]\nrelay_capabilities=""', False),
            ("QUIC", '[network]\nquic_enabled=true', False),
            ("puzzle shape", '[network.soranet_handshake.pow.puzzle]\nmemory_kib=4096\ntime_cost=1\nlanes=2', True),
            ("puzzle limit", '[network.soranet_handshake.pow.puzzle]\nmemory_kib=131073', False),
            ("invalid timer", '[network.soranet_handshake.pow]\nmin_ticket_ttl_secs=5\nticket_ttl_secs=5', False),
            ("matching typed source", f'trusted_peers=["{public_key}@addr:127.0.0.1:1337#8F78"]', True),
            ("duplicate source identity", f'trusted_peers=["{public_key}@a:1","{public_key}@b:2"]', False),
            ("absent source", 'trusted_peers=[]', False),
        ]:
            overlay(name, section, valid)
        check("unlisted pin", profile, False, source="00"*48)
        for i, mode in enumerate(["hub","disabled"]):
            (d/f"mode{i}").write_text(f'[network]\nrelay_mode="{mode}"')
        path.write_text('extends=["observer.toml","mode0","mode1"]')
        if check("last parent wins",path,True) != baseline:
            raise AssertionError("last declared parent must supply disabled relay")
        path.write_text('extends=["observer.toml","mode1","mode0"]')
        if check("reversed parents",path,True) == baseline:
            raise AssertionError("reversing parents must select hub")
        (d/"bad-parent").write_text('[network]\ntrust_gossip="wrong type"')
        path.write_text('extends=["observer.toml","bad-parent"]\n[network]\ntrust_gossip=true\n')
        check("bad inherited type even if overridden",path,False)
        # For file-backed identity, create an owner-only temporary copy of the stock base and
        # replace just its public hash setting. Every private test-fixture byte stays in tmp.
        sub = d/"origin"
        sub.mkdir()
        base_text = ancestor.read_text()
        hash_literal = literal("hash", "00"*31+"01")
        old = 'expected_hash = "'+hash_literal+'"'
        if base_text.count(old) != 1: raise ValueError("stock fixture identity changed")
        with os.fdopen(os.open(sub/"base.toml", os.O_CREAT|os.O_EXCL|os.O_WRONLY, 0o600), "w") as target:
            target.write(base_text.replace(old, 'expected_hash_file = "identity"'))
        (d/"file-profile").write_text(profile.read_text().replace(str(ancestor),str(sub/"base.toml")))
        identity = sub/"identity"
        for title, body, valid in [
            ("origin-relative file",hash_literal+'\n',True),("missing LF",hash_literal,False),
            ("CRLF",hash_literal+'\r\n',False),("additional record",hash_literal+'\n\n',False),
            ("incorrect marked value",literal("hash","00"*32)+'\n',False),
        ]:
            identity.write_text(body)
            check(title,d/"file-profile",valid)
        identity.write_text(hash_literal+'\n')
        path.write_text('extends="file-profile"\n[genesis]\nexpected_hash='+json.dumps(hash_literal))
        check("both independent identity sources",path,False)
    print(f"{counts[0]} complete public projections and {counts[1]} refusals agreed with Rust.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--iroha", required=True, type=Path)
    p.add_argument("--kamotsu", required=True, type=Path)
    p.add_argument("--rust-reference", required=True, type=Path)
    p.add_argument("--stock-config", type=Path)
    p.add_argument("--stock-source", help="48-byte remote BLS key in hexadecimal")
    args=p.parse_args()
    if bool(args.stock_config) != bool(args.stock_source):p.error("--stock-config and --stock-source are paired")
    run(args)
