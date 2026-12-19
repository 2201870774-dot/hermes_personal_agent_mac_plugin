"""Storage hygiene for plugin SQLite databases, qq-days quarterly archiving, and host watermark checks."""
from contextlib import closing
from datetime import date, datetime, timedelta
import fcntl
import logging
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import tarfile
import tempfile

from . import core

DAY_FILE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})\.md$")
PLUGIN_DB_NAMES = frozenset({"notes.db", "withdrawals.db", "growth.db", "community.db", "desk.db"})
DEFAULT_RETAIN_DAYS = 90
DEFAULT_VACUUM_MIN_BYTES = 2 * 1024 * 1024
DEFAULT_FREELIST_RATIO = 0.25
STATE_DB_WARN_BYTES = 200 * 1024 * 1024
AGENT_LOG_WARN_BYTES = 50 * 1024 * 1024

SNOWLUMA_RETAIN_DAYS = 14
SNOWLUMA_QQ_WARN_BYTES = 2 * 1024 * 1024 * 1024
COLIMA_DISK_WARN_PCT = 75
SNOWLUMA_TOP_ALLOWLIST = ("Cache", "Code Cache", "GPUCache", "Crashpad", "log")
SNOWLUMA_NTQQ_ALLOWLIST = (
    "nt_temp",
    "nt_data/log",
    "nt_data/log-cache",
    "nt_data/Pic",
    "nt_data/Ptt",
    "nt_data/Thumb",
    "nt_data/Video",
    "nt_data/FileRecv",
)
SNOWLUMA_PROTECTED_PARTS = frozenset({
    "Login", "msf", "mmkv", "Cookies", "Preferences",
    "nt_db", "Emoji", "global", "auth", "machine-id",
})

LOG = logging.getLogger(__name__)


def _quarter_label(d):
    q = (d.month - 1) // 3 + 1
    return f"{d.year}-Q{q}"


