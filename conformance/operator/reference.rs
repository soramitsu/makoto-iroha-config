//! Compare public observer settings from the production Rust node configuration reader.
use iroha_config::{
    node_config::{NodeConfigOptions, NodeFile, open_node_config},
    parameters::actual::{NodeRole, RelayMode},
};
use iroha_crypto::{Algorithm, soranet::handshake};
use std::{net::IpAddr, path::Path};

fn bytes(data: &[u8]) {
    println!("{}", data.len());
    for b in data {
        println!("{b}");
    }
}
fn endpoint(host: &str, port: u16) {
    let mut raw = [0u8; 16];
    let kind = match host.parse::<IpAddr>() {
        Ok(IpAddr::V4(ip)) => {
            raw[..4].copy_from_slice(&ip.octets());
            0
        }
        Ok(IpAddr::V6(ip)) => {
            raw = ip.octets();
            1
        }
        Err(_) => 2,
    };
    println!("{kind}");
    bytes(host.as_bytes());
    println!("{port}");
    bytes(&raw);
}
fn project(path: &Path, key: &str) -> Option<()> {
    let (root, _) = open_node_config(
        NodeFile::Path(path.to_owned()),
        NodeConfigOptions::default(),
    )
    .ok()?
    .read()
    .ok()?;
    let c = root.parse().ok()?;
    let n = &c.network;
    let h = &n.soranet_handshake;
    if c.sumeragi.role != NodeRole::Observer
        || n.quic_enabled
        || h.resume_hash.is_some()
        || h.kem_id != 1
        || h.sig_id != 1
        || h.descriptor_commit.value() != &handshake::DEFAULT_DESCRIPTOR_COMMIT
        || h.client_capabilities.value() != &handshake::DEFAULT_CLIENT_CAPABILITIES
        || h.relay_capabilities.value() != &handshake::DEFAULT_RELAY_CAPABILITIES
    {
        return None;
    }
    let requested: iroha_crypto::PublicKey =
        format!("ea0130{}", key.to_ascii_uppercase()).parse().ok()?;
    let peer = c
        .common
        .trusted_peers
        .value()
        .others
        .iter()
        .find(|p| p.id().public_key() == &requested)?;
    let (alg, local) = c.common.peer.id().public_key().to_bytes();
    let (source, remote) = peer.id().public_key().to_bytes();
    let (issuer, signer) = c.genesis.public_key.to_bytes();
    if alg != Algorithm::BlsNormal || source != Algorithm::BlsNormal || issuer != Algorithm::Ed25519
    {
        return None;
    }
    let a = n.public_address.value();
    let p = &h.pow;
    let idle = u32::try_from(n.idle_timeout.as_secs().max(1)).ok()?;
    let _ = u32::try_from(p.ticket_ttl.as_secs()).ok()?;
    endpoint(&a.host_str(), a.port());
    endpoint(&peer.address().host_str(), peer.address().port());
    bytes(local);
    bytes(remote);
    bytes(c.genesis.expected_hash.as_ref());
    bytes(signer);
    bytes(c.common.chain.as_ref().as_bytes());
    let relay = match n.relay_mode {
        RelayMode::Hub => 1,
        RelayMode::Spoke => 2,
        RelayMode::Disabled | RelayMode::Assist => 0,
    };
    for v in [
        relay,
        u8::from(n.trust_gossip && h.trust_gossip),
        u8::from(c.confidential.enabled),
        u8::from(c.confidential.assume_valid),
    ] {
        println!("{v}");
    }
    bytes(c.confidential.verifier_backend.as_bytes());
    println!("{}", u8::from(c.crypto.enable_sm_openssl_preview));
    println!("{idle}");
    for v in [
        u64::from(p.puzzle.memory_kib.get()),
        u64::from(p.puzzle.time_cost.get()),
        u64::from(p.puzzle.lanes.get()),
        u64::from(p.difficulty),
        p.max_future_skew.as_secs(),
        p.min_ticket_ttl.as_secs(),
        p.ticket_ttl.as_secs(),
        p.outbound_mint_capacity.get() as u64,
        p.inbound_verify_capacity.get() as u64,
        p.revocation_store_capacity as u64,
        p.revocation_max_ttl.as_secs(),
    ] {
        println!("{v}");
    }
    Some(())
}
fn main() {
    let mut args = std::env::args().skip(1);
    let path = args.next().unwrap();
    if path == "public-fixture" {
        let pair = iroha_crypto::KeyPair::from_seed(
            b"public Makoto config test fixture".to_vec(),
            Algorithm::BlsNormal,
        );
        println!("{}", pair.public_key());
        for b in iroha_crypto::bls_normal_pop_prove(pair.private_key()).unwrap() {
            print!("{b:02x}");
        }
        println!();
        return;
    }
    let key = args.next().unwrap();
    if project(Path::new(&path), &key).is_none() {
        std::process::exit(2);
    }
}
