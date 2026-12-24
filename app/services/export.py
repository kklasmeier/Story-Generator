"""Full-story export builders (Markdown / plain text / PDF). Explicit user action only."""

from __future__ import annotations

import re
from io import BytesIO
from pathlib import Path
from typing import Any

from app.db.story import StoryDB
from app.services import chapters as chapter_svc

_DEJAVU_CANDIDATES = (
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    Path("/usr/share/fonts/TTF/DejaVuSans.ttf"),
    Path("/usr/share/fonts/dejavu/DejaVuSans.ttf"),
)
_DEJAVU_BOLD_CANDIDATES = (
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    Path("/usr/share/fonts/TTF/DejaVuSans-Bold.ttf"),
    Path("/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf"),
)


def _safe_filename(title: str, ext: str) -> str:
    safe = "".join(c if c.isalnum() or c in "-_ " else "" for c in title).strip() or "story"
    return f"{safe.replace(' ', '_')}.{ext.lstrip('.')}"


def manuscript_export_model(db: StoryDB) -> dict[str, Any]:
    canon = db.get_canon()
    title = (canon.get("working_title") or "story").strip() or "story"
    chapters = chapter_svc.manuscript(db)
    return {"title": title, "chapters": chapters}


def build_markdown(db: StoryDB) -> tuple[str, str]:
    doc = manuscript_export_model(db)
    parts = [f"# {doc['title']}", ""]
    for ch in doc["chapters"]:
        heading = f"## Chapter {ch['sort_order']}: {ch.get('title') or 'Untitled'}"
        parts.append(heading)
        parts.append("")
        if ch.get("gap") or not ch.get("prose"):
            parts.append("*(Not drafted)*")
        else:
            parts.append(ch["prose"].rstrip())
        parts.append("")
    body = "\n".join(parts).rstrip() + "\n"
    return body, _safe_filename(doc["title"], "md")


def _plain_prose(text: str) -> str:
    """Light markdown cleanup for .txt / PDF reading."""
    s = text.replace("\r\n", "\n")
    # Links [text](url) → text
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    s = re.sub(r"^#{1,6}\s+", "", s, flags=re.MULTILINE)
    s = re.sub(r"^>\s?", "", s, flags=re.MULTILINE)
    s = s.replace("**", "").replace("__", "").replace("*", "").replace("_", "")
    s = s.replace("`", "")
    return s


def build_plaintext(db: StoryDB) -> tuple[str, str]:
    doc = manuscript_export_model(db)
    parts = [doc["title"], "=" * min(60, max(8, len(doc["title"]))), ""]
    for ch in doc["chapters"]:
        heading = f"Chapter {ch['sort_order']}: {ch.get('title') or 'Untitled'}"
        parts.append(heading)
        parts.append("-" * min(60, max(8, len(heading))))
        parts.append("")
        if ch.get("gap") or not ch.get("prose"):
            parts.append("(Not drafted)")
        else:
            parts.append(_plain_prose(ch["prose"]).rstrip())
        parts.append("")
        parts.append("")
    body = "\n".join(parts).rstrip() + "\n"
    return body, _safe_filename(doc["title"], "txt")


def _find_font(candidates: tuple[Path, ...]) -> Path | None:
    for p in candidates:
        if p.is_file():
            return p
    return None


def build_pdf(db: StoryDB) -> tuple[bytes, str]:
    from fpdf import FPDF

    doc = manuscript_export_model(db)

    regular = _find_font(_DEJAVU_CANDIDATES)
    bold = _find_font(_DEJAVU_BOLD_CANDIDATES)
    unicode_ok = bool(regular)
    body_family = "Story" if unicode_ok else "Helvetica"

    class StoryPDF(FPDF):
        def footer(self) -> None:
            self.set_y(-14)
            self.set_x(self.l_margin)
            self.set_text_color(100, 100, 100)
            self.set_font(body_family, size=9)
            label = f"Page {self.page_no()} of {{nb}}"
            if not unicode_ok:
                label = label.encode("latin-1", errors="replace").decode("latin-1")
            self.cell(self.epw, 8, label, align="C")
            self.set_text_color(0, 0, 0)

    pdf = StoryPDF(orientation="P", unit="mm", format="Letter")
    pdf.alias_nb_pages()
    # Leave room for the centered "Page X of Y" footer.
    pdf.set_auto_page_break(auto=True, margin=20)
    # Left/right doubled vs top (18) for a narrower reading column.
    pdf.set_margins(36, 18, 36)

    if unicode_ok:
        pdf.add_font("Story", fname=str(regular))
        if bold:
            pdf.add_font("Story", style="B", fname=str(bold))
        else:
            pdf.add_font("Story", style="B", fname=str(regular))

    def _safe(s: str) -> str:
        if unicode_ok:
            return s
        return s.encode("latin-1", errors="replace").decode("latin-1")

    pdf.add_page()
    pdf.set_font(body_family, style="B", size=20)
    pdf.multi_cell(0, 10, _safe(doc["title"]))
    pdf.ln(6)

    for ch in doc["chapters"]:
        heading = f"Chapter {ch['sort_order']}: {ch.get('title') or 'Untitled'}"
        pdf.set_font(body_family, style="B", size=14)
        pdf.multi_cell(0, 8, _safe(heading))
        pdf.ln(2)
        pdf.set_font(body_family, size=11)
        if ch.get("gap") or not ch.get("prose"):
            pdf.set_text_color(100, 100, 100)
            pdf.multi_cell(0, 6, "(Not drafted)")
            pdf.set_text_color(0, 0, 0)
        else:
            prose = _plain_prose(ch["prose"]).strip() or "(Empty)"
            # multi_cell needs manageable chunks for very long chapters
            for para in prose.split("\n\n"):
                chunk = para.strip()
                if not chunk:
                    pdf.ln(3)
                    continue
                pdf.multi_cell(0, 6, _safe(chunk.replace("\n", " ")))
                pdf.ln(3)
        pdf.ln(4)

    buf = BytesIO()
    pdf.output(buf)
    return buf.getvalue(), _safe_filename(doc["title"], "pdf")
