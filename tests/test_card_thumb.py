"""Pending/Posted cards: actual uploaded thumbnail + compact height."""
import os, subprocess, sys, textwrap

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SCRIPT = textwrap.dedent("""
    import base64, datetime as dt, io, os, re, sys
    os.environ.update(ADMIN_PASSWORD='pw', SECRET_KEY='s')
    sys.path.insert(0, ROOT)
    from PIL import Image
    import app, db
    # preview helper: small base64 jpeg
    buf = io.BytesIO(); Image.new('RGB', (900, 1600), (200, 30, 90)).save(buf, 'JPEG')
    prev = app.thumb_preview_b64(buf.getvalue())
    raw = base64.b64decode(prev)
    assert raw[:2] == b'\\xff\\xd8' and len(raw) < 60000
    with Image.open(io.BytesIO(raw)) as im:
        assert max(im.size) <= 480
    db.init()
    now = db.utcnow()
    with db.Session.begin() as s:
        s.add(db.Page(id=1, fb_page_id='111', account_id=1, name='Mang David',
                      picture='https://example.com/avatar.jpg'))
        s.add(db.YTChannel(id=1, yt_channel_id='UC1', name='Mega Editzzzz'))
        s.add(db.Post(page_id=1, file_name='a.mp4', caption='Pending with thumb ' + 'x'*300,
                      status='scheduled', scheduled_at=now + dt.timedelta(days=1),
                      video_id='123', thumb_data=prev))
        s.add(db.Post(page_id=1, file_name='b.mp4', caption='Pending no thumb',
                      status='scheduled', scheduled_at=now + dt.timedelta(days=1), video_id='124'))
        s.add(db.YTPost(channel_id=1, title='YT posted', status='posted', sent_at=now, video_id='abc123'))
    pend = db.pending_uploads(); posted = db.posted_uploads()
    assert pend[0]['thumb'].startswith('data:image/jpeg;base64,'), pend[0]
    assert pend[1]['thumb'] == '' and pend[1]['pic'].endswith('avatar.jpg')
    assert posted[0]['thumb'] == 'https://i.ytimg.com/vi/abc123/hqdefault.jpg'
    from starlette.testclient import TestClient
    with TestClient(app.app, raise_server_exceptions=False) as c:
        csrf = re.search(r'name="csrf" value="([^"]+)"', c.get('/login').text).group(1)
        c.post('/login', data={'password': 'pw', 'csrf': csrf}, follow_redirects=False)
        r = c.get('/')
        assert r.status_code == 200, r.text[:500]
        assert 'data:image/jpeg;base64,' in r.text          # uploaded thumbnail on card
        assert 'https://example.com/avatar.jpg' in r.text   # fallback page avatar
        assert 'i.ytimg.com/vi/abc123' in r.text            # YT cover
        assert '-webkit-line-clamp:2' in r.text             # caption truncated 2 lines
        assert 'height:104px' in r.text                     # compact thumb
    print('ok')
""").replace("ROOT", repr(ROOT))


def test_card_thumb(tmp_path):
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{tmp_path}/t.db"}
    r = subprocess.run([sys.executable, "-c", SCRIPT], env=env,
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-3000:]
    assert "ok" in r.stdout
