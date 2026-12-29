# ChainLens

**Given a Stellar `CODE:ISSUER` string, how much public evidence is there that this is the asset you think it is?**

On Stellar, `USDC` is not an identity. Anyone can issue an asset called USDC; the issuer account is what separates Circle's USDC from a lookalike. ChainLens takes the full asset string, reads public Horizon data and the issuer's `stellar.toml`, returns a 0–100 score with the reasons behind it, and can anchor the report's fingerprint in a Stellar transaction.

Built for **Stellar Hacks: Full Orbit** (Dec 2026).

![ChainLens](docs/logo.png)

---

## Try it in 30 seconds

```bash
python -m pip install -r requirements.txt
PYTHONPATH=src python -m chainlens compare \
  USDC:GA5ZSEJYB37JRC5AVCIA5MOP4RHTM335X2KGX3IHOJAPP5RE34K4KZVN \
  USDC:GDZYDKJ2Z5SXZ3L4EGA6CJ4UFWJTYGFPEBB3W4D5VGGHQFX6PGJ2HRXV
```

Real output from this repo (`docs/verification.txt`):

```
                      USDC:GA5ZSEJ  USDC:GDZYDKJ
  transparency                  30             0
  adoption                      25             0
  control_risk                  15            20
  liquidity                     10             0
  ------------------------------------------------------------------------
  TOTAL                         80            20
  VERDICT                 credible     high-risk

  Delta: 60 points
```

Both are called USDC. One has 2.64M+ authorized trustlines and a `stellar.toml` on `circle.com`. The other has one holder and no metadata. The `control_risk` column goes the other way on purpose: the lookalike's issuer never enabled clawback or revocable flags, so it scores 20/20 there while the real issuer scores 15/20. An account with no controls configured is not automatically more trustworthy than one with a published compliance policy. That is why the score is broken into reasons instead of a single opaque number.

---

## What it actually checks

| Dimension | Max | Source |
|---|---:|---|
| Issuer transparency | 30 | `home_domain`, `https://<domain>/.well-known/stellar.toml` (`ORG_NAME`, `CURRENCIES` code+issuer match, `ACCOUNTS`) |
| Adoption | 25 | `/assets` → `accounts.authorized`, log scale |
| Control risk | 20 | `flags` on the issuer account: clawback, revocable, required, immutable |
| Liquidity evidence | 25 | `/orderbook` against native XLM plus `/trades` (many stablecoins trade against EURC or USDC instead of XLM) |

A report is canonical JSON (sorted keys, compact separators) hashed with SHA-256. That hash is the fingerprint. Timestamps are left out of the hash so the same evidence always gives the same fingerprint.

`attest` writes the fingerprint into two `manage_data` entries on Stellar testnet, staying under the 64-byte per-value limit:

- `cl_<CODE>_fp` → the 64-character SHA-256 hex digest
- `cl_<CODE>_id` → `<first 16 chars>:<total score>`

`verify` reads those entries back from Horizon, base64-decodes them, and checks them against a saved report. No manual curl-and-decode needed.

---

## On-chain proof, one command

The reported USDC snapshot was anchored on **2026-12-14T00:57:27Z**, ledger 6237239, inside the hackathon window.

```bash
PYTHONPATH=src python -m chainlens verify \
  --tx ce5901747b61be98e057ba6193fbae1d89693f8ddbd95952da1ae5e0c29daf1d \
  --report docs/usdc_report.json
```

```
  ChainLens anchor check: PASS
  Tx        ce5901747b61be98e057ba6193fbae1d89693f8ddbd95952da1ae5e0c29daf1d
  Ledger    6237239  (2026-12-14T00:57:27Z)
  Data key  cl_USDC_fp
  On-chain  400d35dde798719ba0d19b311e466ddb32bf968d578f1ea5afda31dca08e3089
  Report    400d35dde798719ba0d19b311e466ddb32bf968d578f1ea5afda31dca08e3089
  Score     on-chain 80 / report 80
  [ok] transaction_successful
  [ok] fingerprint_matches
  [ok] short_id_matches
  [ok] score_matches
```

Explorer: https://stellar.expert/explorer/testnet/tx/ce5901747b61be98e057ba6193fbae1d89693f8ddbd95952da1ae5e0c29daf1d

