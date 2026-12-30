"""Prod failure: YT connected but DB save failed on legacy/partial yt_channels.

Simulates legacy schemas: extra NOT NULL columns (unknown to the model),
short varchars, INT (non-autoincrement) primary key, missing columns.
save_yt_channel must self-heal via migration + raw fallback insert.
"""
import os, subprocess, sys, textwrap

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SCRIPT = textwrap.dedent("""
    import datetime as dt, os, sqlite3, sys
    os.environ.update(ADMIN_PASSWORD="x", SECRET_KEY="x",
                      DATABASE_URL="sqlite:///" + __DB__)
    sys.path.insert(0, __ROOT__)
    # Legacy table: unknown NOT NULL cols, tiny varchars, id with no
    # autoincrement (INT PRIMARY KEY), most model columns missing.
    sqlite3.connect(__DB__).execute('''
        CREATE TABLE yt_channels (
            id INT PRIMARY KEY NOT NULL,
            yt_channel_id VARCHAR(10) NOT NULL,
            name VARCHAR(5) NOT NULL,
            legacy_flag INTEGER NOT NULL,
            legacy_note VARCHAR(20) NOT NULL,
            legacy_when DATETIME NOT NULL,
            legacy_ratio FLOAT NOT NULL)''')
    import db
    db.init()
    exp = db.utcnow() + dt.timedelta(hours=1)
    row = {'channel_id': 'UCtoniki123456', 'name': 'toniki-long-name',
           'handle': '@toniki', 'picture': 'https://x/' + 'p' * 700,
           'uploads_playlist': 'UU1'}
    ch, new, has = db.save_yt_channel(row, 'acc-enc', 'ref-enc', exp)
    assert new and has and ch.id is not None, (new, has, ch)
    assert ch.refresh_enc == 'ref-enc'
    # reconnect updates same row, keeps refresh when Google sends none
    ch2, new2, has2 = db.save_yt_channel(row, 'acc2', '', exp)
    assert not new2 and has2 and ch2.id == ch.id and ch2.refresh_enc == 'ref-enc'
    assert len(db.list_yt_channels()) == 1
    # safe error code: no message/params leak
    class Orig(Exception):
        pgcode = '23502'
    class Wrap(Exception):
        orig = Orig('secret-token-value')
    assert db.db_error_code(Wrap()) == 'DB-23502'
    assert 'secret' not in db.db_error_code(Wrap())
    print('OK')
""")


def test_yt_legacy_save(tmp_path):
    script = SCRIPT.replace("__DB__", repr(str(tmp_path / "t.db"))).replace("__ROOT__", repr(ROOT))
    r = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "OK" in r.stdout
