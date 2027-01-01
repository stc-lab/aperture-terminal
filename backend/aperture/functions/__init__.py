"""Built-in terminal functions. Importing a module registers its functions."""

from importlib import import_module

MODULES = ("markets", "security", "company", "crypto", "rates", "macro", "news", "sentiment", "quant", "ml", "portfolio", "research", "system")


def load_all() -> None:
    for name in MODULES:
        import_module(f"{__name__}.{name}")
