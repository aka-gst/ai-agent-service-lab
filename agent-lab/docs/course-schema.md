# Course schema `aka-gst.course/1`

One practicum, three surfaces: the DOCX or Markdown master stays editable, the
generated static site is what people read and search engines index, and the same
JSON is what QA Quest imports as a stage. Nothing is authored twice.

```text
master (DOCX / Markdown)
        |  tools/build_course.py
        v
course/<id>.json      <- the contract described here
        |  tools/render_course.py
        v
web/                  <- static pages, GitHub Pages and aka-gst.ru/praktikum/
        |
        +-> QA Quest reads course.json directly
```

## Where the files live

| Course | `id` | Stage | JSON | Published pages |
|---|---|---|---|---|
| Тестирование локального AI-агента | `qa-local-agent` | 2 | `course/qa-local-agent.json` | `https://aka-gst.ru/praktikum/testirovanie/` |
| Настройка LLM и AI-агентов | `llm-service-lab` | 3 | `course/llm-service-lab.json` | `https://aka-gst.ru/praktikum/llm/` |

Each published directory also serves its own `course.json`, so a consumer needs
one URL and no repository checkout.

## Top level

| Field | Meaning |
|---|---|
| `schema` | Always `aka-gst.course/1` |
| `id` | Stable course identifier |
| `stage` | Position in the QA Quest ladder: 1 Python, 2 testing, 3 LLM |
| `language` | Content language, `ru` |
| `title`, `subtitle` | Display strings |
| `generated_at` | Commit date of the source, not build time, so rebuilds are reproducible |
| `source.repository`, `source.document`, `source.downloads[]` | Provenance and the original files |
| `units[]` | Ordered content, one entry per page |
| `totals` | `units`, `experiments`, `words`, `estimate_minutes` |

## Unit

| Field | Meaning |
|---|---|
| `id` | Slug, also the page filename (`<id>.html`) |
| `order` | 1-based position |
| `kind` | `guide`, `experiment`, or `appendix` |
| `number` | Experiment number when `kind` is `experiment` |
| `title`, `summary` | Display strings; `summary` is the first paragraph |
| `words`, `estimate_minutes` | Reading load, at 140 words per minute |
| `sections[]` | `{id, title, level, blocks[]}` in document order |
| `task` | Present on experiments only, see below |

## Blocks

| `type` | Fields |
|---|---|
| `text` | `html` — inline `<code>`, `<strong>`, `<a>` only |
| `note` | `html`, a small aside |
| `callout` | `blocks[]`, a boxed group that may contain code |
| `code` | `language`, `text` — raw, never escaped in the JSON |
| `list` | `ordered`, `items[]` of HTML |
| `checklist` | `items[]` of HTML, rendered as tickable acceptance criteria |
| `table` | `head[]`, `rows[][]` of HTML |

A renderer that handles `text`, `code`, and `list` already shows most of a
course; the rest degrade to plain paragraphs.

## Experiment task

`unit.task` projects an experiment onto the fields an interactive lesson needs.
Every field is a list of strings unless noted:

| Field | Source heading |
|---|---|
| `objective` | Что мы делаем и зачем / Цель |
| `prerequisites` | Что должно быть готово |
| `where` | Где выполнять |
| `scope` | Scope / Задачи |
| `commands` | `{language, text}` objects from the execution section |
| `command_notes` | Prose around those commands |
| `permissions` | Как действовать при запросе разрешения |
| `expected` | Что должно получиться |
| `pitfalls` | Типовые ошибки и действия |
| `artifacts` | Артефакты и доказательства / Результат выполнения |
| `done_when` | Критерий завершения |
| `metrics`, `limits`, `next` | Метрики, ограничения, следующий шаг |
| `snippets` | `{section, language, text}` for every code block in the unit |

`done_when` maps to a lesson's pass criteria, `commands` to its runnable step,
`pitfalls` to its hints. A missing heading simply omits its field — consumers
must treat every field as optional.

## Rules for consumers

- Read `schema` before anything else and refuse unknown major versions.
- Treat `html` fields as trusted markup produced by this generator, not as user
  input, and render `code.text` escaped.
- Link back to `source.repository`; the practicum is evidence, and the source
  has to stay reachable.
- Do not re-author lesson text. If a lesson needs different wording, change the
  master document and rebuild — otherwise the three surfaces drift apart.
