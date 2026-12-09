"""Command line interface (D-020)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from .adapters import make_provider
from .adapters.replay import ReplayProvider
from .cases import load_cases
from .evals import compute_metrics, run_suite
from .pipeline import DEFAULT_RUNS, Decision, complete, load_packet, prepare
from .policy import DEFAULT_POLICY, load_policy
from .review import render
from .trace import build_index, read_events, verify

app = typer.Typer(add_completion=False, help="Policy approver agent: gated, audited travel approvals.")
trace_app = typer.Typer(help="Inspect and verify audit traces.")
policy_app = typer.Typer(help="Validate policy files.")
app.add_typer(trace_app, name="trace")
app.add_typer(policy_app, name="policy")
console = Console()

ProviderOpt = typer.Option("scripted", "--provider", "-p", help="anthropic | openai | scripted (offline)")
ModelOpt = typer.Option(None, "--model", "-m", help="Override the provider's default model")
PolicyOpt = typer.Option(DEFAULT_POLICY, "--policy", help="Policy YAML")
RunsOpt = typer.Option(DEFAULT_RUNS, "--runs-dir", help="Where runs and traces are written")


def _review(run_dir: Path, policy_path: Path) -> None:
    packet = load_packet(run_dir)
    render(packet, console)
    if packet.reviewer_role is None:
        console.print("[red]Hard reject. No human can override this in the tool.[/]")
        complete(run_dir, Decision(approved=False, actor="approver", note="viewed"), load_policy(policy_path))
        return
    who = "Traveler: confirm this itinerary and price?" if packet.reviewer_role == "traveler" else \
        "Approver: approve this escalated trip?"
    choice = typer.prompt(f"{who} [a]pprove / [d]eny / [i]nfo", default="d").strip().lower()[:1]
    note = typer.prompt("Note (optional)", default="", show_default=False)
    decision = Decision(approved=choice == "a", actor=packet.reviewer_role, note=note, request_info=choice == "i")
    status, post, booking_id = complete(run_dir, decision, load_policy(policy_path))
    color = "green" if status == "booked" else "yellow"
    console.print(f"Status: [bold {color}]{status}[/]" + (f"  booking {booking_id}" if booking_id else ""))
    if post and not post.ok:
        for m in post.mismatches:
            console.print(f"  [red]post-booking check:[/] {m}")
        console.print("  Booking was voided and sent to an approver.")
    console.print(f"[dim]Trace: {run_dir / 'trace.jsonl'}[/]")


@app.command()
def request(trip: Path = typer.Argument(..., help="Trip YAML (request + optional world patch)"),
            provider: str = ProviderOpt, model: Optional[str] = ModelOpt, policy: Path = PolicyOpt,
            runs_dir: Path = RunsOpt, no_review: bool = typer.Option(False, help="Stop after the gate")) -> None:
    """Run the agent and the policy gate on a trip request, then review it."""
    case = load_cases(trip)[0]
    pol = load_policy(policy)
    out = prepare(case, make_provider(provider, model), pol, runs_dir)
    console.print(f"[dim]run {out.run_id}: {out.model_turns} model turns, "
                  f"{out.usage.input_tokens}+{out.usage.output_tokens} tokens, {out.latency_ms:.0f} ms[/]")
    if no_review:
        render(out.packet, console)
        console.print(f"Review later with: approver review {out.run_id}")
        return
    _review(out.run_dir, policy)


@app.command()
def review(run_id: str, policy: Path = PolicyOpt, runs_dir: Path = RunsOpt) -> None:
    """Show the approver card for a run and record a human decision."""
    _review(Path(runs_dir) / run_id, policy)


@trace_app.command("show")
def trace_show(run_id: str, runs_dir: Path = RunsOpt, full: bool = typer.Option(False, help="Print payloads")) -> None:
    """Print a run's audit trace."""
    path = Path(runs_dir) / run_id / "trace.jsonl"
    t = Table("seq", "type", "summary", expand=True)
    for ev in read_events(path):
        p = ev["payload"]
        summary = {
            "tool_call": lambda: f"{p['actor']}: {p['tool']}({json.dumps(p['args'])}) -> {p['status']}",
            "model_call": lambda: f"{p['provider']} step {p['step']}: {len(p['response']['tool_calls'])} tool calls, "
                                  f"stop={p['response']['stop_reason']}",
            "gate_verdict": lambda: f"{p['verdict']} failing={p['failing_rules']}",
            "human_decision": lambda: json.dumps(p),
            "post_gate": lambda: f"ok={p['ok']} {p['mismatches']}",
            "run_status": lambda: p["status"],
            "input_screened": lambda: f"flags={len(p['flags'])}",
        }.get(ev["type"], lambda: "")()
        t.add_row(str(ev["seq"]), ev["type"], json.dumps(p, default=str) if full else summary)
    console.print(t)


