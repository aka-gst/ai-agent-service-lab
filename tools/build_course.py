#!/usr/bin/env python3
"""Build the shared `aka-gst.course/1` JSON from the Markdown labs.

The Markdown files stay the working source. The generated JSON is what the
website renders and what QA Quest imports, so a lab is written once.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import unicodedata
from datetime import date
from pathlib import Path
from typing import Any

SCHEMA = "aka-gst.course/1"

INLINE_CODE = re.compile(r"`([^`]+)`")
BOLD = re.compile(r"\*\*([^*]+)\*\*")
LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
BULLET = re.compile(r"^[-*]\s+(.*)$")
ORDERED = re.compile(r"^\d+[.)]\s+(.*)$")
CHECK_ITEM = re.compile(r"^\[\s*[xX]?\s*\]\s*")
BADGE = re.compile(r"^\[!\[")
HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
TABLE_DIVIDER = re.compile(r"^\|[\s:|-]+\|$")

TASK_FIELDS = {
    "цель": "objective",
    "задачи": "scope",
    "критерии завершения": "done_when",
    "запуск": "commands",
    "как запустить": "commands",
    "проверка": "commands",
    "метрики": "metrics",
    "результат выполнения": "artifacts",
    "следующий шаг": "next",
    "что эти тесты не доказывают": "limits",
    "ограничения": "limits",
    "наблюдения и ограничения": "limits",
}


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


def inline(text: str) -> str:
    """Escape, then restore the three inline forms the labs actually use."""
    escaped = html.escape(text)
    escaped = INLINE_CODE.sub(lambda match: f"<code>{match.group(1)}</code>", escaped)
    escaped = BOLD.sub(lambda match: f"<strong>{match.group(1)}</strong>", escaped)
    escaped = LINK.sub(_link, escaped)
    escaped = re.sub(r"&lt;(https?://[^\s&]+)&gt;", r'<a href="\1">\1</a>', escaped)
    return escaped


def _link(match: re.Match[str]) -> str:
    label, target = match.group(1), match.group(2)
    if target.endswith(".md"):  # Cross-file links have no counterpart on the web.
        return label
    return f'<a href="{target}">{label}</a>'


def parse_markdown(text: str) -> list[dict[str, Any]]:
    """Return a flat stream of heading and content blocks."""
    blocks: list[dict[str, Any]] = []
    lines = text.splitlines()
    index = 0
    while index < len(lines):
        line = lines[index]
        stripped = line.strip()
        if not stripped or BADGE.match(stripped):
            index += 1
            continue
        heading = HEADING.match(stripped)
        if heading:
            blocks.append({"type": "heading", "level": len(heading.group(1)), "text": heading.group(2).strip()})
            index += 1
            continue
        if stripped.startswith("```"):
            language = stripped[3:].strip() or "text"
            body: list[str] = []
            index += 1
            while index < len(lines) and not lines[index].strip().startswith("```"):
                body.append(lines[index])
                index += 1
            index += 1
            blocks.append({"type": "code", "language": language, "text": "\n".join(body).rstrip()})
            continue
        if stripped.startswith("|"):
            rows: list[list[str]] = []
            while index < len(lines) and lines[index].strip().startswith("|"):
                row = lines[index].strip()
                if not TABLE_DIVIDER.match(row):
                    rows.append([inline(cell.strip()) for cell in row.strip("|").split("|")])
                index += 1
            if rows:
                blocks.append({"type": "table", "head": rows[0], "rows": rows[1:]})
            continue
        if stripped.startswith(">"):
            quote: list[str] = []
            while index < len(lines) and lines[index].strip().startswith(">"):
                quote.append(lines[index].strip().lstrip(">").strip())
                index += 1
            blocks.append({"type": "note", "html": inline(" ".join(quote))})
            continue
        if BULLET.match(stripped) or ORDERED.match(stripped):
            ordered = ORDERED.match(stripped) is not None
            items: list[str] = []
            while index < len(lines):
                candidate = lines[index].strip()
                match = ORDERED.match(candidate) if ordered else BULLET.match(candidate)
                if match:
                    items.append(match.group(1).strip())
                    index += 1
                    continue
                if candidate and lines[index].startswith(("  ", "\t")) and items:
                    items[-1] += " " + candidate
                    index += 1
                    continue
                break
            if items and all(CHECK_ITEM.match(item) for item in items):
                blocks.append({"type": "checklist", "items": [inline(CHECK_ITEM.sub("", item)) for item in items]})
            else:
                blocks.append({"type": "list", "ordered": ordered, "items": [inline(item) for item in items]})
            continue
        paragraph: list[str] = []
        while index < len(lines) and lines[index].strip() and not HEADING.match(lines[index].strip()):
            candidate = lines[index].strip()
            if candidate.startswith(("```", "|", ">")) or BULLET.match(candidate) or ORDERED.match(candidate):
                break
            paragraph.append(candidate)
            index += 1
        joined = " ".join(paragraph).strip()
        if joined:
            blocks.append({"type": "text", "html": inline(joined)})
    return blocks


def block_text(block: dict[str, Any]) -> str:
    if block["type"] in ("text", "note"):
        return re.sub(r"<[^>]+>", "", block["html"])
    if block["type"] in ("list", "checklist"):
        return " ".join(re.sub(r"<[^>]+>", "", item) for item in block["items"])
    if block["type"] == "code":
        return block["text"]
    if block["type"] == "table":
        return " ".join(re.sub(r"<[^>]+>", "", cell) for cell in block["head"])
    return ""


def to_sections(blocks: list[dict[str, Any]], *, lead: str = "") -> tuple[str, list[dict[str, Any]]]:
    """Split a block stream on headings; the first level-1 heading is the title."""
    title = ""
    sections: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    if lead:
        current = {"id": slugify(lead), "title": lead, "level": 1, "blocks": []}
        sections.append(current)
    for block in blocks:
        if block["type"] == "heading":
            if block["level"] == 1 and not title and not lead:
                title = block["text"]
                continue
            current = {
                "id": slugify(block["text"], f"section-{len(sections) + 1}"),
                "title": block["text"],
                "level": max(1, min(block["level"] - 1, 3)),
                "blocks": [],
            }
            sections.append(current)
            continue
        if current is None:
            current = {"id": "intro", "title": "", "level": 1, "blocks": []}
            sections.append(current)
        current["blocks"].append(block)
    return title, [section for section in sections if section["blocks"] or section["title"]]


def derive_task(sections: list[dict[str, Any]]) -> dict[str, Any]:
    task: dict[str, Any] = {}
    snippets: list[dict[str, str]] = []
    for section in sections:
        for block in section["blocks"]:
            if block["type"] == "code":
                snippets.append({"section": section["title"], "language": block["language"], "text": block["text"]})
        field = TASK_FIELDS.get(section["title"].strip().casefold())
        if not field:
            continue
        values: list[str] = []
        commands: list[dict[str, str]] = []
        for block in section["blocks"]:
            if block["type"] == "code":
                commands.append({"language": block["language"], "text": block["text"]})
            elif block["type"] in ("list", "checklist"):
                values.extend(re.sub(r"<[^>]+>", "", item).strip() for item in block["items"])
            elif block["type"] in ("text", "note"):
                text = block_text(block).strip()
                if text:
                    values.append(text)
        if field == "commands":
            task.setdefault("commands", []).extend(commands)
            if values:
                task.setdefault("command_notes", []).extend(values)
        elif values:
            task.setdefault(field, []).extend(values)
    if snippets:
        task["snippets"] = snippets
    return task


def read(path: Path, *, rewrite: tuple[tuple[str, str], ...] = ()) -> list[dict[str, Any]]:
    text = path.read_text(encoding="utf-8")
    for source, replacement in rewrite:
        text = text.replace(source, replacement)
    return parse_markdown(text)


def build_units(root: Path, *, rewrite: tuple[tuple[str, str], ...]) -> list[dict[str, Any]]:
    units: list[dict[str, Any]] = []

    def add(unit_id: str, kind: str, blocks: list[dict[str, Any]], *, title: str = "", lead: str = "", number: str = "") -> None:
        parsed_title, sections = to_sections(blocks, lead=lead)
        unit: dict[str, Any] = {
            "id": unit_id,
            "kind": kind,
            "title": title or parsed_title or unit_id,
            "sections": sections,
        }
        if number:
            unit["number"] = number
        units.append(unit)

    add("overview", "guide", read(root / "README.md", rewrite=rewrite), title="О практикуме")
    add("roadmap", "guide", read(root / "ROADMAP.md"), title="Маршрут обучения")

    for directory in sorted(path for path in (root / "labs").iterdir() if path.is_dir()):
        number = directory.name.split("-", 1)[0]
        blocks = read(directory / "README.md")
        results = directory / "RESULTS.md"
        if results.is_file():
            blocks.append({"type": "heading", "level": 2, "text": "Результаты выполнения"})
            blocks.extend(block for block in read(results) if block["type"] != "heading" or block["level"] > 1)
        add(f"lab-{number}", "experiment", blocks, number=str(int(number)))

    for name, unit_id, title in (
        ("architecture", "architecture", "Архитектура сервиса"),
        ("freelance-service", "service", "Как это превращается в услугу"),
        ("portfolio-case-study", "case-study", "Разбор кейса"),
    ):
        document = root / "docs" / f"{name}.md"
        if document.is_file():
            add(unit_id, "guide", read(document), title=title)

    template_blocks: list[dict[str, Any]] = []
    for template in sorted((root / "templates").glob("*.md")):
        template_blocks.extend(read(template))
    if template_blocks:
        add("templates", "appendix", template_blocks, title="Шаблоны для работы с клиентом")

    for order, unit in enumerate(units, start=1):
        unit["order"] = order
        unit["summary"] = next(
            (block_text(block) for section in unit["sections"] for block in section["blocks"] if block["type"] == "text"),
            "",
        )[:280]
        unit["words"] = sum(len(block_text(block).split()) for section in unit["sections"] for block in section["blocks"])
        unit["estimate_minutes"] = max(3, round(unit["words"] / 140))
        if unit["kind"] == "experiment":
            unit["task"] = derive_task(unit["sections"])
    return units


def main() -> None:
    parser = argparse.ArgumentParser(description="Build course JSON from the Markdown labs")
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--id", default="llm-service-lab")
    parser.add_argument("--stage", type=int, default=3)
    parser.add_argument("--title", default="Настройка LLM и AI-агентов под задачу")
    parser.add_argument("--subtitle", default="Ollama · structured output · инструменты · память · RAG · evaluation · доставка клиенту")
    parser.add_argument("--repository", default="https://github.com/aka-gst/ai-agent-service-lab")
    parser.add_argument(
        "--rewrite",
        action="append",
        default=["Учебно-практический проект Сергея Каспировича=>Практикум aka-gst"],
        metavar="FROM=>TO",
        help="Substitution applied to the generated web content; the public site is signed aka-gst",
    )
    parser.add_argument("--download", action="append", default=[], metavar="LABEL=URL")
    parser.add_argument(
        "--generated-at",
        default=date.today().isoformat(),
        help="Date shown as the last update; pass the source commit date to keep builds reproducible",
    )
    parser.add_argument("--output", type=Path, default=Path("course/llm-service-lab.json"))
    args = parser.parse_args()

    downloads = []
    for item in args.download:
        label, separator, url = item.partition("=")
        if not separator:
            parser.error(f"--download expects LABEL=URL, got {item!r}")
        downloads.append({"label": label, "url": url})

    rewrites: list[tuple[str, str]] = []
    for item in args.rewrite:
        source, separator, replacement = item.partition("=>")
        if not separator:
            parser.error(f"--rewrite expects FROM=>TO, got {item!r}")
        rewrites.append((source, replacement))

    units = build_units(args.root, rewrite=tuple(rewrites))
    course = {
        "schema": SCHEMA,
        "id": args.id,
        "stage": args.stage,
        "language": "ru",
        "title": args.title,
        "subtitle": args.subtitle,
        "generated_at": args.generated_at,
        "source": {"repository": args.repository, "document": "labs/*.md", "downloads": downloads},
        "units": units,
        "totals": {
            "units": len(units),
            "experiments": sum(1 for unit in units if unit["kind"] == "experiment"),
            "words": sum(unit["words"] for unit in units),
            "estimate_minutes": sum(unit["estimate_minutes"] for unit in units),
        },
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(course, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(course["totals"], ensure_ascii=False))
    for unit in units:
        print(f"  {unit['order']:>2}. {unit['id']:<14} {unit['kind']:<10} {unit['words']:>5} слов  {unit['title'][:60]}")


if __name__ == "__main__":
    main()
