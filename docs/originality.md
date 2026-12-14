# Originality and build notes

## What is new here

ChainLens applies a "reproducible score with an on-chain receipt" pattern to a Stellar problem that, as far as I could tell from the public docs, is not covered by existing tooling: **quickly deciding whether an asset string points to a credible issuer or a lookalike.**

Existing Stellar tools (Stellar Lab, the CLI, Scaffold Stellar, Reflector) help you build or query. None of them give a single, explainable trust number for an arbitrary `CODE:ISSUER` string, anchored to a public transaction. That combination is the contribution.

Concretely, what was built during this hackathon:

1. A four-dimension scoring model over data that Horizon actually exposes — issuer flags, trustline holder counts, stellar.toml declarations, orderbook/trades. Each branch records why it fired.
2. A canonical-JSON fingerprint so a published score can be recomputed byte-for-byte.
3. An `attest` path that writes the fingerprint to Stellar testnet via `manage_data`, producing a public transaction hash.
4. A CLI with an offline `selfcheck` so judges can verify determinism without installing pytest.
5. 26 unit tests and a real anchored report for Circle USDC vs. a lookalike USDC.

## Prior work disclosure

I previously built **SubnetLens**, a scoring/fingerprinting tool for Bittensor subnets (Python, FastAPI + Typer), submitted to a separate 2026 hackathon. ChainLens reuses the *method* — canonical JSON, SHA-256 fingerprint, deterministic scoring, CLI shape — but every line here is reimplemented for this project: the data model is Stellar assets, the collectors call Horizon and parse stellar.toml, the score dimensions are Stellar-specific, and the anchor is a real Stellar transaction rather than a local hash.

There is no shared source file with SubnetLens in this repository. I am stating this plainly because hackathon rules ask for work done during the event, and I would rather be upfront than have a judge find it and wonder.

## What is intentionally not done

- No KYC/identity trust signals — those need private data and are out of scope.
- No token price or fundamental analysis — this scores issuer/asset *provenance*, not value.
- No smart contract. Everything runs against public Horizon endpoints and a `manage_data` operation. A contract would add attack surface without improving the answer.
- No frontend. The CLI is the product; a dashboard would be packaging, not substance.

## Data sources

- `https://horizon.stellar.org` — asset records, issuer account flags, trustline counts, orderbook, trades (public, no key).
- `https://<home_domain>/.well-known/stellar.toml` — issuer-published metadata, per SEP-0001.
- `https://horizon-testnet.stellar.org` + Friendbot — anchoring transactions (public testnet).

All three were live and reachable during development and are called directly by the code. No data is bundled or faked in the package; the one JSON report in `docs/` is a real captured snapshot, labelled as such.
