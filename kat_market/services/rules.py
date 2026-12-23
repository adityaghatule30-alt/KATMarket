"""Grand Role Play rules assistant (V68).

Deterministic grounded retrieval: answers quote retrieved
rules verbatim with numbers/punishments; never invents.
Embeddings (EmbeddingGemma via Cloudflare) fill later when
configured; keyword retrieval works without them.
Guild-scoped: only that guild's rules are retrieved.
"""
import hashlib
import re
from pathlib import Path

RULE_RE = re.compile(r"^(\d+(?:\.\d+)+)\s+(.*)$")
STOP = set(
    "the a an is are can i do does what happens if someone "
    "player players rule rules punishment for to in on of "
    "and or be it my me you your how long".split())


def parse_rules(markdown: str):
    chunks = []
    category = "General"
    current = None
    for line in markdown.splitlines():
        line = line.strip()
        if line.startswith("## "):
            category = line[3:].strip()
            current = None
            continue
        match = RULE_RE.match(line)
        if match:
            number, rest = match.groups()
            punishment = None
            content = rest.strip()
            if "|" in rest:
                content, punishment = (
                    part.strip() for part in
                    rest.rsplit("|", 1))
            current = {
                "category": category,
                "rule_number": number,
                "title": content[:120],
                "content": content,
                "punishment": punishment or None,
                "is_deleted": content.lower() == "deleted",
            }
            chunks.append(current)
        elif line and " - " in line and \
                not line.startswith("#"):
            term, definition = line.split(" - ", 1)
            if len(term) < 60:
                chunks.append({
                    "category": category,
                    "rule_number": term.strip()[:80],
                    "title": term.strip(),
                    "content": line,
                    "punishment": None,
                    "is_deleted": False})
                current = None
            elif current is not None:
                current["content"] += " " + line
        elif line and current is not None and \
                not line.startswith("#") and \
                not line.startswith(">"):
            current["content"] += " " + line
    return chunks


async def import_rules(pool, *, guild_id, markdown,
                       title="Grand Role Play Server Rules",
                       source_name="KAT_Grand_Role_Play_"
                                   "Server_Rules.md"):
    digest = hashlib.sha256(markdown.encode()).hexdigest()
    existing = await pool.fetchrow(
        "SELECT * FROM rules_documents WHERE guild_id=$1 "
        "AND content_hash=$2", str(guild_id), digest)
    if existing:
        count = await pool.fetchval(
            "SELECT COUNT(*) FROM rules_chunks WHERE "
            "document_id=$1", existing["id"])
        return {"document_id": existing["id"],
                "chunks": count, "duplicate": True}
    chunks = parse_rules(markdown)
    async with pool.acquire() as conn:
        async with conn.transaction():
            doc = await conn.fetchrow(
                "INSERT INTO rules_documents (guild_id,title,"
                "source_name,content_hash) VALUES "
                "($1,$2,$3,$4) RETURNING *",
                str(guild_id), title, source_name, digest)
            for chunk in chunks:
                await conn.execute(
                    "INSERT INTO rules_chunks (document_id,"
                    "guild_id,category,rule_number,title,"
                    "content,punishment,is_deleted) VALUES "
                    "($1,$2,$3,$4,$5,$6,$7,$8)",
                    doc["id"], str(guild_id),
                    chunk["category"], chunk["rule_number"],
                    chunk["title"], chunk["content"],
                    chunk["punishment"], chunk["is_deleted"])
    return {"document_id": doc["id"], "chunks": len(chunks),
            "duplicate": False}


async def import_bundled(pool, *, guild_id):
    path = (Path(__file__).resolve().parents[2] / "docs" /
            "KAT_Grand_Role_Play_Server_Rules.md")
    if not path.exists():
        raise FileNotFoundError(
            "Rules file missing from repository: docs/"
            "KAT_Grand_Role_Play_Server_Rules.md")
    return await import_rules(
        pool, guild_id=guild_id,
        markdown=path.read_text(encoding="utf-8"))


SYNONYMS = {
    "rob": ["rob", "robbery", "kill", "killing"],
    "discord": ["discord", "metagaming", "voip",
                "ooc", "communication"],
    "share": ["share", "shared", "sharing"],
    "shares": ["share", "shared"],
    "dying": ["killed", "died", "fight"],
    "cooldown": ["minutes", "back", "fight"],
    "bug": ["bug", "abuse"],
}


def _terms(question):
    base = [w for w in re.findall(r"[a-z0-9]+",
                                  question.lower())
            if w not in STOP and len(w) > 2]
    expanded = list(base)
    for word in base:
        expanded += SYNONYMS.get(word, [])
    return expanded


async def search_rules(pool, *, guild_id, question, limit=5):
    rows = await pool.fetch(
        "SELECT * FROM rules_chunks WHERE guild_id=$1",
        str(guild_id))
    terms = _terms(question)
    scored = []
    for row in rows:
        text = (row["category"] + " " + row["content"] +
                " " + (row["punishment"] or "")).lower()
        score = sum(3 if term in row["content"].lower()
                    else 1 for term in terms if term in text)
        # phrase boosts for known concepts
        q = question.lower()
        for phrase in ("green zone", "fort zancudo",
                       "account sharing", "additional account",
                       "bug abuse", "capture"):
            if phrase in q and phrase in text:
                score += 10
        if score:
            scored.append((score, dict(row)))
    scored.sort(key=lambda item: -item[0])
    return [row for _, row in scored[:limit]]


async def answer_question(pool, *, guild_id, question):
    # Auto-import bundled rules for this guild on first use.
    count = await pool.fetchval(
        "SELECT COUNT(*) FROM rules_chunks WHERE guild_id=$1",
        str(guild_id))
    if not count:
        await import_bundled(pool, guild_id=guild_id)
    hits = await search_rules(
        pool, guild_id=guild_id, question=question)
    if not hits:
        return ("I couldn't find that in the supplied server "
                "rules. Please ask an administrator — I won't "
                "invent a rule or punishment."), []
    lines = []
    for hit in hits:
        if hit["is_deleted"]:
            lines.append(
                f"**Rule {hit['rule_number']}** "
                f"({hit['category']}): Deleted rule.")
            continue
        line = (f"**Rule {hit['rule_number']}** "
                f"({hit['category']}): {hit['content']}")
        if hit["punishment"]:
            line += f"\n⚖️ Punishment: {hit['punishment']}"
        lines.append(line)
    return "\n\n".join(lines), hits


async def indexing_status(pool, *, guild_id):
    docs = await pool.fetchval(
        "SELECT COUNT(*) FROM rules_documents WHERE "
        "guild_id=$1", str(guild_id))
    chunks = await pool.fetchval(
        "SELECT COUNT(*) FROM rules_chunks WHERE guild_id=$1",
        str(guild_id))
    return {"documents": docs, "chunks": chunks,
            "status": "INDEXED" if chunks else "EMPTY"}
