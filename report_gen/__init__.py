"""Local-LLM annual report generator.

A PySide6 desktop application that turns last year's presentation + report and
this year's presentation into a this-year report draft (.md -> .docx) using a
locally served LLM (LM Studio, OpenAI-compatible API).

The package is split into a Qt-free ``pipeline`` / ``utils`` core (fully unit
tested with a mock LLM) and a ``gui`` layer built on PySide6.
"""

__version__ = "1.0.0"
