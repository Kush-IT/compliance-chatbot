import json

from sqlalchemy import insert, select

from app import backup
from app.facts.db import feedback, site_updates


def test_backup_and_restore_round_trip(tmp_path, engine):
    data, store = tmp_path / "data", tmp_path / "backups"
    (data / "knowledge" / "docs").mkdir(parents=True)
    (data / "knowledge" / "docs" / "epf.md").write_text("Rs 25,000 from 17 Sep 2026", encoding="utf-8")
    (data / "chroma").mkdir()
    (data / "chroma" / "big.bin").write_text("rebuildable")
    with engine.begin() as conn:
        conn.execute(insert(feedback).values(question="q", answer="a", rating=-1))
        conn.execute(insert(site_updates).values(found_on=backup.date(2026, 12, 11), url="https://x", status="approved",
                                                 reviewed_on=backup.date(2026, 12, 11)))
    folder = backup.make_backup(engine, data=data, backup_dir=store, db_url="", log=lambda m: None)
    m = json.loads((folder / "manifest.json").read_text())
    assert m["files"] == 1 and m["tables"]["feedback"] == 1 and "obligations" in m["tables"]

    # things go wrong: the file is edited and the ratings are lost
    (data / "knowledge" / "docs" / "epf.md").write_text("broken")
    with engine.begin() as conn:
        conn.execute(feedback.delete())
    assert backup.restore(folder, engine, data=data, log=lambda m: None)["files"] == 1  # dry run: nothing changes
    assert (data / "knowledge" / "docs" / "epf.md").read_text() == "broken"

    out = backup.restore(folder, engine, data=data, yes=True, log=lambda m: None)
    assert (data / "knowledge" / "docs" / "epf.md").read_text(encoding="utf-8") == "Rs 25,000 from 17 Sep 2026"
    from pathlib import Path
    assert (Path(out["aside"]) / "knowledge" / "docs" / "epf.md").read_text() == "broken"  # moved aside, not deleted
    with engine.connect() as conn:
        assert conn.execute(select(feedback.c.question)).scalar() == "q"
        assert conn.execute(select(site_updates.c.reviewed_on)).scalar() == backup.date(2026, 12, 11)
    assert (data / "chroma" / "big.bin").exists()  # rebuildable folders are left alone


def test_old_backups_are_pruned(tmp_path, engine):
    import time
    for _ in range(3):
        backup.make_backup(engine, data=tmp_path, backup_dir=tmp_path / "b", keep=2, db_url="", log=lambda m: None)
        time.sleep(1.1)
    assert len(backup.backups(tmp_path / "b")) == 2


def test_damaged_backup_is_refused(tmp_path, engine):
    import pytest
    folder = backup.make_backup(engine, data=tmp_path, backup_dir=tmp_path / "b", db_url="", log=lambda m: None)
    (folder / "files.zip").write_bytes(b"junk")
    with pytest.raises(SystemExit):
        backup.restore(folder, engine, data=tmp_path, yes=True)
