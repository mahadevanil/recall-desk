"""Command line: recalldesk ingest | quarantine | ask | eval | serve"""
import json
from pathlib import Path

import typer

from . import db
from .answer import ask as answer
from .config import load
from .contracts import Vehicle
from .evaluate import evaluate, gate
from .ingest import ingest as run_ingest
from .ingest import quarantine_summary
from .source import FixtureSource, NhtsaSource, SourceError

app = typer.Typer(no_args_is_help=True, add_completion=False)


@app.command()
def ingest(vehicle: list[str] = typer.Option([], help="MAKE:MODEL:YEAR, repeatable, live NHTSA"),
           fixtures: Path = Path("data/fixtures")) -> None:
    """Load invented fixture data, or real NHTSA data when --vehicle is given."""
    engine = db.connect(load().database_url)
    if vehicle:
        source = NhtsaSource()
        targets = []
        for item in vehicle:
            make, model, year = item.split(":")
            targets.append(Vehicle(make=make, model=model, year=int(year)))
    else:
        source = FixtureSource(fixtures)
        targets = source.all_vehicles()
    failed = False
    for target in targets:
        for kind in ("recall", "complaint"):
            try:
                tally = run_ingest(engine, source, kind, target)
                typer.echo(f"{target.year} {target.make} {target.model} {kind}: {tally}")
            except SourceError as error:
                failed = True
                typer.echo(f"{target.year} {target.make} {target.model} {kind}: {error}", err=True)
    if failed:
        raise typer.Exit(1)


@app.command()
def quarantine() -> None:
    """Count quarantined records by kind and reason, most common first."""
    rows = quarantine_summary(db.connect(load().database_url))
    if not rows:
        typer.echo("quarantine is empty")
        return
    typer.echo(f"{'kind':<10} {'count':>5}  reason")
    for kind, reason, count in rows:
        typer.echo(f"{kind:<10} {count:>5}  {reason}")


@app.command()
def ask(make: str, model: str, year: int, question: str) -> None:
    """Ask one question from the terminal."""
    settings = load()
    engine = db.connect(settings.database_url)
    result = answer(engine, settings, Vehicle(make=make, model=model, year=year), question)
    typer.echo(result.model_dump_json(indent=2))


@app.command("eval")
def eval_command(split: str = "test", golden: Path = Path("evals/golden.jsonl"),
                 thresholds: Path = Path("evals/thresholds.json")) -> None:
    """Score a split. Exits 1 when a threshold is missed, which fails CI."""
    settings = load()
    report = evaluate(db.connect(settings.database_url), settings, golden, split)
    typer.echo(json.dumps(report, indent=2))
    broken = gate(report, json.loads(thresholds.read_text()))
    for line in broken:
        typer.echo(f"GATE FAILED: {line}", err=True)
    if broken:
        raise typer.Exit(1)
    typer.echo("GATE PASSED")


@app.command()
def serve(host: str = "127.0.0.1", port: int = 8000) -> None:
    """Start the API and the web page."""
    import uvicorn
    uvicorn.run("recalldesk.api:create_app", factory=True, host=host, port=port)


if __name__ == "__main__":
    app()
