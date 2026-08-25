"""Render GUI screenshots headlessly (offscreen) for documentation.

Populates the main window with realistic sample state (a designed TOC, a section
list with statuses and verification results, progress logs) and grabs three
screens:

* ``screenshot_main.png``      -- main window, Step 1
* ``screenshot_toc.png``       -- Step 4 TOC editor
* ``screenshot_sections.png``  -- Step 5 section list

Usage (no display needed)::

    QT_QPA_PLATFORM=offscreen python -m report_gen.docs.capture_screenshots

On a machine with a real display these same screens can be captured live; the
offscreen renderer produces identical pixel output for documentation.
"""

from __future__ import annotations

from pathlib import Path

_SAMPLE_TOC = {
    "toc": [
        {
            "id": "S1",
            "title": "서론",
            "status": "carryover",
            "children": [
                {
                    "id": "S1.1",
                    "title": "시장 규모",
                    "source_this_year_slides": ["SL-2", "SL-3"],
                    "last_year_reference": "S1.1",
                    "status": "modified",
                    "note": "올해 수치 갱신",
                },
                {
                    "id": "S1.2",
                    "title": "경쟁 환경",
                    "source_this_year_slides": ["SL-4"],
                    "last_year_reference": "S1.2",
                    "status": "carryover",
                    "note": "",
                },
            ],
        },
        {
            "id": "S2",
            "title": "제품 전략",
            "status": "new",
            "children": [
                {
                    "id": "S2.1",
                    "title": "신규 로드맵",
                    "source_this_year_slides": ["SL-6", "SL-7"],
                    "last_year_reference": "",
                    "status": "new",
                    "note": "올해 신규 섹션",
                }
            ],
        },
    ]
}


def _populate(window) -> None:
    """Fill the window with representative sample state for screenshots."""
    from report_gen.pipeline.mapping import flatten_toc

    # Step 1 log.
    p1 = window.panels[1]
    p1.set_status("done")
    for line in [
        "Step 1: 입력 파일 파싱 시작",
        "작년 PPT 12슬라이드, 올해 PPT 14슬라이드 파싱",
        "작년 보고서 8페이지 파싱",
        "[완료] Step 1",
    ]:
        p1.append_log(line)

    # Step 4 TOC editor.
    window.toc_editor.load_toc(_SAMPLE_TOC)
    window.panels[4].set_status("done")
    window.panels[4].append_log("Step 4 완료 (사용자 검토·확정 필요)")

    # Step 5 section list with mixed statuses.
    leaves = flatten_toc(_SAMPLE_TOC)
    window.section_list.set_sections(leaves)
    window.verify_list.set_sections(leaves)
    statuses = {"S1.1": "done", "S1.2": "done", "S2.1": "running"}
    for sid, st in statuses.items():
        window.section_list.set_status(sid, st)
    window.verify_list.set_status("S1.1", "done")
    window.verify_list.set_status("S1.2", "done")
    window.verify_list.set_verify("S1.1", 0)
    window.verify_list.set_verify("S1.2", 2)
    window.panels[5].set_status("running")
    window.panels[5].append_log("[2/3] S2.1 '신규 로드맵' 생성 중...")


def main() -> None:
    """Render and save the three screenshots into this docs directory."""
    from PySide6.QtWidgets import QApplication

    from report_gen.gui.fonts import apply_korean_font
    from report_gen.gui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    apply_korean_font(app)
    window = MainWindow()
    window.resize(1200, 800)
    _populate(window)
    window.show()
    app.processEvents()

    out_dir = Path(__file__).resolve().parent
    shots = {1: "screenshot_main.png", 4: "screenshot_toc.png", 5: "screenshot_sections.png"}
    for step, name in shots.items():
        window.tabs.setCurrentIndex(step - 1)
        app.processEvents()
        window.grab().save(str(out_dir / name))
        print(f"saved {name}")


if __name__ == "__main__":
    main()
