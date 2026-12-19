"""hackkit command line.

    hackkit profile data          # Markdown profile -> reports/
    hackkit scan data             # AI opportunity leads -> reports/
    hackkit sql data "SELECT ..."  # ad-hoc SQL over every table
    hackkit export data            # typed parquet + DuckDB file in work/

    hackkit ai ask "Which customers owe us the most?"
    hackkit ai usage                                  # $ spent vs budget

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

    Always: work/ (Claude answer cache, cost ledger, exports) and reports/. With --data: data/ too.
    .env (API key) is left alone: revoke it separately.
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
    console.print("[yellow]Stop the app first. This cannot be undone.[/]")
    if not (yes or typer.confirm("Delete these folders?")):
        raise typer.Abort()
    for t in targets:
        shutil.rmtree(t)
    console.print("Deleted. Rotate the API key by hand if it was shared.")


if __name__ == "__main__":
    app()
