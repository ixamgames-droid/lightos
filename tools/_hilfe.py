"""TOOL-31: ``--help`` fuer Werkzeuge ohne eigene Schalter — zeigt Hilfe, statt loszulaufen.

Solche Skripte lasen ihre Kommandozeile nicht: ``--help`` oder ein Tippfehler
startete den vollen Lauf und schrieb Dateien ins Repo. Aufruf ganz oben, vor
den teuren Importen (Qt, src), weil schon die ein Fenster oeffnen koennen::

    from _hilfe import nur_hilfe
    if __name__ == "__main__":
        nur_hilfe(__doc__)
"""
from __future__ import annotations

import argparse


def nur_hilfe(beschreibung: str | None, argv: list[str] | None = None) -> None:
    """Endet bei ``-h``/``--help`` (Exit 0) und bei jedem Argument (Exit 2)."""
    argparse.ArgumentParser(description=beschreibung,
                            formatter_class=argparse.RawDescriptionHelpFormatter).parse_args(argv)
