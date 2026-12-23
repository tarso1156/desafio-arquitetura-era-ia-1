"""Measure module coupling and plot the Main Sequence for a Helpdesk checkout."""

import argparse
import ast
import csv
import re
import tokenize
from collections import Counter, defaultdict
from dataclasses import dataclass
from importlib.util import resolve_name
from io import StringIO
from pathlib import Path
from textwrap import fill


RESULTS = Path(__file__).resolve().parent / "results"
ABSTRACT_BASES = {"abc.ABC", "typing.Protocol"}


@dataclass(frozen=True)
class ComponentMetrics:
    component: str
    ca: int
    ce: int
    i: float
    a: float

    @property
    def d(self) -> float:
        return abs(self.a + self.i - 1)


def read_modules(source: Path) -> dict[str, ast.Module]:
    modules = {}
    for path in sorted(source.rglob("*.py")):
        if path.name == "__init__.py":
            continue
        parts = path.relative_to(source).with_suffix("").parts
        with tokenize.open(path) as file:
            modules[".".join((source.name, *parts))] = ast.parse(
                file.read(), filename=str(path)
            )
    if not modules:
        raise ValueError(f"Nenhum módulo Python encontrado em {source}")
    return modules


def dependencies(name: str, tree: ast.Module, components: set[str]) -> set[str]:
    imported = set()
    package = name.rpartition(".")[0]
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            try:
                module = resolve_name("." * node.level + (node.module or ""), package)
            except ImportError:
                continue
            if module in components:
                imported.add(module)
            else:
                imported.update(f"{module}.{alias.name}" for alias in node.names)
    return (imported & components) - {name}


def abstractness(tree: ast.Module) -> float:
    aliases = {}
    classes = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            classes.append(node)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in {"abc", "typing"}:
                    aliases[alias.asname or alias.name] = alias.name
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            for alias in node.names:
                qualified = f"{node.module}.{alias.name}"
                if qualified in ABSTRACT_BASES:
                    aliases[alias.asname or alias.name] = qualified

    def is_abstract_base(base: ast.expr) -> bool:
        if isinstance(base, ast.Subscript):
            base = base.value
        if isinstance(base, ast.Name):
            return aliases.get(base.id) in ABSTRACT_BASES
        if isinstance(base, ast.Attribute) and isinstance(base.value, ast.Name):
            return f"{aliases.get(base.value.id)}.{base.attr}" in ABSTRACT_BASES
        return False

    abstract = sum(any(is_abstract_base(base) for base in cls.bases) for cls in classes)
    return abstract / len(classes) if classes else 0.0


def measure(source: Path) -> list[ComponentMetrics]:
    modules = read_modules(source)
    components = set(modules)
    outgoing = {
        name: dependencies(name, tree, components) for name, tree in modules.items()
    }
    incoming = Counter(target for targets in outgoing.values() for target in targets)
    result = []
    for name, tree in sorted(modules.items()):
        ca, ce = incoming[name], len(outgoing[name])
        result.append(
            ComponentMetrics(
                component=name.split(".", 1)[1],
                ca=ca,
                ce=ce,
                i=ce / (ca + ce) if ca + ce else 0.0,
                a=abstractness(tree),
            )
        )
    return result


def write_csv(path: Path, rows: list[ComponentMetrics]) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["component", "ca", "ce", "i", "a", "d"])
        for row in rows:
            writer.writerow(
                [row.component, row.ca, row.ce, f"{row.i:.2f}", f"{row.a:.2f}", f"{row.d:.2f}"]
            )


def write_plot(path: Path, rows: list[ComponentMetrics]) -> None:
    from matplotlib import rc_context
    from matplotlib.figure import Figure

    groups = defaultdict(list)
    for row in rows:
        groups[row.i, row.a].append(row.component)

    with rc_context({"svg.hashsalt": "helpdesk-metrics", "svg.fonttype": "none"}):
        figure = Figure(figsize=(7.4, 5.4), facecolor="white")
        axis = figure.subplots()
        axis.set_title(f"Acoplamento por componente · {path.stem}", loc="left", pad=16)
        axis.set_xlabel("Instabilidade (I)")
        axis.set_ylabel("Abstração (A)")
        ticks = [0, 0.25, 0.5, 0.75, 1]
        axis.set_xticks(ticks)
        axis.set_yticks(ticks)
        axis.set(xlim=(-0.05, 1.05), ylim=(-0.05, 1.05), aspect="equal")
        axis.grid(color="#e4e9ef")
        axis.set_axisbelow(True)
        axis.plot([0, 1], [1, 0], "--", color="#64748b", label="Main Sequence (A + I = 1)")
        for (i, a), names in sorted(groups.items()):
            label = fill(", ".join(names), width=36, break_on_hyphens=False)
            axis.scatter(i, a, s=72, edgecolors="white", zorder=3, label=label)
        axis.legend(loc="upper left", bbox_to_anchor=(1.04, 1), frameon=False)
        svg = StringIO()
        figure.savefig(svg, format="svg", bbox_inches="tight", metadata={"Date": None})
        lines = (line.rstrip() for line in svg.getvalue().splitlines())
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Diretório app/helpdesk do checkout")
    parser.add_argument("name", help="Nome da medição, como v1-coupled")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", args.name):
        parser.error("name deve ser um nome de arquivo sem diretórios")
    if not args.source.is_dir():
        parser.error(f"Diretório não encontrado: {args.source}")
    try:
        rows = measure(args.source.resolve())
    except (OSError, SyntaxError, ValueError) as error:
        parser.error(str(error))

    RESULTS.mkdir(parents=True, exist_ok=True)
    write_csv(RESULTS / f"{args.name}.csv", rows)
    write_plot(RESULTS / f"{args.name}.svg", rows)


if __name__ == "__main__":
    main()
