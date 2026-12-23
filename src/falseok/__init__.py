"""falseok: catch the 200 OK that isn't."""
__version__ = "1.0.0"

from .batch import check_pages  # noqa: E402
from .data import DataReport, check_rows, compare, load_rows  # noqa: E402
from .page import VERDICTS, PageResult, check_page, decode_html, load_signatures  # noqa: E402

# Loaded on first use, so `import falseok` stays as fast as before: name -> module that holds it.
_LAZY = {
    "SiteMemory": "memory", "check_pages_with_memory": "memory",
    "check_api": "api", "check_answer": "answer",
    "compare_rendered": "render",
    "build_report": "report", "write_report": "report", "summary": "report", "badge_svg": "report",
    "badge_markdown": "report",
    "check_response": "adapters", "check_api_response": "adapters",
    "RunStats": "run",
}


def __getattr__(name):
    """Import the module behind one of the names above the first time it is asked for."""
    if name in _LAZY:
        from importlib import import_module
        value = getattr(import_module(f".{_LAZY[name]}", __name__), name)
        globals()[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__():
    """The module's names, the not yet loaded ones included."""
    return sorted(set(globals()) | set(_LAZY))


__all__ = ["check_page", "check_pages", "decode_html", "VERDICTS", "load_signatures", "PageResult", "compare", "check_rows", "load_rows", "DataReport",
           "SiteMemory", "check_pages_with_memory", "check_answer", "check_api", "check_api_response", "build_report", "write_report",
           "summary", "badge_svg", "badge_markdown", "check_response", "RunStats"]
