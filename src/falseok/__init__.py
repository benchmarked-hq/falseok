"""falseok: catch the 200 OK that isn't."""
__version__ = "0.3.0"

from .batch import check_pages  # noqa: E402
from .data import DataReport, check_rows, compare, load_rows  # noqa: E402
from .page import VERDICTS, PageResult, check_page, decode_html, load_signatures  # noqa: E402

__all__ = ["check_page", "check_pages", "decode_html", "VERDICTS", "load_signatures", "PageResult", "compare", "check_rows", "load_rows", "DataReport"]