def archive_old_qq_days(home, ts, retain_days=DEFAULT_RETAIN_DAYS, dry_run=False):
    """Compress qq-days/YYYY-MM-DD.md older than retain_days into atomic quarterly tar.gz archives."""
    folder = Path(home) / "plugin-data/peliane-growth/qq-days"
    result = {"archived_files": [], "archives_updated": [], "skipped": 0}
    if not folder.is_dir() or folder.is_symlink():
        return result

    cutoff_day = datetime.fromtimestamp(ts, core.TZ).date() - timedelta(days=int(retain_days))
    with (folder / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        groups = {}
        for entry in sorted(folder.iterdir()):
            if entry.is_symlink() or not entry.is_file():
                continue
            m = DAY_FILE_RE.fullmatch(entry.name)
            if not m:
                continue
            try:
                file_day = date(int(m[1]), int(m[2]), int(m[3]))
            except ValueError:
                result["skipped"] += 1
                continue
            if file_day < cutoff_day:
                groups.setdefault(_quarter_label(file_day), []).append(entry)

        if not groups:
            return result

        archive_dir = folder / "archive"
        if not dry_run:
            archive_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            if archive_dir.is_symlink():
                raise ValueError("linked archive dir")

        for qlabel, files in sorted(groups.items()):
            archive_path = archive_dir / f"{qlabel}.tar.gz"
            if archive_path.is_symlink():
                result["skipped"] += len(files)
                continue
            if dry_run:
                result["archived_files"].extend(f.name for f in files)
                result["archives_updated"].append(archive_path.name)
                continue

            expected_names = set()
            fd, tmp_name = tempfile.mkstemp(prefix=f".{qlabel}.", suffix=".tar.gz", dir=archive_dir)
            os.close(fd)
            tmp_path = Path(tmp_name)
            try:
                with tarfile.open(tmp_path, "w:gz") as out_tar:
                    if archive_path.is_file():
                        with tarfile.open(archive_path, "r:gz") as old_tar:
                            for member in old_tar.getmembers():
                                if not member.isfile():
                                    continue
                                name = Path(member.name).name
                                if name in {f.name for f in files}:
                                    continue
                                extracted = old_tar.extractfile(member)
                                if extracted is None:
                                    continue
                                info = tarfile.TarInfo(name=name)
                                info.size = member.size
                                info.mtime = member.mtime
                                info.mode = 0o600
                                out_tar.addfile(info, extracted)
                                expected_names.add(name)
                    for f in files:
                        out_tar.add(f, arcname=f.name, recursive=False)
                        expected_names.add(f.name)

                # Verify archive integrity before replacing target or deleting loose .md files.
                with tarfile.open(tmp_path, "r:gz") as check_tar:
                    actual_names = {Path(n).name for n in check_tar.getnames()}
                    if not expected_names.issubset(actual_names):
                        raise RuntimeError(f"archive verification failed for {qlabel}")
                    for f in files:
                        member = check_tar.getmember(f.name)
                        if member.size != f.stat().st_size:
                            raise RuntimeError(f"size mismatch in {qlabel} for {f.name}")

                os.chmod(tmp_path, 0o600)
                os.replace(tmp_path, archive_path)
            except Exception:
                tmp_path.unlink(missing_ok=True)
                raise

            for f in files:
                f.unlink(missing_ok=True)
                result["archived_files"].append(f.name)
            result["archives_updated"].append(archive_path.name)

    return result


def discover_plugin_dbs(home):
    """Return known plugin SQLite database files under plugin-data (never host state.db)."""
    root = Path(home) / "plugin-data"
    if not root.is_dir() or root.is_symlink():
        return []
    found = []
    for sub in sorted(root.iterdir()):
        if sub.is_symlink() or not sub.is_dir():
            continue
        for name in sorted(PLUGIN_DB_NAMES):
            candidate = sub / name
            if candidate.is_file() and not candidate.is_symlink():
                found.append(candidate)
    return found


def maintain_plugin_dbs(
    home,
    min_vacuum_bytes=DEFAULT_VACUUM_MIN_BYTES,
    freelist_ratio=DEFAULT_FREELIST_RATIO,
    dry_run=False,
):
    """Run WAL checkpoint (TRUNCATE) and conditional VACUUM on plugin SQLite DBs."""
    report = []
    for db_path in discover_plugin_dbs(home):
        item = {
            "db": f"{db_path.parent.name}/{db_path.name}",
            "size_before": db_path.stat().st_size,
            "checkpointed": False,
            "vacuumed": False,
            "freelist_ratio": 0.0,
            "skipped_reason": "",
        }
        try:
            with closing(sqlite3.connect(str(db_path), timeout=3.0, isolation_level=None)) as conn:
                conn.execute("PRAGMA busy_timeout=3000")
                if not dry_run:
                    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                    item["checkpointed"] = True
                page_count = int(conn.execute("PRAGMA page_count").fetchone()[0] or 0)
                freelist = int(conn.execute("PRAGMA freelist_count").fetchone()[0] or 0)
                ratio = (freelist / page_count) if page_count > 0 else 0.0
                item["freelist_ratio"] = round(ratio, 4)
                size_now = db_path.stat().st_size
                if size_now > int(min_vacuum_bytes) and ratio > float(freelist_ratio):
                    if not dry_run:
                        conn.execute("VACUUM")
                        item["vacuumed"] = True
                    else:
                        item["skipped_reason"] = "dry_run_would_vacuum"
        except sqlite3.Error as exc:
            item["skipped_reason"] = str(exc)
        item["size_after"] = db_path.stat().st_size if db_path.exists() else 0
        report.append(item)
    return report


def check_host_watermarks(
    home,
    state_db_warn_bytes=STATE_DB_WARN_BYTES,
    agent_log_warn_bytes=AGENT_LOG_WARN_BYTES,
):
    """Read-only size checks on Hermes host state.db and agent.log (never mutates host files)."""
    home = Path(home)
    warnings = []
    state_db = home / "state.db"
    if state_db.is_file() and not state_db.is_symlink():
        total = state_db.stat().st_size
        wal = home / "state.db-wal"
        if wal.is_file() and not wal.is_symlink():
            total += wal.stat().st_size
        if total > int(state_db_warn_bytes):
            warnings.append(
                f"Hermes state.db size {total / (1024 * 1024):.1f} MiB exceeds "
                f"{state_db_warn_bytes / (1024 * 1024):.0f} MiB watermark"
            )
    agent_log = home / "logs/agent.log"
    if agent_log.is_file() and not agent_log.is_symlink():
        log_size = agent_log.stat().st_size
        if log_size > int(agent_log_warn_bytes):
            warnings.append(
                f"Hermes agent.log size {log_size / (1024 * 1024):.1f} MiB exceeds "
                f"{agent_log_warn_bytes / (1024 * 1024):.0f} MiB watermark"
            )
    return warnings


def _dir_size_bytes(root):
    total = 0
    if not root.is_dir() or root.is_symlink():
        return 0
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = [d for d in dirnames if not (Path(dirpath) / d).is_symlink()]
        for fn in filenames:
            p = Path(dirpath) / fn
            try:
                if not p.is_symlink():
                    total += p.stat().st_size
            except OSError:
                continue
    return total


def maintain_snowluma_cache(
    snowluma_dir=None,
    ts=None,
    retain_days=SNOWLUMA_RETAIN_DAYS,
    dry_run=False,
):
    """Allowlist-only pruning of disposable SnowLuma NTQQ cache/log/media files older than retain_days."""
    base = Path(snowluma_dir) if snowluma_dir is not None else (Path.home() / ".local/share/peliane-snowluma")
    qq_dir = base / "persist/config/QQ"
    res = {"removed_files": 0, "reclaimed_bytes": 0, "targets_scanned": 0}
    if not qq_dir.is_dir() or qq_dir.is_symlink():
        return res

    now_ts = float(ts) if ts is not None else datetime.now(core.TZ).timestamp()
    cutoff_ts = now_ts - int(retain_days) * 86400

    targets = [qq_dir / rel for rel in SNOWLUMA_TOP_ALLOWLIST]
    for child in sorted(qq_dir.iterdir()):
        if child.is_dir() and not child.is_symlink() and child.name.startswith("nt_qq_"):
            for rel in SNOWLUMA_NTQQ_ALLOWLIST:
                targets.append(child / rel)

    for target in targets:
        if not target.is_dir() or target.is_symlink():
            continue
        res["targets_scanned"] += 1
        for dirpath, dirnames, filenames in os.walk(target, followlinks=False):
            dp = Path(dirpath)
            dirnames[:] = [
                d for d in dirnames
                if d not in SNOWLUMA_PROTECTED_PARTS and not (dp / d).is_symlink()
            ]
            for fn in filenames:
                if fn in SNOWLUMA_PROTECTED_PARTS:
                    continue
                fp = dp / fn
                try:
                    if fp.is_symlink() or not fp.is_file():
                        continue
                    rel_parts = set(fp.relative_to(qq_dir).parts)
                    if rel_parts & SNOWLUMA_PROTECTED_PARTS:
                        continue
                    st = fp.stat()
                    if st.st_mtime < cutoff_ts:
                        if not dry_run:
                            fp.unlink(missing_ok=True)
                        res["removed_files"] += 1
                        res["reclaimed_bytes"] += st.st_size
                except OSError:
                    continue
    return res


def check_snowluma_watermarks(
    snowluma_dir=None,
    qq_warn_bytes=SNOWLUMA_QQ_WARN_BYTES,
    colima_warn_pct=COLIMA_DISK_WARN_PCT,
    check_colima=True,
):
    """Read-only watermark checks for SnowLuma QQ directory and Colima overlay disk."""
    base = Path(snowluma_dir) if snowluma_dir is not None else (Path.home() / ".local/share/peliane-snowluma")
    warnings = []
    qq_dir = base / "persist/config/QQ"
    if qq_dir.is_dir() and not qq_dir.is_symlink():
        qq_bytes = _dir_size_bytes(qq_dir)
        if qq_bytes > int(qq_warn_bytes):
            warnings.append(
                f"SnowLuma QQ dir size {qq_bytes / (1024 * 1024 * 1024):.2f} GiB exceeds "
                f"{qq_warn_bytes / (1024 * 1024 * 1024):.1f} GiB watermark"
            )
    if check_colima:
        try:
            proc = subprocess.run(
                ["colima", "ssh", "--", "df", "-P", "/"],
                capture_output=True,
                text=True,
                timeout=8,
                check=False,
            )
            if proc.returncode == 0:
                lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
                if len(lines) >= 2:
                    parts = lines[1].split()
                    if len(parts) >= 5 and parts[4].endswith("%"):
                        pct = int(parts[4][:-1])
                        if pct > int(colima_warn_pct):
                            warnings.append(
                                f"Colima VM disk usage {pct}% exceeds {int(colima_warn_pct)}% watermark"
                            )
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    return warnings


def run(home, ts, dry_run=False, snowluma_dir=None):
    """Run all safe plugin storage maintenance tasks."""
    archived = archive_old_qq_days(home, ts, dry_run=dry_run)
    dbs = maintain_plugin_dbs(home, dry_run=dry_run)
    snowluma = maintain_snowluma_cache(snowluma_dir=snowluma_dir, ts=ts, dry_run=dry_run)
    warnings = check_host_watermarks(home) + check_snowluma_watermarks(
        snowluma_dir=snowluma_dir, check_colima=(snowluma_dir is None)
    )
    for w in warnings:
        LOG.warning(w)
    return {
        "qq_days": archived,
        "dbs": dbs,
        "snowluma": snowluma,
        "host_warnings": warnings,
    }
