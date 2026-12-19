"""Local offline ONNX sentence embedding & float16 SQLite vector store.

Uses Hermes-bundled onnxruntime + numpy with a minimal pure-Python WordPiece
tokenizer. Gracefully degrades to no-op when model files are absent.
"""
from pathlib import Path
import threading
import unicodedata

MODEL_VER = "bge-small-zh-v1.5-q8"
QUERY_PREFIX = "为这个句子生成表示以用于检索相关文章："
DEFAULT_DIR = Path.home() / ".hermes/models/bge-small-zh-v1.5"
MAX_LEN = 128

_LOCK = threading.Lock()
_CACHED = None  # (model_dir_str, session, vocab_dict, input_names)


def ensure_schema(db):
    db.execute("""
    CREATE TABLE IF NOT EXISTS note_vectors(
      note_id INTEGER PRIMARY KEY,
      vec_f16 BLOB NOT NULL,
      model_ver TEXT NOT NULL
    )""")


def _load_vocab(vocab_path):
    vocab = {}
    with open(vocab_path, "r", encoding="utf-8") as fh:
        for idx, line in enumerate(fh):
            tok = line.rstrip("\r\n")
            if tok:
                vocab[tok] = idx
    return vocab


def _is_cjk(cp):
    return (
        0x4E00 <= cp <= 0x9FFF
        or 0x3400 <= cp <= 0x4DBF
        or 0x20000 <= cp <= 0x2A6DF
        or 0xF900 <= cp <= 0xFAFF
        or 0x2F800 <= cp <= 0x2FA1F
    )


def _is_punct(ch):
    cp = ord(ch)
    if (33 <= cp <= 47) or (58 <= cp <= 64) or (91 <= cp <= 96) or (123 <= cp <= 126):
        return True
    return unicodedata.category(ch).startswith("P")


def _tokenize(text, vocab, max_len=MAX_LEN):
    text = unicodedata.normalize("NFKC", str(text or "")).strip().lower()
    basic = []
    cur = []
    for ch in text:
        cp = ord(ch)
        if ch.isspace() or _is_cjk(cp) or _is_punct(ch):
            if cur:
                basic.append("".join(cur))
                cur = []
            if not ch.isspace():
                basic.append(ch)
        else:
            cur.append(ch)
    if cur:
        basic.append("".join(cur))

    unk_id = vocab.get("[UNK]", 100)
    cls_id = vocab.get("[CLS]", 101)
    sep_id = vocab.get("[SEP]", 102)
    ids = [cls_id]
    for tok in basic:
        if len(ids) >= max_len - 1:
            break
        if tok in vocab:
            ids.append(vocab[tok])
            continue
        start = 0
        sub_ids = []
        bad = False
        while start < len(tok):
            end = len(tok)
            found = None
            while start < end:
                piece = tok[start:end]
                if start > 0:
                    piece = "##" + piece
                if piece in vocab:
                    found = vocab[piece]
                    break
                end -= 1
            if found is None:
                bad = True
                break
            sub_ids.append(found)
            start = end
        if bad:
            ids.append(unk_id)
        else:
            for sid in sub_ids:
                if len(ids) >= max_len - 1:
                    break
                ids.append(sid)
    ids.append(sep_id)
    return ids


def _get_engine(model_dir=None):
    global _CACHED
    mdir = Path(model_dir or DEFAULT_DIR)
    mpath = mdir / "model_quantized.onnx"
    vpath = mdir / "vocab.txt"
    if not mpath.is_file() or not vpath.is_file():
        return None
    key = str(mdir)
    with _LOCK:
        if _CACHED is not None and _CACHED[0] == key:
            return _CACHED[1], _CACHED[2], _CACHED[3]
        try:
            import onnxruntime as ort
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = 2
            opts.inter_op_num_threads = 1
            sess = ort.InferenceSession(str(mpath), sess_options=opts, providers=["CPUExecutionProvider"])
            vocab = _load_vocab(vpath)
            in_names = {i.name for i in sess.get_inputs()}
            _CACHED = (key, sess, vocab, in_names)
            return sess, vocab, in_names
        except Exception:
            return None


