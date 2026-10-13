"""Entry point for the frozen build.

PyInstaller runs its entry script as ``__main__`` with no package context, so
``ledgeriq/__main__.py`` and its relative imports cannot serve as one. This
module is an ordinary top-level script that reaches the package by absolute
name, which works both frozen and from source.
"""

from ledgeriq.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