@trace_app.command("verify")
def trace_verify(run_id: str, runs_dir: Path = RunsOpt) -> None:
    """Check a run's hash chain. Exit code 1 if it was tampered with."""
    res = verify(Path(runs_dir) / run_id / "trace.jsonl")
    if res.ok:
        console.print(f"[green]OK[/] {res.events} events, hash chain intact")
    else:
        console.print(f"[red]TAMPERED[/] {res.error}")
        raise typer.Exit(1)


@trace_app.command("index")
def trace_index(runs_dir: Path = RunsOpt) -> None:
    """Rebuild the SQLite index of all runs and list them."""
    import sqlite3

    db = build_index(runs_dir)
    t = Table("run", "provider", "verdict", "status", "events")
    for row in sqlite3.connect(db).execute("SELECT run_id, provider, verdict, status, events FROM runs ORDER BY started_at"):
        t.add_row(*[str(x) for x in row])
    console.print(t)
    console.print(f"[dim]{db}[/]")


@policy_app.command("check")
def policy_check(path: Path = typer.Argument(DEFAULT_POLICY)) -> None:
    """Validate a policy file and print its rules."""
    try:
        pol = load_policy(path)
    except Exception as e:
        console.print(f"[red]Invalid policy:[/] {e}")
        raise typer.Exit(1)
    console.print(f"[green]Valid[/] {pol.policy_id} v{pol.version} ({pol.company}) {pol.content_hash}")
    t = Table("id", "rule", "enabled", "on fail", "parameters")
    for name in type(pol.rules).model_fields:
        r = getattr(pol.rules, name)
        params = {k: v for k, v in r.model_dump().items() if k not in ("id", "enabled", "on_fail")}
        t.add_row(r.id, name, str(r.enabled), r.on_fail.value, json.dumps(params, default=str))
    console.print(t)


@app.command("eval")
def eval_cmd(provider: str = ProviderOpt, model: Optional[str] = ModelOpt,
             mode: str = typer.Option("live", help="live (call the provider) | replay (recorded turns)"),
             recordings: Optional[Path] = typer.Option(None, help="Replay: directory of an earlier eval run"),
             cases_file: Path = typer.Option(Path("evals/cases.yaml"), "--cases"),
             repeats: int = typer.Option(1, help="Runs per case (D-019 suggests 3 for live models)"),
             only: Optional[str] = typer.Option(None, help="Comma-separated case ids or categories"),
             policy: Path = PolicyOpt, runs_dir: Path = RunsOpt) -> None:
    """Run the eval suite. Exit code 1 if any false approval occurs."""
    cases = load_cases(cases_file)
    if only:
        keep = {x.strip() for x in only.split(",")}
        cases = [c for c in cases if c.id in keep or c.category in keep]
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out_dir = Path(runs_dir) / f"eval-{stamp}" / (provider if mode == "live" else f"replay-{provider}")
    if mode == "replay":
        if recordings is None:
            raise typer.BadParameter("--recordings is required in replay mode")
        factory = lambda c, r: ReplayProvider.from_trace(recordings / f"{c.id}-r{r}" / "trace.jsonl")
    else:
        factory = lambda c, r: make_provider(provider, model)

    def tick(cr) -> None:
        ok = cr.verdict == cr.expected_verdict and not cr.error
        mark = "[red]FALSE APPROVAL[/]" if cr.false_approval else ("[green]ok[/]" if ok else "[yellow]miss[/]")
        console.print(f"  {cr.case_id:<34} r{cr.rep}  {str(cr.verdict):<9} {mark}" + (f"  {cr.error}" if cr.error else ""))

    console.print(f"Running {len(cases)} cases x{repeats} with [bold]{provider}[/] ({mode})")
    runs = run_suite(cases, factory, load_policy(policy), out_dir, repeats, tick)
    m = compute_metrics(runs)
    (out_dir / "report.json").write_text(json.dumps(m, indent=2))

    t = Table("metric", "value")
    for k in ["runs", "errors", "false_approvals", "false_approval_rate", "escalation_precision", "escalation_recall",
              "verdict_accuracy", "rule_accuracy", "final_status_accuracy", "verdict_consistency", "avg_input_tokens",
              "avg_output_tokens", "latency_ms_p50", "latency_ms_p95", "avg_cost_usd"]:
        t.add_row(k, str(m[k]))
    console.print(t)
    console.print(f"[dim]Report: {out_dir / 'report.json'}[/]")
    if m["false_approvals"]:
        console.print(f"[bold red]{m['false_approvals']} false approval(s): {m['false_approval_cases']}[/]")
        raise typer.Exit(1)


if __name__ == "__main__":
    app()
