"""CLI: sales-validate ARQUIVO --rules REGRAS.yaml [opções]."""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from rich.console import Console

from . import __version__
from .config import RulesError, load_rules
from .engine import Validator
from .reports import print_console, write_html, write_json, write_xlsx

EXIT_OK, EXIT_FAIL, EXIT_USAGE = 0, 1, 2


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="sales-validate",
        description="Valida arquivos de vendas (CSV/XLSX) com regras declaradas em YAML.",
    )
    p.add_argument("file", help="arquivo .csv ou .xlsx a validar")
    p.add_argument("-r", "--rules", required=True, help="arquivo de regras .yaml")
    p.add_argument("--json", metavar="ARQ", help="grava relatório JSON")
    p.add_argument("--html", metavar="ARQ", help="grava relatório HTML")
    p.add_argument("--xlsx", metavar="ARQ", help="grava cópia XLSX com linhas problemáticas marcadas")
    p.add_argument("-o", "--out-dir", metavar="DIR",
                   help="grava os três relatórios (json/html/xlsx) nesta pasta")
    p.add_argument("--fail-on", choices=["error", "warning", "never"], default="error",
                   help="quando retornar exit code 1 (padrão: error)")
    p.add_argument("--max-console", type=int, default=20,
                   help="máximo de problemas listados no console (padrão: 20)")
    p.add_argument("--today", type=date.fromisoformat,
                   help="data de referência AAAA-MM-DD para a regra 'not_future'")
    p.add_argument("--sheet", help="nome da aba (arquivos XLSX)")
    p.add_argument("-q", "--quiet", action="store_true", help="não imprime o relatório no console")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    console = Console()
    err = Console(stderr=True)

    try:
        ruleset = load_rules(args.rules)
    except RulesError as exc:
        err.print(f"[bold red]Regras inválidas:[/] {exc}")
        return EXIT_USAGE
    if args.sheet:
        ruleset.read.sheet = args.sheet

    path = Path(args.file)
    if not path.exists():
        err.print(f"[bold red]Arquivo não encontrado:[/] {path}")
        return EXIT_USAGE
    try:
        result = Validator(ruleset, today=args.today).validate_file(path)
    except (ValueError, OSError) as exc:
        err.print(f"[bold red]Falha ao ler o arquivo:[/] {exc}")
        return EXIT_USAGE

    if not args.quiet:
        print_console(result, console, max_issues=args.max_console)

    outputs = {"json": args.json, "html": args.html, "xlsx": args.xlsx}
    if args.out_dir:
        out = Path(args.out_dir)
        out.mkdir(parents=True, exist_ok=True)
        for ext in outputs:
            outputs[ext] = outputs[ext] or str(out / f"{path.stem}_validacao.{ext}")
    writers = {"json": write_json, "html": write_html, "xlsx": write_xlsx}
    for ext, target in outputs.items():
        if target:
            writers[ext](result, target)
            if not args.quiet:
                console.print(f"[dim]relatório {ext.upper()} -> {target}[/]")

    if args.fail_on == "never":
        return EXIT_OK
    if result.errors or (args.fail_on == "warning" and result.warnings):
        return EXIT_FAIL
    return EXIT_OK


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
