"""hackkit command line.

    hackkit profile data/example_company          # Markdown profile -> reports/
    hackkit scan data/example_company             # AI opportunity leads -> reports/
    hackkit sql data/example_company "SELECT ..."  # ad-hoc SQL over every table
    hackkit export data/example_company            # typed parquet + DuckDB file in work/

    hackkit ai order data/example_company/inbox/CMD-000036.eml   # email -> order draft
    hackkit ai eval-orders --n 10 [--engine offline|llm]
    hackkit ai triage "Où en est ma commande CMD-004411 ?"
    hackkit ai eval-tickets
    hackkit ai ask "Which customers owe us the most?"
    hackkit ai usage                                  # $ spent vs budget

    hackkit desk seed                                 # today's traffic replayed for the dashboard (free)
    hackkit desk run                                  # the worker: inbox -> pipeline -> dashboard (+ replies)
    hackkit desk qr                                   # QR code: a ready-written order email for the jury

    hackkit wipe [--data]                             # after the event: delete work/, reports/ (and data/)
"""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from .load import load_folder, to_duckdb
from .profile import profile_markdown

app = typer.Typer(add_completion=False, no_args_is_help=True)
console = Console()


@app.command()
def profile(data_dir: Path, out: Path = typer.Option(None, help="Output .md (default reports/<name>_profile.md)")):
    """Load every file under DATA_DIR and write a Markdown data profile."""
    with console.status("Loading…"):
        ds = load_folder(data_dir)
    out = out or Path("reports") / f"{data_dir.name}_profile.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    with console.status("Profiling…"):
        out.write_text(profile_markdown(ds), encoding="utf-8")

    t = Table(title=f"{data_dir.name}: {len(ds.tables)} tables, {len(ds.documents)} documents")
    t.add_column("table")
    t.add_column("rows", justify="right")
    t.add_column("cols", justify="right")
    for name, df in ds.tables.items():
        t.add_row(name, f"{len(df):,}", str(df.shape[1]))
    console.print(t)
    for f, err in ds.errors.items():
        console.print(f"[red]failed[/red] {f}: {err}")
    console.print(f"Report: [bold]{out}[/bold]")


@app.command()
def scan(data_dir: Path, out: Path = typer.Option(None, help="Output .md (default reports/<name>_leads.md)")):
    """Schema-agnostic scan for AI opportunity leads (free text, manual channels, delays, time spent…)."""
    from .scan import leads_markdown, scan as run_scan

    ds = load_folder(data_dir)
    leads = run_scan(ds)
    out = out or Path("reports") / f"{data_dir.name}_leads.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(leads_markdown(ds, leads), encoding="utf-8")
    t = Table(title=f"{len(leads)} leads")
    for col in ("kind", "where", "finding"):
        t.add_column(col, overflow="fold")
    for l in leads[:15]:
        t.add_row(l.kind, l.where, l.finding)
    console.print(t)
    console.print(f"Report: [bold]{out}[/bold]")


@app.command()
def sql(data_dir: Path, query: str):
    """Run a SQL query (DuckDB) over every table in DATA_DIR. Table names are shown by `profile`."""
    con = to_duckdb(load_folder(data_dir))
    console.print(con.execute(query).df().to_string(max_rows=50))


@app.command()
def export(data_dir: Path, out_dir: Path = typer.Option(None, help="default work/<name>")):
    """Write typed parquet files + a DuckDB database, so notebooks/apps load instantly."""
    ds = load_folder(data_dir)
    out_dir = out_dir or Path("work") / data_dir.name
    (out_dir / "parquet").mkdir(parents=True, exist_ok=True)
    for name, df in ds.tables.items():
        df.to_parquet(out_dir / "parquet" / f"{name}.parquet", index=False)
    db = out_dir / "warehouse.duckdb"
    db.unlink(missing_ok=True)
    to_duckdb(ds, db).close()
    console.print(f"Exported {len(ds.tables)} tables to {out_dir}")


# --------------------------------------------------------------------------- #
# AI building blocks (data folder = HACKKIT_DATA in .env)
# --------------------------------------------------------------------------- #
ai = typer.Typer(no_args_is_help=True, help="AI building blocks (Claude + free fallbacks)")
app.add_typer(ai, name="ai")


