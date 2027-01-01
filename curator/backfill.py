"""Backfill cards/*.md -> cards table. RU-primary: idea_ru = «Идея» section, idea left empty."""
import glob
import os
import re
import sys

sys.path.insert(0, "rag")
from common import parse_card  # reuse existing parser


def _section(body: str, title: str) -> str:
    m = re.search(rf"^##\s+{re.escape(title)}\s*\n(.*?)(?=^##\s|\Z)", body, re.S | re.M)
    return m.group(1).strip() if m else ""


def compose_full_text(fm: dict, idea_ru: str) -> str:
    # bilingual, RU first (matters for small-window models): technique | aliases | idea_ru
    parts = [str(fm.get("technique", "")), " ".join(fm.get("aliases", []) or []),
             " ".join(fm.get("tags", []) or []), idea_ru]
    return "\n".join(p for p in parts if p).strip()


def strip_markup(text: str) -> str:
    """Drop Obsidian links, bold and code marks: they are noise for the embedder."""
    return re.sub(r"\[\[([^\]]+)\]\]", r"\1", text).replace("**", "").replace("`", "").strip()


def compose_embed_text(full_text: str, when_ru: str) -> str:
    """Text for the whole-card vector: full_text + «Когда применять» (already without markup).

    That section lists the problem-statement signals users actually describe in queries.
    The reranker keeps reading the shorter full_text, so its latency does not change.
    """
    return "\n".join(p for p in (full_text, when_ru) if p)


UPSERT = """
INSERT INTO cards (slug, technique, technique_ru, aliases, tags, idea, idea_ru, full_text, when_ru, embed_text, difficulty, difficulty_max, source, representative_problems)
VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
ON CONFLICT (slug) DO UPDATE SET
  technique=EXCLUDED.technique, technique_ru=EXCLUDED.technique_ru, aliases=EXCLUDED.aliases,
  tags=EXCLUDED.tags, idea=EXCLUDED.idea, idea_ru=EXCLUDED.idea_ru, full_text=EXCLUDED.full_text, when_ru=EXCLUDED.when_ru, embed_text=EXCLUDED.embed_text,
  difficulty=EXCLUDED.difficulty, difficulty_max=EXCLUDED.difficulty_max,
  source=EXCLUDED.source, representative_problems=EXCLUDED.representative_problems;
"""

# tsv is computed here (query context) — to_tsvector/array_to_string are STABLE and thus
# cannot live in a GENERATED column (see rag/schema_v2.sql). Weights: names/aliases='A', idea='B'.
TSV_UPDATE = """
UPDATE cards SET tsv =
  setweight(to_tsvector('simple', coalesce(technique,'')||' '||coalesce(technique_ru,'')||' '||
            array_to_string(aliases,' ')), 'A') ||
  setweight(to_tsvector('russian', coalesce(idea_ru,'')), 'B') ||
  setweight(to_tsvector('english', coalesce(idea,'')),    'B');
"""


def backfill(conn) -> int:
    cur = conn.cursor()
    n = 0
    for path in sorted(glob.glob("cards/*.md")):
        slug = os.path.splitext(os.path.basename(path))[0]
        if slug.startswith("_"):
            continue
        card = parse_card(path)
        fm = card["frontmatter"]
        body = card["body"]
        idea_ru = _section(body, "Идея")
        rng = fm.get("difficulty_range") or [None, None]
        full_text = compose_full_text(fm, idea_ru)
        when_ru = strip_markup(_section(body, "Когда применять"))
        cur.execute(UPSERT, (
            slug, fm.get("technique"), fm.get("technique"), fm.get("aliases") or [],
            fm.get("tags") or [], "", idea_ru, full_text,
            when_ru, compose_embed_text(full_text, when_ru),
            rng[0], rng[1] if len(rng) > 1 else None, fm.get("source"),
            fm.get("representative_problems") or [],
        ))
        n += 1
    cur.execute(TSV_UPDATE)
    conn.commit()
    cur.close()
    return n


if __name__ == "__main__":
    from db import connect  # type: ignore
    print(f"backfilled {backfill(connect())} cards")
