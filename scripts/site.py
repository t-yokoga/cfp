"""Assemble both dashboards for GitHub Pages or a local HTTP server."""
import argparse
from pathlib import Path
from shutil import copy2, copytree

from .config import ROOT

PUBLIC_FILES = ("watchlist.json", "overrides.json", "conferences.json", "status.json", "calendar.ics")


def assemble(output, root=ROOT):
    copytree(root / "web", output, dirs_exist_ok=True)
    for dataset in ("", "domestic"):
        source = root / "data" / dataset
        target = output / dataset / "data"
        target.mkdir(parents=True, exist_ok=True)
        for name in PUBLIC_FILES:
            copy2(source / name, target / name)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path, nargs="?", default=Path("_site"))
    assemble(parser.parse_args().output)


if __name__ == "__main__":
    main()
