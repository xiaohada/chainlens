# ChainLens

**A trust score for any Stellar asset string, computed from public on-chain data and anchored back on Stellar.**

If someone hands you `USDC:GA5Z...K4KZVN`, how do you know it is Circle's USDC and not an lookalike issued by a random account? On Stellar, asset codes are not unique — the issuer account is part of the identity. I counted several `USDC` assets on mainnet with a single holder. ChainLens answers that question in one command.

Built during **Stellar Hacks: Full Orbit** (Dec 2026).

---

## What it does

Given `CODE:ISSUER`, ChainLens reads four things from public endpoints and returns a 0–100 score plus a SHA-256 fingerprint:

| Dimension | Max | What it checks |
|---|---:|---|
| Issuer transparency | 30 | Does the issuer publish a reachable `stellar.toml` with an org name, is the asset declared in `CURRENCIES`, and is the issuer in `ACCOUNTS`? |
| Adoption | 25 | How many authorized trustline accounts hold it (log scale). |
| Control risk | 20 | Can the issuer claw back or freeze your balance? Flags that protect holders earn points. |
| Liquidity evidence | 25 | Is there an XLM orderbook and/or recent trades? |

A fingerprint is the SHA-256 of a canonical JSON payload (sorted keys, compact separators). Same evidence → same hash, every time, forever. That is the point: a third party can recompute it and check that the score was not quietly changed.

`attest` writes that fingerprint into a `manage_data` operation on Stellar testnet, so the score has a public, timestamped, tamper-proof receipt.

---

## Who it is for

- Wallets and on-ramps deciding which asset strings to display or accept.
- DeFi front ends that need a quick risk label before listing a token.
- Anyone who has ever pasted an asset address and wondered if it is the real one.

It is deliberately **not** a certifying authority. It reads what issuers publish; it does not audit them. A high score means "the public evidence is strong", not "this asset is safe".

---

## How to run

Requirements: Python 3.10+. No API keys, no secrets, no database.

```bash
python -m pip install -r requirements.txt

# Score an asset (text report)
PYTHONPATH=src python -m chainlens analyze USDC:GA5ZSEJYB37JRC5AVCIA5MOP4RHTM335X2KGX3IHOJAPP5RE34K4KZVN

# Machine-readable report, saved for anchoring
PYTHONPATH=src python -m chainlens analyze USDC:GA5ZSEJYB37JRC5AVCIA5MOP4RHTM335X2KGX3IHOJAPP5RE34K4KZVN \
  --save docs/usdc_report.json --json

# Verify the scoring logic offline (no network)
PYTHONPATH=src python -m chainlens selfcheck

# Run the test suite
PYTHONPATH=src python -m pytest -q
```

Install as a package instead, if you prefer:

```bash
pip install -e .
chainlens analyze USDC:GA5ZSEJYB37JRC5AVCIA5MOP4RHTM335X2KGX3IHOJAPP5RE34K4KZVN
```

### Anchoring a report on-chain

```bash
# Creates a throwaway, friendbot-funded testnet account and anchors the report
PYTHONPATH=src python -m chainlens attest --from-report docs/usdc_report.json --new-account
```

The command prints the transaction hash and explorer URL. The account secret is printed to stderr once and never stored by ChainLens. For repeat runs use your own testnet key via `--secret` or `CHAINLENS_SECRET`. **Never use a mainnet secret.**

---

## Verifiable evidence from this hackathon

All of this was produced during the event window. Nothing below is mocked.

- **Scored asset (real, mainnet):** `USDC:GA5ZSEJYB37JRC5AVCIA5MOP4RHTM335X2KGX3IHOJAPP5RE34K4KZVN` — Circle's USDC, 2.64M+ authorized holders, `circle.com` stellar.toml.
- **Score:** 80/100 — transparency 30, adoption 25, control risk 15, liquidity 10. Full report: [`docs/usdc_report.json`](docs/usdc_report.json).
- **Fingerprint:** `400d35dde798719ba0d19b311e466ddb32bf968d578f1ea5afda31dca08e3089`
- **Anchor transaction:** `ce5901747b61be98e057ba6193fbae1d89693f8ddbd95952da1ae5e0c29daf1d` on Stellar testnet, ledger 6237239, source account `GCD6ESVX6ZLR7FFMZVOLDVDAAITHEUGR432UDS66O5TXMIJPB5C5JUOE`.
- **Explorer:** https://stellar.expert/explorer/testnet/tx/ce5901747b61be98e057ba6193fbae1d89693f8ddbd95952da1ae5e0c29daf1d

To verify the anchor yourself, read the transaction's operations on Horizon and decode the `manage_data` value:

```
GET https://horizon-testnet.stellar.org/transactions/ce5901747b61be98e057ba6193fbae1d89693f8ddbd95952da1ae5e0c29daf1d/operations
```

The first operation's value base64-decodes to the fingerprint above.

**Control case:** a lookalike `USDC` issued by `GDZYDKJ2Z5SXZ3L4EGA6CJ4UFWJTYGFPEBB3W4D5VGGHQFX6PGJ2HRXV` (one holder, no stellar.toml) scores **20/100 — high-risk**. The scoring model separates the two by 60 points.

---

## Honest notes

- The fingerprint is computed over evidence including the live holder count. Holder counts drift over time, so re-running `analyze` later can legitimately produce a different hash. The saved report in `docs/` is the exact snapshot that was anchored; use `attest --from-report` to bind a transaction to that snapshot.
- Network calls to `horizon.stellar.org` need normal internet access. Scoring logic, fingerprints and tests run fully offline.
- The model weights are my own judgement, not a standard. They are all in `scoring.py`, one function per dimension, so they are easy to inspect and disagree with. That is intentional.
- This tool was built for Stellar Hacks: Full Orbit. The method (canonical JSON → fingerprint → on-chain anchor) is adapted from my earlier project SubnetLens, reimplemented here for Stellar assets and the Stellar network. See [`docs/originality.md`](docs/originality.md).

---

## Project layout

```
src/chainlens/
  models.py       # data shapes that define a report
  fingerprint.py  # canonical JSON + SHA-256
  scoring.py      # the four scoring functions (pure)
  collector.py    # all Horizon / stellar.toml I/O lives here
  attest.py       # manage_data anchoring on testnet
  cli.py          # analyze / attest / selfcheck
  selftest.py     # offline determinism checks
tests/            # 26 unit tests, no network required
docs/
  usdc_report.json  # the anchored snapshot
  originality.md
```
