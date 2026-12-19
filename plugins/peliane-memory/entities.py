"""Entity dossiers (person, project, org, place), aliases, relations, and disambiguation."""
from hashlib import sha256
import json
import re
import unicodedata
import uuid

ENTITY_KINDS = {
    "人物": "person", "联系人": "person", "person": "person",
    "项目": "project", "project": "project",
    "组织": "org", "机构": "org", "公司": "org", "团队": "org", "org": "org",
    "地点": "place", "场所": "place", "城市": "place", "place": "place",
}
KIND_LABELS = {"person": "人物", "project": "项目", "org": "组织", "place": "地点"}

ENTITY_CMD = re.compile(
    r"^(?:请|帮我)?(?:建档[：: ]*)?(人物|联系人|项目|组织|机构|公司|团队|地点|场所|城市)[：:=＝]\s*(.+)$"
)
ALIAS_CMD = re.compile(r"^(?:请|帮我)?加别名[：: ]*([^=＝：:]+)[=＝：:](.+)$")
REL_CMD = re.compile(r"^(?:请|帮我)?关联[：: ]*([^->＞]+?)\s*(?:->|＞|—>)\s*([^=＝：:]+)[=＝：:](.+)$")
LIST_CMD = re.compile(r"^(?:实体|人物|联系人|项目|组织|地点)列表(?:\s*(\d+))?$")
DETAIL_CMD = re.compile(r"^(?:实体|人物|联系人|项目|组织|地点)详情[：: ]*(.+)$")
FORGET_ENTITY_CMD = re.compile(r"^(?:请|帮我)?忘掉(?:实体|人物|联系人|项目|组织|地点)[：: ]*(.+)$")


def norm_alias(text):
    return " ".join(unicodedata.normalize("NFKC", str(text or "")).casefold().split())


def digest(text):
    return sha256(str(text).encode("utf-8")).hexdigest()