def embed(text, model_dir=None, is_query=False):
    """Return L2-normalized 1D float32 numpy vector, or None if unavailable."""
    eng = _get_engine(model_dir)
    if eng is None or not str(text or "").strip():
        return None
    import numpy as np
    sess, vocab, in_names = eng
    raw = (QUERY_PREFIX + str(text).strip()) if is_query else str(text).strip()
    ids = _tokenize(raw, vocab)
    input_ids = np.array([ids], dtype=np.int64)
    mask = np.ones_like(input_ids, dtype=np.int64)
    feeds = {"input_ids": input_ids, "attention_mask": mask}
    if "token_type_ids" in in_names:
        feeds["token_type_ids"] = np.zeros_like(input_ids, dtype=np.int64)
    out = sess.run(None, feeds)[0]
    vec = out[0, 0].astype(np.float32)  # CLS pooling (standard for bge-small-zh-v1.5)
    norm = float(np.linalg.norm(vec))
    if norm > 1e-12:
        vec /= norm
    return vec


def available(model_dir=None):
    return _get_engine(model_dir) is not None


def upsert_note_vector(db, note_id, text, model_dir=None):
    vec = embed(text, model_dir)
    if vec is None:
        return False
    import numpy as np
    blob = vec.astype(np.float16).tobytes()
    db.execute(
        "INSERT OR REPLACE INTO note_vectors(note_id, vec_f16, model_ver) VALUES(?,?,?)",
        (note_id, blob, MODEL_VER),
    )
    return True


def backfill_missing(db, model_dir=None, limit=64):
    if not available(model_dir):
        return 0
    rows = db.execute(
        """SELECT n.id, n.title, n.body FROM notes n
           LEFT JOIN note_vectors v ON v.note_id=n.id
           WHERE n.status=1 AND n.valid_to IS NULL AND (v.note_id IS NULL OR v.model_ver!=?)
           LIMIT ?""",
        (MODEL_VER, limit),
    ).fetchall()
    done = 0
    for r in rows:
        if upsert_note_vector(db, r["id"], f"{r['title']} {r['body']}", model_dir):
            done += 1
    return done


def search_similar(db, q, allowed_scopes, max_stage=1, top_k=24, model_dir=None, max_candidates=2000):
    """Return {note_id: cosine_sim} over active notes in allowed_scopes (bounded scan)."""
    qvec = embed(q, model_dir, is_query=True)
    if qvec is None or not allowed_scopes:
        return {}
    import numpy as np
    sc_placeholders = ",".join("?" for _ in allowed_scopes)
    rows = db.execute(
        f"""SELECT n.id, v.vec_f16 FROM notes n
            JOIN note_vectors v ON v.note_id=n.id
            WHERE n.status=1 AND n.valid_to IS NULL
              AND n.scope IN ({sc_placeholders}) AND n.stage<=? AND v.model_ver=?
            ORDER BY n.confirmed DESC, n.hit_count DESC
            LIMIT ?""",
        (*sorted(allowed_scopes), max_stage, MODEL_VER, max(1, int(max_candidates))),
    ).fetchall()
    if not rows:
        return {}
    dim = qvec.shape[0]
    ids = []
    mat = []
    for r in rows:
        arr = np.frombuffer(r["vec_f16"], dtype=np.float16)
        if arr.shape[0] == dim:
            ids.append(r["id"])
            mat.append(arr.astype(np.float32))
    if not mat:
        return {}
    sims = np.dot(np.vstack(mat), qvec)
    order = np.argsort(-sims)[:top_k]
    return {ids[i]: float(sims[i]) for i in order if sims[i] > 0.44}
