"""fortunex-docintel: the document intelligence engine of the ERP Automation Hub, as a package.

Framework-free (no Django, no ERP imports; an import-linter contract enforces it) so that the Hub,
which still serves Mozart, and Fortunex ERP run the same readers: a buyer layout fixed once is fixed
in both (AI-native architecture §2.2, decision A7).

Public API::

    from fortunex.docintel import SourceDocument, recognise, read

    source = SourceDocument(name="PO 4501.rtf", kind="RTF", pages=(text,))
    found = recognise(source)            # Recognition | None: reader, document type, buyer format
    output = read(source, found.reader)  # ReaderOutput: BuyerOrder records with their checks
"""

from fortunex.docintel.model import BuyerOrder, Check, OrderLine, ReaderOutput, Severity
from fortunex.docintel.recognition import Recognition, read, recognise
from fortunex.docintel.source import Grid, SourceDocument

__all__ = [
    "BuyerOrder",
    "Check",
    "Grid",
    "OrderLine",
    "ReaderOutput",
    "Recognition",
    "Severity",
    "SourceDocument",
    "read",
    "recognise",
]