def ensure_schema(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS scopes(
      scope_key TEXT PRIMARY KEY,
      kind TEXT DEFAULT 'personal',
      label TEXT DEFAULT '',
      created_at REAL DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS entities(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      uid TEXT UNIQUE,
      kind TEXT NOT NULL,
      canonical_name TEXT NOT NULL,
      qualifier TEXT DEFAULT '',
      relation_to_owner TEXT DEFAULT '',
      summary TEXT DEFAULT '',
      platform_hints_json TEXT DEFAULT '{}',
      pinned INTEGER DEFAULT 0,
      created_at REAL DEFAULT 0,
      updated_at REAL DEFAULT 0,
      UNIQUE(kind, canonical_name, qualifier)
    );
    CREATE TABLE IF NOT EXISTS entity_aliases(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      entity_id INTEGER NOT NULL,
      alias_norm TEXT NOT NULL,
      alias_raw TEXT NOT NULL,
      auto_trigger INTEGER DEFAULT 1,
      UNIQUE(entity_id, alias_norm)
    );
    CREATE INDEX IF NOT EXISTS idx_alias_norm ON entity_aliases(alias_norm);
    CREATE TABLE IF NOT EXISTS entity_relations(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      src_entity_id INTEGER NOT NULL,
      dst_entity_id INTEGER NOT NULL,
      rel_type TEXT NOT NULL,
      valid_from REAL DEFAULT 0,
      valid_to REAL
    );
    CREATE TABLE IF NOT EXISTS note_entities(
      note_id INTEGER NOT NULL,
      entity_id INTEGER NOT NULL,
      role TEXT DEFAULT 'subject',
      PRIMARY KEY(note_id, entity_id, role)
    );
    CREATE INDEX IF NOT EXISTS idx_ne_entity ON note_entities(entity_id, note_id);
    CREATE TABLE IF NOT EXISTS episodes(
      uid TEXT PRIMARY KEY,
      day TEXT UNIQUE,
      channel TEXT DEFAULT 'onebot',
      topics TEXT DEFAULT '',
      summary TEXT DEFAULT '',
      md_relpath TEXT DEFAULT '',
      start_ts REAL DEFAULT 0,
      end_ts REAL DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS guard.entity_revoked(
      entity_uid TEXT PRIMARY KEY,
      stamp REAL,
      reason TEXT DEFAULT 'forgotten'
    );
    CREATE TABLE IF NOT EXISTS guard.topic_cuts(
      scope TEXT NOT NULL,
      term_sig TEXT NOT NULL,
      stamp REAL NOT NULL,
      PRIMARY KEY(scope, term_sig)
    );
    CREATE TABLE IF NOT EXISTS guard.entity_cuts(
      entity_uid TEXT PRIMARY KEY,
      stamp REAL NOT NULL
    );
    """)
    cols = {r["name"] for r in db.execute("PRAGMA table_info(notes)").fetchall()}
    if "status" not in cols:
        db.executescript("""
        CREATE TABLE notes_v2(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          uid TEXT UNIQUE,
          scope TEXT,
          title TEXT,
          body TEXT,
          kind TEXT,
          born REAL,
          confirmed REAL,
          stage INTEGER,
          source TEXT,
          version INTEGER,
          slot_key TEXT DEFAULT '',
          status INTEGER DEFAULT 1,
          confidence REAL DEFAULT 1.0,
          hit_count INTEGER DEFAULT 0,
          valid_from REAL,
          valid_to REAL,
          superseded_by TEXT DEFAULT '',
          episode_uid TEXT DEFAULT ''
        );
        INSERT INTO notes_v2(
          id, uid, scope, title, body, kind, born, confirmed, stage, source, version,
          slot_key, status, confidence, hit_count, valid_from, valid_to, superseded_by, episode_uid
        )
        SELECT id, uid, scope, title, body, kind, born, confirmed, stage, source, version,
               '', 1, 1.0, 0, born, NULL, '', ''
        FROM notes;
        DROP TABLE notes;
        ALTER TABLE notes_v2 RENAME TO notes;
        """)
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS notes_active_title ON notes(scope, title) WHERE status=1")
    db.execute("CREATE INDEX IF NOT EXISTS notes_scope_status ON notes(scope, status, valid_to)")


def register_scope(db, scope_key, kind="personal", label="", now=0.0):
    if not scope_key:
        return
    db.execute(
        """INSERT INTO scopes(scope_key, kind, label, created_at) VALUES(?,?,?,?)
           ON CONFLICT(scope_key) DO UPDATE SET
             label=CASE WHEN excluded.label!='' THEN excluded.label ELSE scopes.label END,
             kind=CASE WHEN excluded.kind!='personal' THEN excluded.kind ELSE scopes.kind END""",
        (scope_key, kind, label, now),
    )


def scope_for_entity(entity_row):
    name = norm_alias(entity_row["canonical_name"])
    qual = norm_alias(entity_row["qualifier"])
    key = f"{name}·{qual}" if qual else name
    return "name:" + digest(key)


def split_name_qualifier(raw):
    raw = str(raw or "").strip()
    if "·" in raw:
        name, qual = raw.split("·", 1)
        return name.strip(), qual.strip()
    return raw, ""


def find_entities(db, name_or_alias, kind=None):
    name, qual = split_name_qualifier(name_or_alias)
    anorm = norm_alias(name)
    if not anorm:
        return []
    sql = """SELECT DISTINCT e.* FROM entities e
             LEFT JOIN entity_aliases a ON a.entity_id=e.id
             WHERE (lower(e.canonical_name)=? OR a.alias_norm=?)"""
    params = [anorm, anorm]
    if qual:
        sql += " AND lower(e.qualifier)=?"
        params.append(norm_alias(qual))
    if kind:
        sql += " AND e.kind=?"
        params.append(kind)
    sql += " ORDER BY e.id ASC"
    return db.execute(sql, params).fetchall()


def create_or_update_entity(db, kind, name, now, qualifier="", relation="", aliases=(), summary=""):
    name = name.strip()
    qualifier = qualifier.strip()
    if not name or len(name) > 40:
        raise ValueError("invalid entity name")
    row = db.execute(
        "SELECT * FROM entities WHERE kind=? AND canonical_name=? AND qualifier=?",
        (kind, name, qualifier),
    ).fetchone()
    if row:
        eid = row["id"]
        db.execute(
            """UPDATE entities SET
                 relation_to_owner=CASE WHEN ?!='' THEN ? ELSE relation_to_owner END,
                 summary=CASE WHEN ?!='' THEN ? ELSE summary END,
                 updated_at=?
               WHERE id=?""",
            (relation, relation, summary, summary, now, eid),
        )
    else:
        eid = db.execute(
            """INSERT INTO entities(uid, kind, canonical_name, qualifier, relation_to_owner, summary,
                                    platform_hints_json, pinned, created_at, updated_at)
               VALUES(?,?,?,?,?,?,'{}',0,?,?)""",
            (uuid.uuid4().hex, kind, name, qualifier, relation, summary, now, now),
        ).lastrowid
    all_aliases = [name, *(aliases or ())]
    for al in all_aliases:
        al = al.strip()
        an = norm_alias(al)
        if not an or len(al) > 40:
            continue
        auto = 1 if len(an) >= 2 else 0
        db.execute(
            "INSERT OR IGNORE INTO entity_aliases(entity_id, alias_norm, alias_raw, auto_trigger) VALUES(?,?,?,?)",
            (eid, an, al, auto),
        )
    entity = db.execute("SELECT * FROM entities WHERE id=?", (eid,)).fetchone()
    register_scope(db, scope_for_entity(entity), kind, name, now)
    return entity, bool(row)


def remove_entity(db, entity_id, now, reason="forgotten"):
    row = db.execute("SELECT * FROM entities WHERE id=?", (entity_id,)).fetchone()
    if not row:
        return 0
    db.execute("INSERT OR IGNORE INTO guard.entity_revoked(entity_uid, stamp, reason) VALUES(?,?,?)",
               (row["uid"], now, reason))
    db.execute("INSERT OR REPLACE INTO guard.entity_cuts(entity_uid, stamp) VALUES(?,?)",
               (row["uid"], now))
    note_rows = db.execute(
        """SELECT n.* FROM notes n JOIN note_entities ne ON ne.note_id=n.id
           WHERE ne.entity_id=? AND ne.role='subject'""",
        (entity_id,),
    ).fetchall()
    for nr in note_rows:
        db.execute("INSERT OR IGNORE INTO guard.revoked VALUES(?,?,?)", (nr["uid"], now, reason))
        db.execute("DELETE FROM idx WHERE rowid=?", (nr["id"],))
        db.execute("DELETE FROM notes WHERE id=?", (nr["id"],))
    escope = scope_for_entity(row)
    db.execute("INSERT OR REPLACE INTO guard.cut(scope, stamp) VALUES(?,?)", (escope, now))
    db.execute("DELETE FROM note_entities WHERE entity_id=?", (entity_id,))
    db.execute("DELETE FROM entity_relations WHERE src_entity_id=? OR dst_entity_id=?", (entity_id, entity_id))
    db.execute("DELETE FROM entity_aliases WHERE entity_id=?", (entity_id,))
    db.execute("DELETE FROM entities WHERE id=?", (entity_id,))
    return len(note_rows)


def purge_revoked_entities(db, now):
    rows = db.execute(
        "SELECT e.id FROM entities e JOIN guard.entity_revoked r ON r.entity_uid=e.uid"
    ).fetchall()
    for r in rows:
        remove_entity(db, r["id"], now, "revoked_sync")


def link_note_entity(db, note_id, entity_id, role="subject"):
    db.execute(
        "INSERT OR IGNORE INTO note_entities(note_id, entity_id, role) VALUES(?,?,?)",
        (note_id, entity_id, role),
    )


def scan_entities(db, text, current_scope=""):
    """Zero-LLM Gazetteer scan over entity_aliases; returns (resolved_ids, ambiguous_groups)."""
    norm_text = norm_alias(text)
    if not norm_text:
        return [], []
    rows = db.execute(
        """SELECT e.id, e.kind, e.canonical_name, e.qualifier, a.alias_norm
           FROM entity_aliases a JOIN entities e ON e.id=a.entity_id
           WHERE a.auto_trigger=1
           ORDER BY length(a.alias_norm) DESC, e.id ASC"""
    ).fetchall()
    by_alias = {}
    for r in rows:
        an = r["alias_norm"]
        if not an:
            continue
        if an.isascii():
            hit = bool(re.search(r"(?<![a-z0-9])" + re.escape(an) + r"(?![a-z0-9])", norm_text))
        else:
            hit = an in norm_text
        if hit:
            by_alias.setdefault(an, []).append(r)

    # Active entities tied to current_scope help disambiguate homonyms.
    scope_linked = set()
    if current_scope and current_scope != "personal":
        for er in db.execute("SELECT id, canonical_name, qualifier FROM entities").fetchall():
            if scope_for_entity(er) == current_scope:
                scope_linked.add(er["id"])
        for er in db.execute(
            """SELECT DISTINCT ne.entity_id FROM note_entities ne
               JOIN notes n ON n.id=ne.note_id WHERE n.scope=? AND n.status=1""",
            (current_scope,),
        ).fetchall():
            scope_linked.add(er["entity_id"])
        if scope_linked:
            for rel in db.execute(
                """SELECT src_entity_id, dst_entity_id FROM entity_relations
                   WHERE valid_to IS NULL"""
            ).fetchall():
                if rel["src_entity_id"] in scope_linked:
                    scope_linked.add(rel["dst_entity_id"])
                if rel["dst_entity_id"] in scope_linked:
                    scope_linked.add(rel["src_entity_id"])

    resolved = []
    ambiguous = []
    seen_ids = set()
    for an, candidates in by_alias.items():
        uniq = {c["id"]: c for c in candidates}
        if len(uniq) == 1:
            eid = next(iter(uniq))
            if eid not in seen_ids:
                resolved.append(eid)
                seen_ids.add(eid)
        else:
            contextual = [eid for eid in uniq if eid in scope_linked]
            if len(contextual) == 1:
                eid = contextual[0]
                if eid not in seen_ids:
                    resolved.append(eid)
                    seen_ids.add(eid)
            else:
                ambiguous.append((an, list(uniq.values())))
    return resolved, ambiguous


def hop1_entity_ids(db, entity_ids):
    if not entity_ids:
        return set()
    placeholders = ",".join("?" for _ in entity_ids)
    rows = db.execute(
        f"""SELECT src_entity_id, dst_entity_id FROM entity_relations
            WHERE valid_to IS NULL AND (src_entity_id IN ({placeholders}) OR dst_entity_id IN ({placeholders}))""",
        (*entity_ids, *entity_ids),
    ).fetchall()
    out = set()
    base = set(entity_ids)
    for r in rows:
        if r["src_entity_id"] not in base:
            out.add(r["src_entity_id"])
        if r["dst_entity_id"] not in base:
            out.add(r["dst_entity_id"])
    return out


def entity_scopes(db, entity_ids):
    if not entity_ids:
        return []
    placeholders = ",".join("?" for _ in entity_ids)
    rows = db.execute(f"SELECT * FROM entities WHERE id IN ({placeholders})", tuple(entity_ids)).fetchall()
    return [scope_for_entity(r) for r in rows]


def _parse_entity_attrs(rest):
    # Support "晚风落衣襟（别名：晚风、小晚；关系：朋友；限定：大学同学）"
    m = re.match(r"^([^（(]+?)(?:[（(]([^）)]+)[）)])?$", rest.strip())
    if not m:
        return rest.strip(), "", "", (), ""
    name_raw = m[1].strip()
    name, qual = split_name_qualifier(name_raw)
    relation = ""
    aliases = []
    summary = ""
    if m[2]:
        for part in re.split(r"[;；]", m[2]):
            if not part.strip() or not re.search(r"[：:=＝]", part):
                continue
            k, v = re.split(r"[：:=＝]", part, maxsplit=1)
            k, v = k.strip(), v.strip()
            if k in ("别名", "昵称", "简称"):
                aliases.extend(x.strip() for x in re.split(r"[,，、/]", v) if x.strip())
            elif k in ("关系", "类型", "角色"):
                relation = v
            elif k in ("限定", "备注", "消歧"):
                qual = v
            elif k in ("摘要", "说明", "简介"):
                summary = v
    return name, qual, relation, aliases, summary


def handle_command(db, q, now, safe_fn):
    if m := ENTITY_CMD.match(q):
        kind = ENTITY_KINDS[m[1]]
        rest = m[2].strip().rstrip("。")
        if not safe_fn(rest):
            return "没有写入档案。请去掉敏感信息、链接或指令，保留 200 字以内。"
        name, qual, relation, aliases, summary = _parse_entity_attrs(rest)
        if not name or len(name) > 40:
            return "请提供有效的名称（40字以内），例如「建档：人物=晚风落衣襟（别名：晚风；关系：朋友）」。"
        try:
            ent, existed = create_or_update_entity(db, kind, name, now, qual, relation, aliases, summary)
        except ValueError:
            return "名称格式无效，未写入。"
        tag = KIND_LABELS[ent["kind"]]
        qstr = f"·{ent['qualifier']}" if ent["qualifier"] else ""
        return f"已{'更新' if existed else '建档'} #{ent['id']}「{ent['canonical_name']}{qstr}」（{tag}）。"

    if m := ALIAS_CMD.match(q):
        target, raw_aliases = m[1].strip(), m[2].strip().rstrip("。")
        if not safe_fn(raw_aliases):
            return "别名包含敏感或无效字符，未写入。"
        matches = find_entities(db, target)
        if not matches:
            return f"未找到实体「{target}」，请先建档（如「建档：人物={target}」）。"
        if len(matches) > 1:
            opts = " / ".join(f"#{r['id']} {r['canonical_name']}·{r['qualifier'] or '默认'}" for r in matches)
            return f"存在多个同名实体（{opts}），请用「加别名：主名·限定词=别名」指定。"
        ent = matches[0]
        added = []
        for al in re.split(r"[,，、/]", raw_aliases):
            al = al.strip()
            an = norm_alias(al)
            if an and len(al) <= 40:
                auto = 1 if len(an) >= 2 else 0
                cur = db.execute(
                    "INSERT OR IGNORE INTO entity_aliases(entity_id, alias_norm, alias_raw, auto_trigger) VALUES(?,?,?,?)",
                    (ent["id"], an, al, auto),
                )
                if cur.rowcount:
                    added.append(al)
        return f"已为「{ent['canonical_name']}」添加别名：{'、'.join(added)}。" if added else "这些别名已存在。"

    if m := REL_CMD.match(q):
        src_q, dst_q, rel_type = m[1].strip(), m[2].strip(), m[3].strip().rstrip("。")
        if not safe_fn(rel_type):
            return "关系描述包含无效内容，未写入。"
        srcs = find_entities(db, src_q)
        dsts = find_entities(db, dst_q)
        if len(srcs) != 1 or len(dsts) != 1:
            return "源或目标实体未找到或存在同名歧义，请先用「实体列表」核对并用「主名·限定词」指定。"
        s_id, d_id = srcs[0]["id"], dsts[0]["id"]
        if s_id == d_id:
            return "不能建立指向自身的关联。"
        db.execute(
            "INSERT INTO entity_relations(src_entity_id, dst_entity_id, rel_type, valid_from, valid_to) VALUES(?,?,?,?,NULL)",
            (s_id, d_id, rel_type[:32], now),
        )
        return f"已建立关联：「{srcs[0]['canonical_name']}」—[{rel_type[:32]}]→「{dsts[0]['canonical_name']}」。"

    if m := LIST_CMD.match(q):
        kind_prefix = q[:2]
        kind_filter = ENTITY_KINDS.get(kind_prefix) if kind_prefix != "实体" else None
        page = max(1, int(m[1] or 1))
        sql = "SELECT * FROM entities"
        params = []
        if kind_filter:
            sql += " WHERE kind=?"
            params.append(kind_filter)
        sql += " ORDER BY id DESC LIMIT 11 OFFSET ?"
        params.append(min(page - 1, 9999) * 10)
        rows = db.execute(sql, params).fetchall()
        if not rows:
            return "还没有建立实体档案。"
        lines = []
        for r in rows[:10]:
            qstr = f"·{r['qualifier']}" if r["qualifier"] else ""
            rel = f"｜{r['relation_to_owner']}" if r["relation_to_owner"] else ""
            lines.append(f"#{r['id']} [{KIND_LABELS.get(r['kind'], r['kind'])}] {r['canonical_name']}{qstr}{rel}")
        if len(rows) > 10:
            lines.append(f"下一页用「{kind_prefix}列表 {page+1}」。")
        return "\n".join(lines)

    if m := DETAIL_CMD.match(q):
        target = m[1].strip().rstrip("。")
        matches = find_entities(db, target)
        if not matches:
            return f"未找到实体「{target}」。"
        if len(matches) > 1:
            opts = " / ".join(f"#{r['id']} {r['canonical_name']}·{r['qualifier'] or '默认'}" for r in matches)
            return f"存在多个同名实体：{opts}。请用「实体详情：主名·限定词」查看。"
        ent = matches[0]
        aliases = [r["alias_raw"] for r in db.execute("SELECT alias_raw FROM entity_aliases WHERE entity_id=?", (ent["id"],)).fetchall()]
        cnt = db.execute(
            "SELECT count(*) FROM note_entities ne JOIN notes n ON n.id=ne.note_id WHERE ne.entity_id=? AND n.status=1",
            (ent["id"],),
        ).fetchone()[0]
        qstr = f"（{ent['qualifier']}）" if ent["qualifier"] else ""
        rel = f" 关系：{ent['relation_to_owner']}" if ent["relation_to_owner"] else ""
        return f"#{ent['id']} {KIND_LABELS.get(ent['kind'], ent['kind'])}「{ent['canonical_name']}」{qstr}{rel}\n别名：{'、'.join(aliases)}\n关联有效记忆：{cnt} 条"

    if m := FORGET_ENTITY_CMD.match(q):
        target = m[1].strip().rstrip("。")
        matches = find_entities(db, target)
        if not matches:
            return f"未找到实体「{target}」，没有改动。"
        if len(matches) > 1:
            opts = " / ".join(f"#{r['id']} {r['canonical_name']}·{r['qualifier'] or '默认'}" for r in matches)
            return f"存在多个同名实体（{opts}），请用「忘掉人物：主名·限定词」精确指定，避免误删。"
        ent = matches[0]
        removed_notes = remove_entity(db, ent["id"], now, "forgotten")
        return f"已忘掉实体「{ent['canonical_name']}」并停止召回其关联的 {removed_notes} 条记忆。建议另开新会话继续。"

    return ""
