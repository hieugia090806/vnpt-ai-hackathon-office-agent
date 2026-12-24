"""Prompt texts, one Markdown file each, read relative to this folder."""
from functools import cache
from pathlib import Path


@cache
def load(name: str) -> str:
    return (Path(__file__).parent / f"{name}.md").read_text(encoding="utf-8").strip()
