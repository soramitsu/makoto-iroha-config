# Iroha configuration for Makoto

The `handshake_config` module implements the numeric policy for the SoraNet admission puzzle in `network.soranet_handshake.pow`. It validates Argon2 memory, time and lanes, proof-of-work difficulty, ticket lifetime and clock skew, concurrency in each direction, and revocation capacity and retention. `defaults` returns the values used by the Rust node when these fields are absent.

The observer transport uses the same puzzle bounds and validates the effective ticket lifetime before it starts a SoraNet session. The operator profile supplies the effective lifetime after the skew limit has been applied. Nodes reading the three original timer settings can call `ticket_window` before building a profile.

## Verification

Run the checked Makoto tests from this library. The comparison reads complete configuration files through a sibling Rust Iroha checkout, including field defaults and invalid combinations.

```sh
kamotsu --package . test --native
python3 conformance/compare.py --iroha /path/to/iroha --kamotsu "$(command -v kamotsu)"
```

All 93 configurations agreed with the Rust reader, including 65 refusals. Saniwa replayed all 25 source obligations for the public policy and its tests.

The comparison also accepts `--rust-reference` with an existing executable built from `conformance/reference.rs`.

## License

[Apache License 2.0](LICENSE)
