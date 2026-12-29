"""Command-line interface for ChainLens."""

from __future__ import annotations

import json
import sys

from .attest import attest, fetch_onchain_attestation, generate_funded_account
from .collector import Collector
from .fingerprint import fingerprint_payload
from .models import AssetRef
from .scoring import assess

BANNER = "ChainLens — Stellar asset due-diligence"


def _render_text(report, fingerprint: str) -> str:
    ev = report.evidence
    lines = [
        "",
        f"  {BANNER}",
        "  " + "=" * 56,
        f"  Asset       {ev.ref.canonical}",
        f"  Network     {ev.ref.network}",
        f"  Score       {report.total}/100  →  {report.verdict}",
        f"  Fingerprint {fingerprint}",
        "",
    ]
    for d in report.dimensions:
        bar_len = 20
        filled = int(round(d.ratio * bar_len))
        bar = "#" * filled + "." * (bar_len - filled)
        lines.append(f"  {d.label:<28} {bar} {d.score:>2}/{d.max_score}")
        for reason in d.reasons:
            lines.append(f"      - {reason}")
        lines.append("")
    return "\n".join(lines)


def build_parser():
    import argparse

    p = argparse.ArgumentParser(
        prog="chainlens",
        description="Score a Stellar asset's trustworthiness from public on-chain data.",
    )
    sub = p.add_subparsers(dest="command", required=True)

    a = sub.add_parser("analyze", help="score an asset (CODE:ISSUER)")
    a.add_argument("asset", help="e.g. USDC:GA5ZSEJYB37JRC5AVCIA5MOP4RHTM335X2KGX3IHOJAPP5RE34K4KZVN")
    a.add_argument("--network", choices=["mainnet", "testnet"], default="mainnet")
    a.add_argument("--json", action="store_true", help="emit the verifiable JSON report")
    a.add_argument("--save", metavar="PATH", help="write the JSON report to a file")

    t = sub.add_parser("attest", help="anchor a report fingerprint on Stellar testnet")
    t.add_argument("asset", nargs="?", help="CODE:ISSUER (not needed with --from-report)")
    t.add_argument("--secret", help="throwaway testnet secret (or set CHAINLENS_SECRET)")
    t.add_argument("--network", choices=["mainnet", "testnet"], default="mainnet")
    t.add_argument("--new-account", action="store_true", help="create+fund a throwaway testnet account")
    t.add_argument("--from-report", metavar="PATH", help="use the fingerprint from a saved report JSON")

    c = sub.add_parser("compare", help="score two assets side by side")
    c.add_argument("assets", nargs=2, help="two CODE:ISSUER strings")
    c.add_argument("--network", choices=["mainnet", "testnet"], default="mainnet")
    c.add_argument("--json", action="store_true", help="emit machine-readable comparison")

    v = sub.add_parser("verify", help="check a Stellar transaction against a saved report")
    v.add_argument("--tx", required=True, help="Stellar testnet transaction hash")
    v.add_argument("--report", metavar="PATH", help="saved report JSON to compare against")
    v.add_argument("--network", choices=["mainnet", "testnet"], default="testnet")
    v.add_argument("--json", action="store_true", help="emit machine-readable verification result")

    sub.add_parser("selfcheck", help="run built-in scoring self-checks offline")
    return p


def _cmd_verify(args) -> int:
    horizon = (
        "https://horizon.stellar.org" if args.network == "mainnet" else "https://horizon-testnet.stellar.org"
    )
    report: dict | None = None
    if args.report:
        try:
            with open(args.report, encoding="utf-8") as fh:
                report = json.load(fh)
        except Exception as exc:  # noqa: BLE001
            print(f"error: cannot read report: {exc}", file=sys.stderr)
            return 2

    code = None
    if report and report.get("asset"):
        code = str(report["asset"]).split(":", 1)[0]

    try:
        onchain, tx = fetch_onchain_attestation(args.tx, code=code, horizon_url=horizon)
    except Exception as exc:  # noqa: BLE001
        print(f"error: cannot verify transaction: {exc}", file=sys.stderr)
        return 1

    payload = {
        "transaction": args.tx,
        "successful": bool(tx.get("successful")),
        "ledger": tx.get("ledger"),
        "created_at": tx.get("created_at"),
        "source_account": tx.get("source_account"),
        "data_name": onchain.data_name,
        "onchain_fingerprint": onchain.fingerprint,
        "onchain_short_id": onchain.short_id,
        "onchain_score": onchain.score,
    }

    if report is None:
        print(json.dumps(payload, indent=2))
        return 0

    expected_fp = str(report.get("fingerprint", ""))
    checks = {
        "transaction_successful": bool(tx.get("successful")),
        "fingerprint_matches": onchain.fingerprint == expected_fp,
        "short_id_matches": onchain.short_id == expected_fp[:16],
        "score_matches": onchain.score == int(report.get("total", -1)),
    }
    payload["report_fingerprint"] = expected_fp
    payload["report_score"] = report.get("total")
    payload["checks"] = checks
    payload["result"] = "PASS" if all(checks.values()) else "FAIL"

    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(f"  ChainLens anchor check: {payload['result']}")
        print("  " + "-" * 56)
        print(f"  Tx        {args.tx}")
        print(f"  Ledger    {payload['ledger']}  ({payload['created_at']})")
        print(f"  Data key  {onchain.data_name}")
        print(f"  On-chain  {onchain.fingerprint}")
        print(f"  Report    {expected_fp}")
        print(f"  Score     on-chain {onchain.score} / report {report.get('total')}")
        for k, ok in checks.items():
            print(f"  [{'ok' if ok else 'FAIL'}] {k}")
    return 0 if payload["result"] == "PASS" else 1