`verify` exits 0 on PASS and 1 on mismatch, so it can run in a CI check. Full transcript of the test suite, self-check, verify and compare runs is in [`docs/verification.txt`](docs/verification.txt).

---

## Demo recording

43-second terminal recording of the actual commands: `selfcheck`, `compare` (real USDC vs the lookalike), `verify` (PASS against ledger 6237239), and `pytest` (30 passed).

https://vimeo.com/1258509266

Mirror (direct mp4): https://github.com/xiaohada/chainlens/releases/download/v1.1-demo/chainlens_demo.mp4

---

## How to run

Requirements: Python 3.10+. No API keys, no database, no mainnet secret.

```bash
python -m pip install -r requirements.txt

# Score one asset (human-readable)
PYTHONPATH=src python -m chainlens analyze USDC:GA5ZSEJYB37JRC5AVCIA5MOP4RHTM335X2KGX3IHOJAPP5RE34K4KZVN

# Save a machine-readable report for anchoring / verification
PYTHONPATH=src python -m chainlens analyze USDC:GA5ZSEJYB37JRC5AVCIA5MOP4RHTM335X2KGX3IHOJAPP5RE34K4KZVN \
  --save docs/usdc_report.json --json

# Compare two asset strings
PYTHONPATH=src python -m chainlens compare CODE:ISSUER_A CODE:ISSUER_B

# Check a saved report against a Stellar transaction
PYTHONPATH=src python -m chainlens verify --tx <TX_HASH> --report docs/usdc_report.json

# Offline checks (no network)
PYTHONPATH=src python -m chainlens selfcheck
PYTHONPATH=src python -m pytest -q
```

Environment variables: `CHAINLENS_SECRET` is only used by `attest` if you prefer supplying a testnet secret yourself. Otherwise `attest --new-account` creates and friendbot-funds a throwaway account and prints its secret once to stderr. ChainLens never stores it. **Never pass a mainnet secret.**

To anchor a saved report:

```bash
PYTHONPATH=src python -m chainlens attest --from-report docs/usdc_report.json --new-account
```

`--from-report` uses the hash from the JSON file rather than re-collecting live data, so holder-count drift cannot change what you anchor.

---

## Who would use this

- Wallet and on-ramp teams deciding which `CODE:ISSUER` strings to display or accept.
- DeFi front ends that want a reason list, not a binary "listed / not listed" flag, before adding a token.
- Anyone pasting an asset address and wanting to check the issuer before signing anything.

The JSON report is flat and has no secrets; `--json` plus `verify`'s exit code are enough to wire it into an internal review script or CI job.

---

## Limits, stated plainly

- This is an evidence score, not a safety guarantee or an audit. A high score means the issuer publishes strong public evidence; it does not mean the asset is safe or that the issuer is who it claims to be.
- Holder counts change. Re-running `analyze` later can produce a different fingerprint, which is normal. Use the saved report in `docs/` with `attest --from-report` and `verify` to check a fixed snapshot.
- The weights are my judgement, not a standard. Each dimension is one function in `scoring.py`, easy to read and argue with.
- `stellar.toml` is parsed with a narrow regex scanner for the fields listed above, not a full TOML parser. It only fetches `https://` on the issuer's declared `home_domain`.

Two things I got wrong while building this, in case it saves someone else time: `stellar-sdk` 17 uses `append_operation`, not the older builder call; and checking liquidity only through `/orderbook` made Circle's USDC look illiquid because it has no direct XLM book. Adding `/trades` with `counter_asset_type=native` fixed that — omitting that parameter makes Horizon return 400.

The canonical-JSON → fingerprint → on-chain anchor method is adapted from my earlier Bittensor project SubnetLens, reimplemented here for Stellar assets, Horizon data and `manage_data`. No source file is shared; details in [`docs/originality.md`](docs/originality.md).

---

## Project layout

```
src/chainlens/
  models.py       # report shapes; keeping them stable is what keeps hashes stable
  fingerprint.py  # canonical JSON + SHA-256
  scoring.py      # four pure scoring functions
  collector.py    # all Horizon / stellar.toml I/O lives here
  attest.py       # manage_data anchoring + decoding for verify
  cli.py          # analyze / attest / compare / verify / selfcheck
  selftest.py     # 7 offline checks
tests/            # 30 unit tests, no network required
docs/
  usdc_report.json  # the anchored snapshot
  verification.txt  # real command transcript
  originality.md
  logo.png
```
