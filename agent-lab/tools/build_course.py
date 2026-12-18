#!/usr/bin/env python3
"""Convert the practicum DOCX into the shared `aka-gst.course/1` JSON.

The DOCX stays the editable master. Everything the website, the search engines,
and QA Quest read is generated from it, so the practicum is written once and
published three ways.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import unicodedata
import zipfile
from datetime import date
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
SCHEMA = "aka-gst.course/1"
CODE_FONT = "Consolas"

# Heading2 titles inside an experiment, mapped to the fields QA Quest needs.
TASK_FIELDS = {
    "что мы делаем и зачем": "objective",
    "что должно быть готово": "prerequisites",
    "где выполнять": "where",
    "scope": "scope",
    "команды powershell": "commands",
    "команды": "commands",
    "как действовать при запросе разрешения": "permissions",
    "что должно получиться": "expected",
    "типовые ошибки и действия": "pitfalls",
    "артефакты и доказательства": "artifacts",
    "критерий завершения": "done_when",
    "порядок выполнения": "commands",
}

CHECK_ITEM = re.compile(r"^\[\s*[xX]?\s*\]\s*")

LANGUAGE_HINTS = (
    (re.compile(r"^\s*(Get-|Set-|New-|Test-|Write-|Select-|Where-|Invoke-|\$[A-Za-z_])"), "powershell"),
    (re.compile(r"^\s*(git|uv|python3?|pip|curl|ollama|npm|npx|brew|docker|cd|ls|mkdir|export|source|chmod)\b"), "bash"),
    (re.compile(r"^\s*[{\[]"), "json"),
)


def slugify(value: str, fallback: str = "section") -> str:
    normalised = unicodedata.normalize("NFKD", value).casefold()
    translit = normalised.translate(str.maketrans({
        "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh", "з": "z",
        "и": "i", "й": "i", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r",
        "с": "s", "т": "t", "у": "u", "ф": "f", "х": "h", "ц": "c", "ч": "ch", "ш": "sh", "щ": "sch",
        "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
    }))
    slug = re.sub(r"[^a-z0-9]+", "-", translit).strip("-")
    return slug[:60] or fallback


def _style(paragraph: ET.Element) -> str:
    style = paragraph.find(f"{W}pPr/{W}pStyle")
    return style.get(f"{W}val", "") if style is not None else ""


def _is_code_run(run: ET.Element) -> bool:
    fonts = run.find(f"{W}rPr/{W}rFonts")
    return fonts is not None and fonts.get(f"{W}ascii") == CODE_FONT


def _is_bold_run(run: ET.Element) -> bool:
    return run.find(f"{W}rPr/{W}b") is not None


def _run_text(run: ET.Element) -> str:
    parts: list[str] = []
    for node in run:
        if node.tag == f"{W}t":
            parts.append(node.text or "")
        elif node.tag in (f"{W}br", f"{W}cr"):
            parts.append("\n")
        elif node.tag == f"{W}tab":
            parts.append("\t")
    return "".join(parts)


def paragraph_text(paragraph: ET.Element) -> str:
    return "".join(_run_text(run) for run in paragraph.iter(f"{W}r"))


def heading_text(paragraph: ET.Element) -> str:
    """Headings carry manual line breaks; a title must stay one line."""
    return re.sub(r"\s+", " ", paragraph_text(paragraph)).strip()


def paragraph_html(paragraph: ET.Element) -> str:
    """Keep the two inline distinctions the document actually uses."""
    pieces: list[str] = []
    for run in paragraph.iter(f"{W}r"):
        text = html.escape(_run_text(run)).replace("\n", "<br>")
        if not text:
            continue
        if _is_code_run(run):
            text = f"<code>{text}</code>"
        elif _is_bold_run(run):
            text = f"<strong>{text}</strong>"
        pieces.append(text)
    return "".join(pieces).strip()


def detect_language(code: str) -> str:
    for pattern, language in LANGUAGE_HINTS:
        if pattern.search(code):
            return language
    return "text"


def _cell_blocks(cell: ET.Element) -> list[str]:
    return [paragraph_html(p) for p in cell.iter(f"{W}p") if paragraph_text(p).strip()]


def table_block(table: ET.Element) -> dict[str, Any] | None:
    rows = [row for row in table if row.tag == f"{W}tr"]
    if not rows:
        return None
    cells = [[cell for cell in row if cell.tag == f"{W}tc"] for row in rows]
    if len(cells) == 1 and len(cells[0]) == 1:
        # A one-cell table is the document's callout box; it can hold code.
        blocks = parse_blocks(list(cells[0][0]))
        return {"type": "callout", "blocks": blocks} if blocks else None
    grid = [[_cell_blocks(cell) for cell in row] for row in cells]
    head = ["<br>".join(cell) for cell in grid[0]]
    body = [["<br>".join(cell) for cell in row] for row in grid[1:]]
    return {"type": "table", "head": head, "rows": body}


def parse_blocks(elements: list[ET.Element]) -> list[dict[str, Any]]:
    """Fold consecutive code and list paragraphs into single blocks."""
    blocks: list[dict[str, Any]] = []
    code_buffer: list[str] = []
    list_buffer: list[str] = []
    check_buffer: list[str] = []
    list_ordered = False

    def flush_code() -> None:
        nonlocal code_buffer
        if code_buffer:
            text = "\n".join(code_buffer).strip("\n")
            blocks.append({"type": "code", "language": detect_language(text), "text": text})
            code_buffer = []

    def flush_list() -> None:
        nonlocal list_buffer
        if list_buffer:
            blocks.append({"type": "list", "ordered": list_ordered, "items": list_buffer})
            list_buffer = []

    def flush_checks() -> None:
        nonlocal check_buffer
        if check_buffer:
            blocks.append({"type": "checklist", "items": check_buffer})
            check_buffer = []

    for element in elements:
        if element.tag == f"{W}tbl":
            flush_code()
            flush_list()
            flush_checks()
            block = table_block(element)
            if block:
                blocks.append(block)
            continue
        if element.tag != f"{W}p":
            continue
        style = _style(element)
        text = paragraph_text(element)
        if style == "CodeBlock":
            flush_list()
            flush_checks()
            code_buffer.append(text.rstrip())
            continue
        flush_code()
        if not text.strip():
            flush_list()
            flush_checks()
            continue
        # The document writes acceptance criteria as "[ ] ..." paragraphs.
        if CHECK_ITEM.match(text.strip()) and style not in ("ListBullet", "ListNumber"):
            flush_list()
            check_buffer.append(CHECK_ITEM.sub("", paragraph_html(element).lstrip()))
            continue
        flush_checks()
        if style in ("ListBullet", "ListNumber"):
            ordered = style == "ListNumber"
            if list_buffer and ordered != list_ordered:
                flush_list()
            list_ordered = ordered
            list_buffer.append(paragraph_html(element))
            continue
        flush_list()
        if style == "SmallNote":
            blocks.append({"type": "note", "html": paragraph_html(element)})
        else:
            blocks.append({"type": "text", "html": paragraph_html(element)})
    flush_code()
    flush_list()
    flush_checks()
    return blocks


def block_text(block: dict[str, Any]) -> str:
    if block["type"] == "callout":
        return "\n".join(block_text(child) for child in block["blocks"])
    if block["type"] in ("text", "note"):
        return re.sub(r"<[^>]+>", "", block["html"])
    if block["type"] in ("list", "checklist"):
        return " ".join(re.sub(r"<[^>]+>", "", item) for item in block["items"])
    if block["type"] == "code":
        return block["text"]
    return " ".join(block["head"])


def build_sections(elements: list[ET.Element]) -> list[dict[str, Any]]:
    sections: list[dict[str, Any]] = []
    current_title: str | None = None
    current_level = 2
    buffer: list[ET.Element] = []

    def flush() -> None:
        if current_title is None and not buffer:
            return
        blocks = parse_blocks(buffer)
        if not blocks and current_title is None:
            return
        title = current_title or ""
        sections.append(
            {
                "id": slugify(title, f"section-{len(sections) + 1}"),
                "title": title,
                "level": current_level,
                "blocks": blocks,
            }
        )

    levels = {"Heading1": 1, "Heading2": 2, "Heading3": 3}
    for element in elements:
        style = _style(element) if element.tag == f"{W}p" else ""
        if style in levels:
            flush()
            current_title = heading_text(element)
            current_level = levels[style]
            buffer = []
            continue
        buffer.append(element)
    flush()
    return sections


def _flatten(blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    flat: list[dict[str, Any]] = []
    for block in blocks:
        if block["type"] == "callout":
            flat.extend(_flatten(block["blocks"]))
        else:
            flat.append(block)
    return flat


def derive_task(sections: list[dict[str, Any]]) -> dict[str, Any]:
    """Project an experiment onto the fields an interactive lesson needs."""
    task: dict[str, Any] = {}
    snippets: list[dict[str, str]] = []
    for section in sections:
        for block in _flatten(section["blocks"]):
            if block["type"] == "code":
                snippets.append({"section": section["title"], "language": block["language"], "text": block["text"]})
        field = TASK_FIELDS.get(section["title"].strip().casefold())
        if not field:
            continue
        values: list[str] = []
        commands: list[dict[str, str]] = []
        for block in _flatten(section["blocks"]):
            if block["type"] == "code":
                commands.append({"language": block["language"], "text": block["text"]})
            elif block["type"] in ("list", "checklist"):
                values.extend(re.sub(r"<[^>]+>", "", item).strip() for item in block["items"])
            elif block["type"] in ("text", "note"):
                text = block_text(block).strip()
                if text:
                    values.append(text)
            elif block["type"] == "table":
                values.extend(" — ".join(re.sub(r"<[^>]+>", "", cell) for cell in row if cell) for row in block["rows"])
        if field == "commands":
            task.setdefault("commands", []).extend(commands)
            if values:
                task.setdefault("command_notes", []).extend(values)
        elif values:
            task.setdefault(field, []).extend(values)
    if snippets:
        task["snippets"] = snippets
    return task


EXPERIMENT = re.compile(r"^Эксперимент\s+(?P<number>\d+(?:\.\d+)?)")
CONTINUATION = re.compile(r"^Эксперимент\s+[\d.]+\s*:")
APPENDIX = re.compile(r"^Приложение\s+(?P<letter>[A-ZА-Я])")


def build_units(body: ET.Element) -> list[dict[str, Any]]:
    units: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    buffer: list[ET.Element] = []

    def flush() -> None:
        nonlocal buffer
        if current is not None:
            current.setdefault("_elements", []).extend(buffer)
        buffer = []

    def open_unit(unit_id: str, title: str, kind: str, **extra: Any) -> dict[str, Any]:
        nonlocal current
        flush()
        for existing in units:
            if existing["id"] == unit_id:
                current = existing
                return existing
        unit = {"id": unit_id, "title": title, "kind": kind, "_elements": [], **extra}
        units.append(unit)
        current = unit
        return unit

    for element in body:
        if element.tag == f"{W}p" and _style(element) == "Heading1":
            title = heading_text(element)
            experiment = EXPERIMENT.match(title)
            appendix = APPENDIX.match(title)
            if experiment:
                number = experiment.group("number")
                major, _, minor = number.partition(".")
                unit_id = f"experiment-{int(major):02d}" + (f"-{minor}" if minor else "")
                unit = open_unit(unit_id, title, "experiment", number=number)
                if not CONTINUATION.match(title):
                    unit["title"] = title
                continue
            if appendix:
                open_unit("appendix", "Приложения", "appendix")
                buffer.append(element)
                continue
            if title.startswith("Часть I."):
                open_unit("setup", title, "guide")
                continue
            if title.startswith("Часть II."):
                open_unit("method", "Метод и правила работы", "guide")
                continue
            if current is None or current["id"] not in ("method", "appendix"):
                open_unit(slugify(title, f"unit-{len(units) + 1}"), title, "guide")
                continue
            buffer.append(element)
            continue
        if current is None:
            continue
        buffer.append(element)
    flush()

    for index, unit in enumerate(units, start=1):
        elements = unit.pop("_elements")
        unit["order"] = index
        unit["sections"] = build_sections(elements)
        summary = next(
            (
                block_text(block)
                for section in unit["sections"]
                for block in _flatten(section["blocks"])
                if block["type"] == "text"
            ),
            "",
        )
        unit["summary"] = summary[:280]
        unit["words"] = sum(len(block_text(block).split()) for section in unit["sections"] for block in section["blocks"])
        unit["estimate_minutes"] = max(3, round(unit["words"] / 140))
        if unit["kind"] == "experiment":
            unit["task"] = derive_task(unit["sections"])
    return units


def build_course(
    document: Path,
    *,
    course_id: str,
    stage: int,
    repository: str,
    source_files: list[dict[str, str]],
    generated_at: str,
) -> dict[str, Any]:
    archive = zipfile.ZipFile(document)
    root = ET.fromstring(archive.read("word/document.xml"))
    body = root.find(f"{W}body")
    if body is None:  # pragma: no cover - malformed document
        raise SystemExit(f"{document} has no document body")
    title = ""
    subtitle = ""
    for paragraph in body.iter(f"{W}p"):
        style = _style(paragraph)
        if style == "Title" and not title:
            title = heading_text(paragraph)
        elif style == "Subtitle" and not subtitle:
            subtitle = heading_text(paragraph)
    units = build_units(body)
    return {
        "schema": SCHEMA,
        "id": course_id,
        "stage": stage,
        "language": "ru",
        "title": title or document.stem,
        "subtitle": subtitle,
        "generated_at": generated_at,
        "source": {"repository": repository, "document": str(document), "downloads": source_files},
        "units": units,
        "totals": {
            "units": len(units),
            "experiments": sum(1 for unit in units if unit["kind"] == "experiment"),
            "words": sum(unit["words"] for unit in units),
            "estimate_minutes": sum(unit["estimate_minutes"] for unit in units),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build course JSON from the practicum DOCX")
    parser.add_argument("document", type=Path)
    parser.add_argument("--id", default="qa-local-agent")
    parser.add_argument("--stage", type=int, default=2)
    parser.add_argument("--repository", default="https://github.com/aka-gst/agent-lab")
    parser.add_argument(
        "--download",
        action="append",
        default=[],
        metavar="LABEL=URL",
        help="Downloadable original, for example PDF=https://example.test/practicum.pdf",
    )
    parser.add_argument(
        "--generated-at",
        default=date.today().isoformat(),
        help="Date shown as the last update; pass the source commit date to keep builds reproducible",
    )
    parser.add_argument("--output", type=Path, default=Path("course/qa-local-agent.json"))
    args = parser.parse_args()
    downloads = []
    for item in args.download:
        label, separator, url = item.partition("=")
        if not separator:
            parser.error(f"--download expects LABEL=URL, got {item!r}")
        downloads.append({"label": label, "url": url})
    course = build_course(
        args.document,
        course_id=args.id,
        stage=args.stage,
        repository=args.repository,
        source_files=downloads,
        generated_at=args.generated_at,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(course, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(course["totals"], ensure_ascii=False))
    for unit in course["units"]:
        print(f"  {unit['order']:>2}. {unit['id']:<16} {unit['kind']:<10} {unit['words']:>5} слов  {unit['title'][:60]}")


if __name__ == "__main__":
    main()
