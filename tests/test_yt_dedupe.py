"""YouTube dedupe: reconnect updates one row, duplicates collapse, refresh kept."""
import datetime as dt, os, sqlite3, subprocess, sys, textwrap

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SCRIPT = textwrap.dedent("""
    import datetime as dt, os, sys
    os.environ.update(ADMIN_PASSWORD='pw', SECRET_KEY='s', DATABASE_URL='sqlite:///' + DB)
    sys.path.insert(0, ROOT)
    import sqlite3
    sqlite3.connect(DB).execute(
        'CREATE TABLE yt_channels (id INTEGER PRIMARY KEY, yt_channel_id VARCHAR(60))')
    import db
    db.init()  # legacy table: no unique constraint, columns added in place
    exp = db.utcnow() + dt.timedelta(hours=1)
    row = {'channel_id': 'UCtoniki', 'name': 'toniki', 'handle': '@toniki',
           'picture': '', 'uploads_playlist': 'UU1'}
    # first connect: Google sent no refresh token -> flagged, has_refresh False
    ch, new, has = db.save_yt_channel(row, 'acc1', '', exp)
    assert new and not has and 'No refresh token' in ch.problem
    # reconnect with refresh token -> same row updated, problem cleared
    ch2, new2, has2 = db.save_yt_channel(row, 'acc2', 'ref1', exp)
    assert not new2 and has2 and ch2.id == ch.id and ch2.problem == ''
    # reconnect again, Google sends none -> old refresh kept, still one row
    ch3, _, has3 = db.save_yt_channel(row, 'acc3', '', exp)
    assert has3 and ch3.refresh_enc == 'ref1' and len(db.list_yt_channels()) == 1
    # simulate legacy duplicates (no unique constraint): insert raw dupes
    with db.Session.begin() as s:
        s.add(db.YTChannel(yt_channel_id='UCtoniki', name='toniki', handle='@toniki',
                           refresh_enc='', connected_at=db.utcnow()))
        s.add(db.YTChannel(yt_channel_id='UCother', name='Other', handle='@other',
                           refresh_enc='refX', connected_at=db.utcnow()))
        s.add(db.YTPost(channel_id=999, title='x'))  # unrelated, untouched
    # display list dedupes even before cleanup; only connected channels show
    chans = db.list_yt_channels()
    assert [c.yt_channel_id for c in chans] == ['UCother', 'UCtoniki'], chans
    assert [c for c in chans if c.yt_channel_id == 'UCtoniki'][0].refresh_enc == 'ref1'
    # cleanup removes the dupe, keeps keeper with refresh token
    assert db.dedupe_yt_channels() == 1
    assert len(db.list_yt_channels()) == 2
    # subtitle gone from template
    tpl = open(os.path.join(ROOT, 'templates/youtube.html')).read()
    assert 'Connect channels, upload/schedule' not in tpl
    print('OK')
""")


def test_yt_dedupe(tmp_path):
    script = SCRIPT.replace("DB", repr(str(tmp_path / "t.db"))).replace("ROOT", repr(ROOT))
    r = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "OK" in r.stdout
