//! Export the consensus-policy originals from a parsed stock validator configuration.
use iroha_config::{
    node_config::{NodeConfigOptions, NodeFile, open_node_config},
    parameters::actual,
};
use iroha_core::{compliance::LaneComplianceEngine, governance::manifest::LaneManifestRegistry};
use iroha_data_model::block::decode_framed_signed_block;
use std::{env, fs, path::Path};

fn run() -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
    let args: Vec<_> = env::args().collect();
    if args.len() != 4 {
        return Err("usage: reference CONFIG GENESIS OUTPUT".into());
    }
    iroha_genesis::init_instruction_registry();
    let reader = open_node_config(
        NodeFile::Path(args[1].clone().into()),
        NodeConfigOptions::default(),
    )
    .map_err(|e| e.current_context().to_string())?;
    let (source, _) = reader.read().map_err(|e| e.current_context().to_string())?;
    let root = source.parse().map_err(|_| "invalid node configuration")?;
    let nexus = &root.nexus;
    let original = decode_framed_signed_block(&fs::read(&args[2])?)?;
    let fees =
        iroha_genesis::signed_genesis_root_fee_policy(&original).map_err(|e| e.to_string())?;
    let manifests = LaneManifestRegistry::from_config(
        &nexus.configured_lane_catalog,
        &nexus.governance,
        &nexus.registry,
    );
    manifests.validate_active_coverage_for_catalog(&nexus.configured_lane_catalog)?;
    let compliance = if nexus.compliance.enabled {
        let dir = nexus
            .compliance
            .policy_dir
            .as_ref()
            .ok_or("missing compliance directory")?;
        let e = LaneComplianceEngine::from_directory(dir, nexus.compliance.audit_only)?;
        e.validate_active_catalog(&nexus.lane_catalog)?;
        Some(e.consensus_policy_digest())
    } else {
        None
    };
    let manifest = manifests.baseline_consensus_policy_digest();
    let output = Path::new(&args[3]);
    let remote = root
        .common
        .trusted_peers
        .value()
        .others
        .iter()
        .find(|peer| peer.id() != root.common.peer.id())
        .ok_or("observer needs a distinct trusted peer")?;
    fs::write(
        output.join("remote-key"),
        remote.id().public_key().to_bytes().1,
    )?;
    use norito::codec::Encode;
    let projection = nexus.configured_lane_catalog.consensus_projection();
    let _flags = norito::core::DecodeFlagsGuard::enter(norito::core::default_encode_flags());
    fs::write(output.join("configured-catalog.bare"), projection.encode())?;

    fs::write(output.join("manifest.digest"), manifest)?;
    fs::write(
        output.join("confidential.digest"),
        iroha_core::state::default_genesis_confidential_policy_hash(),
    )?;
    fs::write(
        output.join("without-fees.bare"),
        actual::nexus_consensus_policy_preimage_with_runtime_policies(
            nexus,
            None,
            compliance,
            Some(manifest),
        )?,
    )?;
    fs::write(
        output.join("with-fees.bare"),
        actual::nexus_consensus_policy_preimage_with_runtime_policies(
            nexus,
            Some(&fees),
            compliance,
            Some(manifest),
        )?,
    )?;
    fs::write(
        output.join("policy.digest"),
        actual::nexus_consensus_policy_digest_with_runtime_policies(
            nexus,
            Some(&fees),
            compliance,
            Some(manifest),
        )?,
    )?;
    fs::write(output.join("fees.nrt"), norito::encode_canonical(&fees)?)?;
    Ok(())
}
fn main() {
    if let Err(e) = run() {
        eprintln!("{e}");
        std::process::exit(2)
    }
}