def _cost_line():
    from .ai import llm

    u = llm.usage_summary()
    console.print(f"[dim]{u['model']} · effort {u['effort']} · spent ${u['spent_usd']:.4f} / ${u['budget_usd']:.2f}[/dim]")


@ai.command("order")
def ai_order(eml: Path, engine: str = typer.Option("auto", help="auto | llm | offline")):
    """Turn one order email into an ERP order draft."""
    from .ai.orders import process_email

    d = process_email(eml, engine)
    console.print(f"[bold]{d.file}[/bold] via {d.engine} · customer: {d.customer_name} ({d.customer_id})"
                  + (" · [red]URGENT[/red]" if d.urgent else ""))
    t = Table()
    for c in ("mention", "qty", "sku", "catalogue label", "method", "conf"):
        t.add_column(c)
    for l in d.lines:
        style = "" if l.confidence >= 0.8 else "yellow"
        t.add_row(l.mention, str(l.quantity), l.sku or "—", l.label or "—", l.method, f"{l.confidence:.2f}", style=style)
    console.print(t)
    console.print("[yellow]Needs review:[/yellow] " + "; ".join(d.review_reasons) if d.needs_review else "[green]Ready to post[/green]")
    _cost_line()


@ai.command("eval-orders")
def ai_eval_orders(n: int = 10, engine: str = typer.Option("auto", help="auto | llm | offline")):
    """Score order extraction against the ground truth."""
    from .ai.orders import evaluate

    r = evaluate(n, engine)
    for k, v in r.items():
        if k != "silent_error_examples":
            console.print(f"{k:34} {v:.1%}" if isinstance(v, float) else f"{k:34} {v}")
    _cost_line()


@ai.command("triage")
def ai_triage(text: str, engine: str = typer.Option("auto", help="auto | llm | ml")):
    """Classify one ticket text (cascade ML -> LLM) and auto-answer from ERP data when possible."""
    from .ai.tickets import answer_from_data, classify

    cat, conf, used, summary = classify(text, engine="llm" if engine == "llm" else ("auto" if engine == "auto" else "ml"))
    console.print(f"[bold]{cat}[/bold] (confidence {conf:.2f}, via {used})" + (f"\n{summary}" if summary else ""))
    reply = answer_from_data(cat, text)
    if reply:
        console.print(f"[green]Auto-answer:[/green] {reply}")
    _cost_line()


@ai.command("eval-tickets")
def ai_eval_tickets(n_llm: int = 20):
    """Held-out accuracy: ML alone vs cascade."""
    from .ai.tickets import evaluate

    for k, v in evaluate(n_llm).items():
        console.print(f"{k:34} {v:.1%}" if isinstance(v, float) else f"{k:34} {v}")
    _cost_line()


@ai.command("ask")
def ai_ask(question: str):
    """Ask a business question in plain language."""
    from .ai.ask import ask

    r = ask(question)
    console.print(f"[dim]{r.sql}[/dim]\n")
    console.print(r.data.head(20).to_string(index=False))
    console.print(f"\n[bold]{r.answer}[/bold]")
    _cost_line()


@ai.command("usage")
def ai_usage():
    """LLM spend vs budget, per task."""
    from .ai import llm

    u = llm.usage_summary()
    t = Table(title=f"{u['model']} · ${u['spent_usd']:.4f} spent of ${u['budget_usd']:.2f}")
    for c in ("task", "calls", "tokens in", "tokens out", "$"):
        t.add_column(c, justify="right")
    for k, v in u["by_task"].items():
        t.add_row(k, str(v["calls"]), f"{v['in']:,}", f"{v['out']:,}", f"{v['cost_usd']:.4f}")
    console.print(t)


