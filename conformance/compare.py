"""Compare each numeric puzzle and admission setting with the stock Rust configuration reader."""
import argparse
import itertools
import json
from pathlib import Path
import struct
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
FIELDS = ("memory_kib", "time_cost", "lanes", "difficulty", "max_future_skew_secs",
          "min_ticket_ttl_secs", "ticket_ttl_secs", "outbound_mint_capacity",
          "inbound_verify_capacity", "revocation_store_capacity", "revocation_store_ttl_secs")
DEFAULT = (65536, 2, 1, 6, 300, 30, 300, 3, 3, 8192, 900)


def cases():
    yield DEFAULT
    for column, boundaries in enumerate((
        (0, 4095, 4096, 4097, 131071, 131072, 131073, 2**32-1),
        (0, 1, 8, 9, 2**32-1), (0, 1, 16, 17, 2**32-1), (0, 1, 32, 33, 65535),
        (0, 30, 31, 299, 300, 900, 901), (0, 1, 299, 300, 301),
        (0, 30, 31, 299, 300, 301), (0, 1, 8, 9), (0, 1, 8, 9),
        (0, 1, 65535, 65536, 65537), (0, 299, 300, 301, 2**63-1),
    )):
        for value in boundaries:
            yield DEFAULT[:column] + (value,) + DEFAULT[column+1:]
    for skew, minimum, lifetime, retention in itertools.product((1, 300), (0, 1, 30),
                                                                (1, 30, 300), (1, 300)):
        yield (*DEFAULT[:4], skew, minimum, lifetime, *DEFAULT[7:10], retention)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-reference", type=Path, help="prebuilt executable for reference.rs")
    parser.add_argument("--iroha", required=True, type=Path)
    parser.add_argument("--kamotsu", required=True, type=Path)
    args = parser.parse_args()
    base = (args.iroha / "crates/iroha_config/tests/fixtures/minimal_with_trusted_peers.toml").resolve(strict=True)
    subprocess.run([args.kamotsu.resolve(), "--package", HERE, "build"], check=True)
    vectors = list(dict.fromkeys(cases()))
    with tempfile.TemporaryDirectory() as temp:
        reference = args.rust_reference
        if reference is None:
            # Build both externs in their owning workspace with its feature and patch graph.
            checkout = args.iroha.resolve()
            build = subprocess.check_output(["cargo", "build", "--locked", "--lib", "-p",
                                             "iroha_config", "--message-format=json"], cwd=checkout)
            artifacts = {}
            for line in build.splitlines():
                event = json.loads(line)
                name = event.get("target", {}).get("name")
                if event["reason"] == "compiler-artifact" and name in {"iroha_config", "iroha_config_base"}:
                    for filename in event["filenames"]:
                        if filename.endswith(".rlib"):
                            artifacts[name] = Path(filename)
            reference = Path(temp) / "admission_reference"
            command = ["rustc", "--edition=2024", HERE / "reference.rs", "-o", reference]
            deps = artifacts["iroha_config_base"].parent
            command += ["-L", "dependency=" + str(deps)]
            for name in ("iroha_config", "iroha_config_base"):
                command += ["--extern", f"{name}={artifacts[name]}"]
            subprocess.run(command, cwd=checkout, check=True)
        paths = [base]
        for i, values in enumerate(vectors):
            path = Path(temp) / f"{i}.toml"
            lines = ["extends = " + json.dumps(str(base)), "[network.soranet_handshake.pow]"]
            fields = list(zip(FIELDS, values))
            lines += [f"{k} = {v}" for k, v in fields[3:]]
            lines += ["[network.soranet_handshake.pow.puzzle]"]
            lines += [f"{k} = {v}" for k, v in fields[:3]]
            path.write_text("\n".join(lines) + "\n")
            paths.append(path)
        rust = subprocess.check_output([reference.resolve(), *paths]).splitlines()
    native = subprocess.check_output([HERE / "target/debug/admission_vectors"],
                                     input=b"".join(struct.pack("<B11Q", 1, *v) for v in vectors)).splitlines()
    if native != rust or len(native) != 1 + len(vectors) or rust[0] == b"refused":
        raise AssertionError([(i, a, b) for i, (a, b) in enumerate(itertools.zip_longest(native, rust)) if a != b][:5])
    print(f"{len(native)} configurations matched, including {rust.count(b'refused')} rejected by both implementations.")


if __name__ == "__main__":
    main()
