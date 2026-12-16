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


if __name__ == "__main__":
    app()