@app.command()
def wipe(
    data: bool = typer.Option(False, "--data", help="Also delete every company folder in data/"),
    yes: bool = typer.Option(False, "--yes", help="Skip the confirmation"),
):
    """After the event: delete everything derived from company data.

    Always: work/ (desk database with full emails, Claude answer cache, cost ledger,
    ERP import files, exports, video) and reports/. With --data: data/ too.
    .env (API key, Gmail app password) is left alone: revoke those separately.
    """
    import shutil

    from .ai.llm import ROOT

    targets = [ROOT / "work", ROOT / "reports"] + ([ROOT / "data"] if data else [])
    targets = [t for t in targets if t.exists()]
    if not targets:
        console.print("Nothing to delete.")
        return

    def size(p: Path) -> int:
        return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())

    for t in targets:
        console.print(f"  {t.relative_to(ROOT)}/  ({size(t) / 1e6:.1f} MB)")
    console.print("[yellow]Stop the app and the desk worker first. This cannot be undone.[/]")
    if not (yes or typer.confirm("Delete these folders?")):
        raise typer.Abort()
    for t in targets:
        shutil.rmtree(t)
    console.print("Deleted. Still to do by hand: revoke the Gmail app password, delete the mailbox"
                  " messages, and rotate the API key if it was shared.")


desk = typer.Typer(no_args_is_help=True, help="Live order desk: inbox -> worker -> dashboard")
app.add_typer(desk, name="desk")


@desk.command("run")
def desk_run(interval: float = typer.Option(5.0, help="Seconds between drop-folder checks (the inbox itself is pushed via IMAP IDLE)")):
    """Start the worker (Ctrl+C to stop). Uses the IMAP inbox from .env if set, plus the drop folder."""
    from .desk import worker

    worker.run(interval)


@desk.command("seed")
def desk_seed(orders: int = 30, questions: int = 8):
    """Replay test emails and tickets as today's traffic (cache-only: no paid calls)."""
    from .desk import worker

    n = worker.seed(orders, questions)
    console.print(f"Seeded {n} messages. Open the dashboard: uv run streamlit run app/demo.py")


@desk.command("reset")
def desk_reset(yes: bool = typer.Option(False, "--yes", help="Skip the confirmation")):
    """Empty the desk database (the ERP import files are kept)."""
    from .desk import store

    if yes or typer.confirm(f"Delete {store.DB}?"):
        store.reset()
        console.print("Desk emptied.")


def _sample(tricky: bool):
    from .desk.sample import sample_order

    return sample_order(tricky=tricky)


@desk.command("sample")
def desk_sample(tricky: bool = typer.Option(False, help="Add a line that must go to review")):
    """Print the ready-made demo order."""
    subject, body = _sample(tricky)
    console.print(f"[bold]Subject:[/] {subject}\n\n{body}")


@desk.command("drop")
def desk_drop(tricky: bool = typer.Option(False, help="Add a line that must go to review")):
    """Simulate an incoming email (no account needed): writes it into the drop folder the worker watches."""
    from .desk import mailbox
    from .desk.sample import write_eml

    subject, body = _sample(tricky)
    console.print(f"Dropped {write_eml(mailbox.DROP, subject, body)}")


@desk.command("send-test")
def desk_send_test(tricky: bool = typer.Option(False, help="Add a line that must go to review")):
    """Send the demo order to the desk inbox through SMTP (checks the whole live loop)."""
    from .desk import mailbox

    if not mailbox.imap_configured():
        raise typer.BadParameter("Set DESK_EMAIL and DESK_PASSWORD in .env first")
    subject, body = _sample(tricky)
    mailbox.send(mailbox.address(), subject, body)
    console.print(f"Sent to {mailbox.address()}; the worker picks it up within a few seconds.")


@desk.command("qr")
def desk_qr(tricky: bool = typer.Option(False, help="Add a line that must go to review"),
            out: Path = typer.Option(Path("work/desk_qr.png"), help="PNG to write")):
    """QR code that opens the demo order in the phone's mail app, addressed to the desk inbox."""
    import segno

    from .desk import mailbox
    from .desk.sample import mailto

    to = mailbox.address()
    if not to:
        raise typer.BadParameter("Set DESK_EMAIL in .env first")
    subject, body = _sample(tricky)
    link = mailto(to, subject, body)
    out.parent.mkdir(parents=True, exist_ok=True)
    segno.make(link, error="m").save(out, scale=10, border=2)
    console.print(f"QR code -> {out} ({len(link)} chars)\n{body}")


if __name__ == "__main__":
    app()
