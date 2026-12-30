"""Pending uploads cards + Posted below (FB+YT) on Dav3sss queue."""
import os, subprocess, sys, textwrap

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SCRIPT = textwrap.dedent("""
    import datetime as dt, os, re, sys
    os.environ.update(ADMIN_PASSWORD='pw', SECRET_KEY='s')
    sys.path.insert(0, ROOT)
    import db
    db.init()
    now = db.utcnow()
    with db.Session.begin() as s:
        s.add(db.Page(id=1, fb_page_id='111', account_id=1, name='Mang David'))
        s.add(db.YTChannel(id=1, yt_channel_id='UC1', name='Mega Editzzzz'))
        s.add(db.Post(page_id=1, file_name='a.mp4', caption='Pending FB kwento #kwento',
                      status='scheduled', scheduled_at=now + dt.timedelta(days=1), video_id='123'))
        s.add(db.Post(page_id=1, file_name='b.mp4', caption='Posted FB kwento',
                      status='posted', scheduled_at=now - dt.timedelta(hours=2), video_id='456'))
        s.add(db.YTPost(channel_id=1, title='Pending YT video', status='scheduled',
                        scheduled_at=now + dt.timedelta(days=2), video_id='ytpend'))
        s.add(db.YTPost(channel_id=1, title='Posted YT premiere', status='scheduled',
                        scheduled_at=now - dt.timedelta(hours=1), video_id='ytposted'))
        s.add(db.YTPost(channel_id=1, title='Posted YT now', status='posted',
                        sent_at=now, video_id='ytnow'))
    pend = db.pending_uploads(); posted = db.posted_uploads()
    assert [r['title'] for r in pend] == ['Pending FB kwento', 'Pending YT video'], pend
    assert {r['title'] for r in posted} == {'Posted FB kwento', 'Posted YT premiere', 'Posted YT now'}, posted
    assert all(r['status'] == 'posted' for r in posted)
    db.clear_finished()
    assert len(db.posted_uploads()) == 3, 'posted history must survive clear'
    from starlette.testclient import TestClient
    import app
    with TestClient(app.app, raise_server_exceptions=False) as c:
        csrf = re.search(r'name="csrf" value="([^"]+)"', c.get('/login').text).group(1)
        c.post('/login', data={'password': 'pw', 'csrf': csrf}, follow_redirects=False)
        r = c.get('/')
        assert r.status_code == 200, r.text[:500]
        assert 'Pending uploads' in r.text and r.text.count('>PENDING<') == 2
        assert '>Posted<' in r.text and r.text.count('>POSTED<') == 3
        assert r.text.index('Pending uploads') < r.text.index('>Posted<')
        assert 'https://www.facebook.com/reel/456' in r.text
        assert 'https://youtu.be/ytposted' in r.text
        assert 'Edit' in r.text  # FB pending still editable
    print('ok')
""").replace("ROOT", repr(ROOT))


def test_pending_posted(tmp_path):
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{tmp_path}/t.db"}
    r = subprocess.run([sys.executable, "-c", SCRIPT], env=env,
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-3000:]
    assert "ok" in r.stdout
