"""Load and check the semantic layer definition."""

from dataclasses import dataclass
from pathlib import Path

import yaml

from .paths import SEMANTIC_FILE


@dataclass(frozen=True)
class Metric:
    name: str
    label: str
    description: str
    expression: str
    format: str
    synonyms: tuple


@dataclass(frozen=True)
class Dimension:
    name: str
    label: str
    column: str
    description: str
    synonyms: tuple


@dataclass(frozen=True)
class Filter:
    name: str
    column: str
    values: tuple


@dataclass(frozen=True)
class SemanticLayer:
    source_table: str
    metrics: dict
    dimensions: dict
    filters: dict


def load_semantic(path: Path = SEMANTIC_FILE) -> SemanticLayer:
    raw = yaml.safe_load(Path(path).read_text())
    metrics = {
        name: Metric(
            name=name,
            label=spec["label"],
            description=spec["description"],
            expression=" ".join(spec["expression"].split()),
            format=spec["format"],
            synonyms=tuple(spec.get("synonyms", [])),
        )
        for name, spec in raw["metrics"].items()
    }
    dimensions = {
        name: Dimension(
            name=name,
            label=spec["label"],
            column=spec["column"],
            description=spec["description"],
            synonyms=tuple(spec.get("synonyms", [])),
        )
        for name, spec in raw["dimensions"].items()
    }
    filters = {
        name: Filter(name=name, column=spec["column"], values=tuple(spec["values"]))
        for name, spec in raw["filters"].items()
    }
    if not metrics or not dimensions:
        raise ValueError("Semantic layer needs at least one metric and dimension.")
    return SemanticLayer(
        source_table=raw["source_table"],
        metrics=metrics,
        dimensions=dimensions,
        filters=filters,
    )