def _cmd_compare(args) -> int:
    collector = Collector(network=args.network)
    rows = []
    for raw in args.assets:
        try:
            ref = AssetRef.parse(raw, network=args.network)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        report = assess(collector.collect(ref))
        fp = fingerprint_payload(report.stable_payload())
        rows.append(
            {
                "asset": ref.canonical,
                "total": report.total,
                "verdict": report.verdict,
                "fingerprint": fp,
                "dimensions": {d.key: d.score for d in report.dimensions},
            }
        )
    if args.json:
        print(json.dumps({"assets": rows, "delta": rows[0]["total"] - rows[1]["total"]}, indent=2))
        return 0
    keys = list(rows[0]["dimensions"].keys())
    print("  " + "=" * 72)
    print(f"  {'':<18}" + "".join(f"{r['asset'][:12]:>14}" for r in rows))
    print("  " + "=" * 72)
    for k in keys:
        print(f"  {k:<18}" + "".join(f"{r['dimensions'][k]:>14}" for r in rows))
    print("  " + "-" * 72)
    print(f"  {'TOTAL':<18}" + "".join(f"{r['total']:>14}" for r in rows))
    print(f"  {'VERDICT':<18}" + "".join(f"{r['verdict']:>14}" for r in rows))
    print(f"\n  Delta: {rows[0]['total'] - rows[1]['total']} points")
    return 0


def _report_json(report, fingerprint: str) -> dict:
    # Top-level convenience fields for humans and the --from-report path.
    # They are NOT part of stable_payload(), so they never affect the hash.
    return {
        "asset": report.evidence.ref.canonical,
        "network": report.evidence.ref.network,
        **report.stable_payload(),
        "fingerprint": fingerprint,
        "generated_at": report.generated_at,
    }


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.command == "selfcheck":
        from .selftest import run_selfcheck

        return run_selfcheck()
    if args.command == "verify":
        return _cmd_verify(args)
    if args.command == "compare":
        return _cmd_compare(args)

    # Attesting from a saved report binds the on-chain hash to exactly the
    # JSON a judge reads — no re-collection, no drift in holder counts.
    saved: dict | None = None
    if getattr(args, "from_report", None):
        try:
            with open(args.from_report, encoding="utf-8") as fh:
                saved = json.load(fh)
        except Exception as exc:  # noqa: BLE001
            print(f"error: cannot read report: {exc}", file=sys.stderr)
            return 2
        args.asset = saved["asset"]

    if not args.asset:
        print("error: provide an asset or --from-report", file=sys.stderr)
        return 2

    try:
        ref = AssetRef.parse(args.asset, network=args.network)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.command == "analyze":
        evidence = Collector(network=args.network).collect(ref)
        report = assess(evidence)
        fingerprint = fingerprint_payload(report.stable_payload())
        if args.json:
            text = json.dumps(_report_json(report, fingerprint), indent=2, ensure_ascii=False)
        else:
            text = _render_text(report, fingerprint)
        print(text)
        if args.save:
            with open(args.save, "w", encoding="utf-8") as fh:
                json.dump(_report_json(report, fingerprint), fh, indent=2, ensure_ascii=False)
                fh.write("\n")
            print(f"\n[saved] {args.save}", file=sys.stderr)
        return 0

    if args.command == "attest":
        if saved is not None:
            fingerprint = saved["fingerprint"]
            total = int(saved["total"])
            verdict = saved["verdict"]
        else:
            evidence = Collector(network=args.network).collect(ref)
            report = assess(evidence)
            fingerprint = fingerprint_payload(report.stable_payload())
            total, verdict = report.total, report.verdict

        secret = args.secret
        if args.new_account or not secret:
            print("[*] creating a throwaway funded testnet account ...", file=sys.stderr)
            secret = generate_funded_account()
            print(f"[*] keep this secret private (never commit): {secret}", file=sys.stderr)
        try:
            result = attest(ref.code, total, fingerprint, secret=secret)
        except Exception as exc:  # noqa: BLE001
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(
            json.dumps(
                {
                    "asset": ref.canonical,
                    "score": total,
                    "verdict": verdict,
                    "fingerprint": fingerprint,
                    "transaction_hash": result.transaction_hash,
                    "account": result.account,
                    "ledger": result.ledger,
                    "explorer": result.explorer_url(),
                },
                indent=2,
            )
        )
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
