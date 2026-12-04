//! Read each supplied file with Iroha's production configuration reader and validation rules.
use iroha_config::parameters::user::Root;
use iroha_config_base::read::ConfigReader;
use std::path::PathBuf;

fn main() {
    for path in std::env::args_os().skip(1) {
        let parsed = ConfigReader::new()
            .without_env()
            .read_toml_with_extends(PathBuf::from(path))
            .ok()
            .and_then(|reader| reader.read_and_complete::<Root>().ok())
            .and_then(|cfg| cfg.parse().ok());
        if let Some(config) = parsed {
            let p = &config.network.soranet_handshake.pow;
            println!(
                "{} {} {} {} {} {} {} {} {} {} {}",
                p.puzzle.memory_kib,
                p.puzzle.time_cost,
                p.puzzle.lanes,
                p.difficulty,
                p.max_future_skew.as_secs(),
                p.min_ticket_ttl.as_secs(),
                p.ticket_ttl.as_secs(),
                p.outbound_mint_capacity,
                p.inbound_verify_capacity,
                p.revocation_store_capacity,
                p.revocation_max_ttl.as_secs()
            );
        } else {
            println!("refused");
        }
    }
}
