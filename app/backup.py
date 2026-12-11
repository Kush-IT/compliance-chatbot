"""S7-2: backups of everything that cannot be rebuilt from the source PDFs.

  python -m app.backup                      make a backup now (BACKUP_DIR, default D:\\compliance-bot\\backups)
  python -m app.backup list                 list backups
  python -m app.backup restore <folder>     show what a restore would do
  python -m app.backup restore <folder> --yes   restore it (current data is first moved aside, not deleted)

Saved: every database table (as JSON, and as a pg_dump file when PostgreSQL is used), and the folders
data/knowledge, data/register, data/site_index (saved pages and quarantine), data/manual, data/updates and
data/logs. Not saved, because they are rebuilt from those: data/chroma (python -m app.rag.index), data/laws
(python -m app.laws.index) and data/models (downloaded again). The newest KEEP backups are kept.
The daily update job makes one backup at the end of each run. Put BACKUP_DIR on another drive or a USB disk
to survive a disk failure.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
from datetime import date, datetime
from pathlib import Path

from sqlalchemy import Date, DateTime, delete, insert, select
from sqlalchemy.engine import make_url

from app.config import REPO_DIR, settings
from app.facts.db import get_engine, metadata

DATA = REPO_DIR / "data"
FOLDERS = ["knowledge", "register", "site_index", "manual", "updates", "logs"]
BACKUP_DIR = Path(os.getenv("BACKUP_DIR", str(REPO_DIR / "backups")))
KEEP = int(os.getenv("BACKUP_KEEP", "14"))
PG_DUMP = Path(r"C:\Program Files\PostgreSQL\16\bin\pg_dump.exe")


def _json_default(v):
    return v.isoformat() if hasattr(v, "isoformat") else str(v)


def export_tables(engine) -> dict:
    out = {}
    with engine.connect() as conn:
        for table in metadata.sorted_tables:
            out[table.name] = [dict(r._mapping) for r in conn.execute(select(table))]
    return out


def import_tables(engine, tables: dict) -> dict:
    """Replace every table's rows with the backup's, in one transaction."""
    counts = {}
    with engine.begin() as conn:
        for table in reversed(metadata.sorted_tables):
            conn.execute(delete(table))
        for table in metadata.sorted_tables:
            rows = tables.get(table.name, [])
            for row in rows:
                for col in table.columns:
                    v = row.get(col.name)
                    if isinstance(v, str) and isinstance(col.type, DateTime):
                        row[col.name] = datetime.fromisoformat(v)
                    elif isinstance(v, str) and isinstance(col.type, Date):
                        row[col.name] = date.fromisoformat(v[:10])
            if rows:
                conn.execute(insert(table), [{c.name: r.get(c.name) for c in table.columns} for r in rows])
            counts[table.name] = len(rows)
    _reset_sequences(engine)
    return counts


def _reset_sequences(engine) -> None:
    """PostgreSQL: new rows after a restore must not reuse restored ids."""
    if engine.dialect.name != "postgresql":
        return
    from sqlalchemy import text

    with engine.begin() as conn:
        for table in metadata.sorted_tables:
            col = table.c.get("id")
            if col is not None and col.autoincrement is True:
                conn.execute(text(f"SELECT setval(pg_get_serial_sequence('{table.name}', 'id'), "
                                  f"COALESCE((SELECT MAX(id) FROM {table.name}), 0) + 1, false)"))


def _pg_dump(url: str, target: Path) -> bool:
    u = make_url(url)
    if not u.drivername.startswith("postgresql") or not PG_DUMP.exists():
        return False
    env = {**os.environ, "PGPASSWORD": u.password or ""}  # passed to pg_dump only, never printed
    args = [str(PG_DUMP), "-Fc", "-h", u.host or "localhost", "-p", str(u.port or 5432), "-U", u.username or "postgres",
            "-f", str(target), u.database]
    return subprocess.run(args, env=env, capture_output=True, timeout=600).returncode == 0


def make_backup(engine=None, data: Path = DATA, backup_dir: Path | None = None, keep: int = KEEP,
                db_url: str | None = None, log=print) -> Path:
    engine = engine or get_engine(settings.database_url)
    backup_dir = backup_dir or BACKUP_DIR
    folder = backup_dir / datetime.now().strftime("%Y-%m-%d_%H%M%S")
    folder.mkdir(parents=True)
    tables = export_tables(engine)
    (folder / "tables.json").write_text(json.dumps(tables, default=_json_default, ensure_ascii=False), encoding="utf-8")
    dumped = _pg_dump(db_url or settings.database_url, folder / "compliance.dump") if db_url != "" else False
    files = 0
    with zipfile.ZipFile(folder / "files.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for name in FOLDERS:
            for f in sorted((data / name).rglob("*")) if (data / name).is_dir() else []:
                if f.is_file():
                    z.write(f, f.relative_to(data).as_posix())
                    files += 1
    manifest = {"created": datetime.now().isoformat(timespec="seconds"),
                "tables": {k: len(v) for k, v in tables.items()}, "files": files, "pg_dump": dumped,
                "files_sha256": hashlib.sha256((folder / "files.zip").read_bytes()).hexdigest()}
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    removed = prune(backup_dir, keep)
    size = sum(f.stat().st_size for f in folder.iterdir()) / 1e6
    log(f"Backup {folder} ({size:.1f} MB): {files} files, tables {manifest['tables']}"
        + (", pg_dump" if dumped else "") + (f"; removed {removed} old backup(s)" if removed else ""))
    return folder


def backups(backup_dir: Path | None = None) -> list[Path]:
    d = backup_dir or BACKUP_DIR
    return sorted(p for p in d.iterdir() if (p / "manifest.json").exists()) if d.is_dir() else []


def prune(backup_dir: Path, keep: int) -> int:
    old = backups(backup_dir)[:-keep] if keep > 0 else []
    for p in old:
        shutil.rmtree(p)
    return len(old)


def restore(folder: Path, engine=None, data: Path = DATA, yes: bool = False, log=print) -> dict:
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    if hashlib.sha256((folder / "files.zip").read_bytes()).hexdigest() != manifest["files_sha256"]:
        raise SystemExit("files.zip does not match its checksum: this backup is damaged")
    plan = {"from": manifest["created"], "tables": manifest["tables"], "files": manifest["files"], "folders": FOLDERS}
    if not yes:
        log(f"Would restore the backup of {plan['from']}: tables {plan['tables']}, {plan['files']} files into "
            f"data/{{{','.join(FOLDERS)}}}. Current folders are moved to data/_before-restore-<time>/ first. "
            "Add --yes to do it.")
        return plan
    aside = data / f"_before-restore-{datetime.now():%Y%m%d-%H%M%S}"
    for name in FOLDERS:
        if (data / name).exists():
            aside.mkdir(parents=True, exist_ok=True)
            shutil.move(str(data / name), str(aside / name))
    with zipfile.ZipFile(folder / "files.zip") as z:
        z.extractall(data)
    counts = import_tables(engine or get_engine(settings.database_url),
                          json.loads((folder / "tables.json").read_text(encoding="utf-8")))
    log(f"Restored {manifest['files']} files and tables {counts}. Previous data kept in {aside}. "
        "Now run: python -m app.rag.index, then restart the server (or POST /reload).")
    return {**plan, "restored": counts, "aside": str(aside)}


def main(argv: list[str]) -> None:
    if not argv:
        make_backup()
    elif argv[0] == "list":
        for p in backups():
            m = json.loads((p / "manifest.json").read_text(encoding="utf-8"))
            print(f"{p.name}  {m['files']} files  tables {m['tables']}")
    elif argv[0] == "restore" and len(argv) >= 2:
        folder = Path(argv[1])
        restore(folder if folder.is_absolute() else BACKUP_DIR / folder, yes="--yes" in argv)
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
