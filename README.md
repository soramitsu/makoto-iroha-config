# Iroha configuration for Makoto

The `handshake_config` module implements the numeric policy for the SoraNet admission puzzle in `network.soranet_handshake.pow`. It validates Argon2 memory, time and lanes, proof-of-work difficulty, ticket lifetime and clock skew, concurrency in each direction, and revocation capacity and retention. `defaults` returns the values used by the Rust node when these fields are absent.

The observer transport uses the same puzzle bounds and validates the effective ticket lifetime before it starts a SoraNet session. The operator profile supplies the effective lifetime after the skew limit has been applied. Nodes reading the three original timer settings can call `ticket_window` before building a profile.

## Makoto 0.2

This package uses `makoto-linear/4` and the 0.2 service versions of
`iroha_config_base`, `toml` and `zeroize`. The library requires `fs` for
reading source files and `io` for the two bounded scratch buffers in
`read` and `read_policy`. The wipe is pure. The operator and Nexus probes
also use `env` to read command-line arguments.

`kamotsu check` accepts every proof. The comparisons with Rust described below
were run on the 0.1 source and have not been repeated for this version.

## Stock observer configuration

`operator_profile::read(path, length, remote_key)` reads the public profile inputs from a custom stock configuration with `sumeragi.role = "observer"`. It resolves the entire `extends` graph, picks the remote by exact 48-byte BLS-normal key, validates each public key, and returns the configured endpoints, genesis signer and hash, case-sensitive chain label, relay and gossip behavior, confidential verifier, admission policy and idle timeout. The stock node's checked and plain socket address forms are supported. The genesis identity can be an inline checked literal or a 75-byte LF-terminated identity file, resolved against its declaring source. Set exactly one of `genesis.expected_hash` and `genesis.expected_hash_file`.

The projection supports the current direct TLS and standard ML-KEM-768 profile. It refuses a custom handshake descriptor, capability vectors differing from the standard, session resumption, QUIC or the optional OpenSSL SM preview backend. Up to 256 trusted peers, 253 hostname bytes and 256 verifier-name bytes are accepted. Source settings use tables, dotted keys and scalar values; the reader validates explicit lane and data space arrays of tables. Unsupported inline layouts and other selected arrays refuse. Named release-profile expansion and environment overlays are outside this file reader. The Rust daemon owns validation of its other settings. The returned structure carries only public values. The reader wipes its two raw source workspaces on every return.

The P2P package combines these values with the independently authenticated signed genesis, release configuration and policy inputs. To compare the projection against Rust's production `open_node_config` and actual configuration model, build the reference with the checked-out config-base comparison helper and run the cases. The optional `--stock-config` and `--stock-source` pair tests an actual locally provisioned observer without printing its configuration.

```sh
python3 ../iroha_config_base/conformance/build_reference.py --iroha "$IROHA" --source conformance/operator/reference.rs --out /tmp/iroha-observer-config-reference
python3 conformance/operator/compare.py --iroha "$IROHA" --kamotsu "$(command -v kamotsu)" --rust-reference /tmp/iroha-observer-config-reference
```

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

## SORA Nexus consensus policy

`operator_profile::read_policy` reads the observer identity, trusted endpoint, I105 network discriminant and local consensus-policy selection in one traversal of the inherited stock configuration. `nexus_baseline::digest` combines those settings and the original authenticated bare Global `RootFeePolicy` into the same domain-separated BLAKE2b commitment that a stock validator checks during the handshake.

| Configuration inputs | Projection |
| --- | --- |
| Configured lane and data space catalogs and empty lane-manifest registry | Includes the domain-separated hash of canonically ordered lane projections, the ordered data space rows and the manifest source-set hash. |
| `nexus.axt` | Supports all four stock slot duration, clock skew, proof cache and replay-retention settings, including the Rust cross-field bounds. |
| `nexus.staking` | Commits the public and restricted lane validator modes and the configured capacity of 1–128 validators per lane. |
| `nexus.commit.window_slots` | Commits the nonzero 16-bit slot count. |
| `nexus.hf_shared_leases.drain_grace_ms` | Encodes the configured milliseconds as whole seconds and subsecond nanoseconds. |
| `nexus.compliance.audit_only` | Binds the configured boolean when compliance is disabled. Enabled compliance needs the actual policy set. |
| `nexus.storage`, `nexus.atomic_private_settlement`, `nexus.registry.poll_interval_ms` | These operator settings do not change the commitment. The policy reader still requires structurally valid TOML. |
| Alternate lane functional policies, external manifest directories, alternate crypto admission and other SORA Nexus consensus groups | The selection returns an explicit reason identifying the input that still needs a projection. |

The caller authenticates the signed fee span and checks the local commitment against the independently pinned remote consensus requirements. The public operator config reader remains available for other consumers. The Rust comparison emits all 21 policy fields, the configured catalog projection, the manifest commitment and the original fee payload. It compares the two digest algorithms with stock configurations and reads the same inherited observer configuration in both implementations. It checks AXT bounds, audit mode, staking selections, commit windows and lease durations, and compares the affected fields individually.

```sh
python3 conformance/nexus_policy/compare.py --iroha "$IROHA" --kamotsu "$(command -v kamotsu)" \
  --fixture /path/to/stock-observer.toml /path/to/genesis.signed.nrt
```

### Configured lane and data space catalogs

`operator_profile::read_policy` accepts public and restricted lanes, typed lane and shard IDs, lane aliases, data space bindings, empty metadata and full-replica storage. It validates explicit data space aliases, manifest-derived IDs, the universal data space and each `3f + 1` committee against the stock 128-validator cap. It binds default routing to lane zero in the universal data space. Inherited catalog arrays follow the Rust source graph’s replacement order. Lane and data space IDs determine canonical encoding order. Sparse lane IDs must remain inside `lane_count`.

Within the source graph’s TOML namespace and input limits, the bounded reader accepts up to 1,024 active lanes and 1,024 data spaces, with plain printable ASCII catalog names up to 512 bytes. Alternate storage, functional policies, nonempty metadata and unimplemented catalog layouts return a catalog issue before a peer profile can be published. The `conformance/nexus_policy/compare_catalogs.py` command compares complete profiles and refusals against the stock Rust policy exporter using a disposable public observer fixture.
