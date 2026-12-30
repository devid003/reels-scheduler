"""Chunked upload: 100 MB in pieces, resume after restart, idempotent done, 10 GB ceiling."""
import os, subprocess, sys, textwrap

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SCRIPT = textwrap.dedent("""
    import os, re, sqlite3, sys
    os.environ.update(ADMIN_PASSWORD="pw", SECRET_KEY="test-secret",
                      DATABASE_URL="sqlite:///" + os.environ["DBP"],
                      UPLOAD_DIR=os.environ["UPD"], UPLOAD_RESERVE_MB="10")
    sys.path.insert(0, ROOT)
    from starlette.testclient import TestClient
    import app, db
    app.spawn = lambda coro: coro.close()          # don't actually send to Facebook
    SIZE = 100 * 1024 * 1024                        # Dave's ~100 MB Mang David video
    block = bytes(range(256)) * 16384               # 4 MB chunk pattern
    with TestClient(app.app, raise_server_exceptions=False) as c:
        r = c.get('/login')
        csrf = re.search(r'name="csrf" value="([^"]+)"', r.text).group(1)
        assert c.post('/login', data={'password': 'pw', 'csrf': csrf},
                      follow_redirects=False).status_code == 303
        r = c.get('/')
        csrf = re.search(r'name="csrf" value="([^"]+)"', r.text).group(1)
        H = {'X-CSRF': csrf}
        assert '10 GB' not in r.text and 'Auto-appended' not in r.text
        # over the 10 GB ceiling -> clear 413; exactly 10 GB -> accepted or honest disk refusal
        r = c.post('/api/upload', json={'name': 'big.mp4', 'size': 11 * 1024**3}, headers=H)
        assert r.status_code == 413 and '10 GB' in r.json()['msg'], r.text
        r = c.post('/api/upload', json={'name': 'big.mp4', 'size': 10 * 1024**3}, headers=H)
        assert r.status_code in (200, 507), r.text
        if r.status_code == 507:
            assert 'GB free' in r.json()['msg']
        key = 'Mang-David-Evil-Eye.mp4|%d|123' % SIZE
        r = c.post('/api/upload', json={'name': 'Mang-David-Evil-Eye.mp4', 'size': SIZE, 'key': key}, headers=H)
        assert r.status_code == 200, r.text
        uid, step = r.json()['id'], r.json()['chunk']
        assert step <= 4 * 1024 * 1024 and r.json()['have'] == 0
        off = 0
        while off < SIZE // 2:                      # first half, then "server restarts"
            n = min(step, SIZE - off)
            r = c.put(f'/api/upload/{uid}?offset={off}', content=block[:n], headers=H)
            assert r.status_code == 200 and r.json()['have'] == off + n, r.text
            off += n
        app.UPLOADS.clear()                         # simulate restart: memory gone, /tmp kept
        r = c.get(f'/api/upload/{uid}/status', headers=H)
        assert r.status_code == 200 and r.json()['have'] == off, r.text
        r = c.post('/api/upload', json={'name': 'Mang-David-Evil-Eye.mp4', 'size': SIZE,
                                        'key': key, 'resume_id': uid}, headers=H)
        assert r.json()['id'] == uid and r.json()['have'] == off and r.json()['resumed'], r.text
        # duplicate chunk (lost response) -> 409 with real offset, no corruption
        r = c.put(f'/api/upload/{uid}?offset=0', content=block, headers=H)
        assert r.status_code == 409 and r.json()['have'] == off
        while off < SIZE:
            n = min(step, SIZE - off)
            r = c.put(f'/api/upload/{uid}?offset={off}', content=block[:n], headers=H)
            assert r.status_code == 200, r.text
            off = r.json()['have']
        assert os.path.getsize(os.path.join(os.environ['UPD'], uid + '.mp4')) == SIZE
        # thumbnail preview.webp auto-converts to JPEG (Facebook rejects WEBP)
        import io as _io
        from PIL import Image as _Image
        _buf = _io.BytesIO(); _Image.new('RGB', (1080, 1920), (200, 30, 90)).save(_buf, 'WEBP')
        r = c.post(f'/api/upload/{uid}/thumb', headers=H,
                   files={'thumb': ('preview.webp', _buf.getvalue(), 'image/webp')})
        assert r.status_code == 200 and r.json()['name'].endswith('.jpg'), r.text
        _stored = open(os.path.join(os.environ['UPD'], uid + '.thumb.jpg'), 'rb').read()
        assert _stored[:2] == bytes([255,216]) and len(_stored) <= 2 * 1024 * 1024
        # seed Mang David page, schedule Dec 31 7:00 PM, done twice -> one post only
        con = sqlite3.connect(os.environ['DBP'])
        con.execute("INSERT INTO accounts (id, fb_user_id, name, token_enc, connected_at, problem) VALUES (1,'1','Dave','x',CURRENT_TIMESTAMP,'')")
        con.execute("INSERT INTO pages (id, fb_page_id, account_id, name, picture, token_enc,"
                    " slots, tags, active, gone) VALUES (1,'2',1,'Mang David','','x','19:00','',1,0)")
        con.commit(); con.close()
        body = {'caption': 'kwento https://collshp.com/dav33d?linkId=49219643&view=storefront',
                'pages': [1], 'when': 'at', 'at': '2026-12-31T19:00', 'ai': True}
        r1 = c.post(f'/api/upload/{uid}/done', json=body, headers=H)
        r2 = c.post(f'/api/upload/{uid}/done', json=body, headers=H)   # lost-response retry
        assert r1.status_code == 200 and r1.json()['ok'], r1.text
        assert r2.json()['ids'] == r1.json()['ids'], (r1.text, r2.text)
        assert 'Mang David' in r1.json()['plan'][0]['page']
        con = sqlite3.connect(os.environ['DBP'])
        rows = con.execute("SELECT caption, thumb_name, scheduled_at FROM posts").fetchall()
        con.close()
        assert len(rows) == 1 and 'collshp.com/dav33d' in rows[0][0] and rows[0][1].endswith('.jpg'), rows
        assert '2026-12-31' in str(rows[0][2]), rows
    print('ok')
""").replace("ROOT", repr(ROOT))


def test_upload_resume_100mb(tmp_path):
    env = {**os.environ, "DBP": str(tmp_path / "t.db"), "UPD": str(tmp_path / "up")}
    r = subprocess.run([sys.executable, "-c", SCRIPT], env=env,
                       capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr[-3000:] + r.stdout[-1000:]
    assert "ok" in r.stdout
