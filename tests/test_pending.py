"""Pending FB+YT counts shown in Coming up."""
import os, re, subprocess, sys, textwrap

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SCRIPT = textwrap.dedent("""
    import os, re, sys
    os.environ.update(ADMIN_PASSWORD='pw', SECRET_KEY='test-secret')
    sys.path.insert(0, ROOT)
    import db
    db.init()
    with db.Session.begin() as s:
        for st in ('waiting', 'sending', 'scheduled', 'posted', 'failed'):
            s.add(db.Post(page_id=1, file_name='a.mp4', status=st))
        for st in ('waiting', 'scheduled', 'posted', 'canceled'):
            s.add(db.YTPost(channel_id=1, title='t', status=st))
    assert db.pending_counts() == {'fb': 3, 'yt': 2, 'total': 5}, db.pending_counts()
    from starlette.testclient import TestClient
    import app
    with TestClient(app.app, raise_server_exceptions=False) as c:
        csrf = re.search(r'name="csrf" value="([^"]+)"', c.get('/login').text).group(1)
        c.post('/login', data={'password': 'pw', 'csrf': csrf}, follow_redirects=False)
        r = c.get('/')
        assert r.status_code == 200
        assert '5 pending' in r.text and 'FB + YT pending' in r.text
        assert re.search(r'Facebook</small><b>3</b>', r.text)
        assert re.search(r'YouTube</small><b>2</b>', r.text)
    print('ok')
""").replace("ROOT", repr(ROOT))


def test_pending_counts(tmp_path):
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{tmp_path/'p.db'}"}
    r = subprocess.run([sys.executable, "-c", SCRIPT], env=env,
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-3000:]
    assert "ok" in r.stdout
