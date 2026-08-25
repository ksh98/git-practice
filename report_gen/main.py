"""Application entry point.

Starts the QApplication, applies a Korean-capable font, and shows the main
window.  The app is designed to launch even when LM Studio is not running and
no input files are selected (connection is only tested on demand).

Run with::

    python -m report_gen.main
"""

from __future__ import annotations

import sys


def main() -> int:
    """Launch the GUI application; return the Qt exit code."""
    from PySide6.QtWidgets import QApplication

    from report_gen.gui.fonts import apply_korean_font
    from report_gen.gui.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("로컬 LLM 보고서 생성기")
    apply_korean_font(app)

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
