# Copyright 2026 SynapGarden
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""Render a run REPORT.md to PDF. Paths are arguments, so this works on any OS."""

from __future__ import annotations

import argparse
import re
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def inline(text: str) -> str:
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"`(.+?)`", r'<font face="Courier">\1</font>', text)
    return text


def build_pdf(report_path: Path, pdf_path: Path) -> None:
    src = report_path.read_text(encoding="utf-8").splitlines()
    styles = getSampleStyleSheet()
    body = ParagraphStyle("b", parent=styles["BodyText"], fontSize=9, leading=12)
    cell = ParagraphStyle("c", parent=body, fontSize=7, leading=9)
    hdr = ParagraphStyle("h", parent=cell, fontName="Helvetica-Bold")
    headings = {
        1: ParagraphStyle("h1", parent=styles["Heading1"], fontSize=16),
        2: ParagraphStyle("h2", parent=styles["Heading2"], fontSize=12),
        3: ParagraphStyle("h3", parent=styles["Heading3"], fontSize=10),
    }
    flow = []
    i = 0
    width = 7.5 * inch
    while i < len(src):
        line = src[i]
        if line.startswith("|"):
            rows = []
            while i < len(src) and src[i].startswith("|"):
                cells = [c.strip() for c in src[i].strip().strip("|").split("|")]
                if not set("".join(cells)) <= set("-: "):
                    rows.append(cells)
                i += 1
            if rows:
                n = max(len(r) for r in rows)
                data = [
                    [Paragraph(inline(c), hdr if ri == 0 else cell) for c in r + [""] * (n - len(r))]
                    for ri, r in enumerate(rows)
                ]
                table = Table(data, colWidths=[width / n] * n, repeatRows=1)
                table.setStyle(
                    TableStyle(
                        [
                            ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8eef7")),
                            ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ]
                    )
                )
                flow += [table, Spacer(1, 10)]
            continue
        if line.startswith("#"):
            level = len(line) - len(line.lstrip("#"))
            flow.append(Paragraph(inline(line.lstrip("# ")), headings.get(min(level, 3))))
        elif line.strip() and line.strip() != "---":
            flow += [Paragraph(inline(line.strip()), body), Spacer(1, 4)]
        i += 1

    def foot(canvas, doc):
        canvas.setFont("Helvetica-Oblique", 7)
        canvas.setFillColor(colors.grey)
        canvas.drawString(0.5 * inch, 0.35 * inch, "Research output only. Not medical advice. Model scores are hypotheses, not clinical proof.")
        canvas.drawRightString(8.0 * inch, 0.35 * inch, f"page {canvas.getPageNumber()}")

    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    SimpleDocTemplate(
        str(pdf_path),
        pagesize=letter,
        leftMargin=0.5 * inch,
        rightMargin=0.5 * inch,
        topMargin=0.5 * inch,
        bottomMargin=0.55 * inch,
        title=report_path.stem,
    ).build(flow, onFirstPage=foot, onLaterPages=foot)


def main() -> int:
    parser = argparse.ArgumentParser(description="Render REPORT.md to PDF.")
    parser.add_argument("--run", required=True, help="Run folder containing REPORT.md")
    parser.add_argument("--out", help="Output PDF path. Default: <run>/REPORT.pdf")
    args = parser.parse_args()
    run_dir = Path(args.run)
    report = run_dir / "REPORT.md"
    if not report.is_file():
        raise SystemExit(f"REPORT.md not found in {run_dir}")
    out = Path(args.out) if args.out else run_dir / "REPORT.pdf"
    build_pdf(report, out)
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
