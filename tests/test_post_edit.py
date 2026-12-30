"""Edit Coming up: caption/hashtags/time/thumbnail via Graph, safe replace."""
import os, subprocess, sys, textwrap
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SCRIPT = textwrap.dedent("""
    import asyncio, io, os, re, sqlite3, sys
    os.environ.update(ADMIN_PASSWORD='pw', SECRET_KEY='s'*40,
                      DATABASE_URL='sqlite:///' + os.environ['DBP'],
                      UPLOAD_DIR=os.environ['UPD'], UPLOAD_RESERVE_MB='10')
    sys.path.insert(0, ROOT)
    from PIL import Image
    from starlette.testclient import TestClient
    import app, db, fb
    db.init()
    con = sqlite3.connect(os.environ['DBP'])
    con.execute("INSERT INTO accounts (id, fb_user_id, name, token_enc, connected_at, problem) VALUES (1,'1','Dave','x',CURRENT_TIMESTAMP,'')")
    # token_enc must decrypt: use app.enc
    con.execute("UPDATE accounts SET token_enc=? WHERE id=1", (app.enc('tok'),))
    con.execute("INSERT INTO pages (id, fb_page_id, account_id, name, picture, token_enc, slots, tags, active, gone)"
                " VALUES (1,'2',1,'Mang David','',?,'19:00','',1,0)", (app.enc('tok'),))
    con.execute("INSERT INTO posts (id,page_id,batch,file_name,caption,scheduled_at,ai,status,video_id,thumb_name,error,created_at,replace_of)"
                " VALUES (1,1,'b','old.mp4','old kwento #EvilEye https://collshp.com/dav33d','2026-12-31 11:00:00',1,'scheduled','vid1','','',CURRENT_TIMESTAMP,0)")
    con.commit(); con.close()
    calls = {}
    async def fake_update(vid, tok, desc, when_ts=None):
        calls['update'] = (vid, desc, when_ts); return {}
    async def fake_thumb(vid, tok, path):
        calls['thumb'] = (vid, open(path,'rb').read()[:2]); return None
    fb.update_video, fb.set_thumbnail = fake_update, fake_thumb
    app.spawn = lambda coro: coro.close()
    with TestClient(app.app, raise_server_exceptions=False) as c:
        r = c.get('/login'); csrf = re.search(r'name="csrf" value="([^"]+)"', r.text).group(1)
        assert c.post('/login', data={'password':'pw','csrf':csrf}, follow_redirects=False).status_code == 303
        r = c.get('/'); assert 'Change thumbnail' in r.text and 'class="thumbfield" hidden' in r.text and 'class="replacefield" hidden' in r.text, r.text[:500]
        # .editbox label{display:grid} must not override hidden (Dave screenshot bug)
        assert '[hidden]{display:none!important}' in r.text
        assert r.text.count('aria-expanded="false"') >= 2
        csrf = re.search(r'name="csrf" value="([^"]+)"', r.text).group(1)
        buf = io.BytesIO(); Image.new('RGB',(600,900),(9,9,9)).save(buf,'WEBP')
        r = c.post('/posts/edit', data={'csrf':csrf,'id':'1','caption':'new kwento https://collshp.com/dav33d',
                   'hashtags':'#EvilEye #kwento','at':'2027-01-02T19:00'},
                   files={'thumb':('preview.webp', buf.getvalue(), 'image/webp')}, follow_redirects=False)
        assert r.status_code == 303, r.text
        assert calls['update'][0] == 'vid1' and '#EvilEye #kwento' in calls['update'][1]
        assert calls['thumb'] == ('vid1', bytes([255,216])), calls   # WEBP -> JPEG sent to FB
        con = sqlite3.connect(os.environ['DBP'])
        row = con.execute("SELECT caption, scheduled_at, thumb_name FROM posts WHERE id=1").fetchone(); con.close()
        assert 'new kwento' in row[0] and '2027-01-02' in str(row[1]) and row[2].endswith('.jpg'), row
        # Facebook refuses -> nothing changes locally
        async def refuse(vid, tok, desc, when_ts=None): raise fb.FBError('no edit')
        fb.update_video = refuse
        r = c.post('/posts/edit', data={'csrf':csrf,'id':'1','caption':'bad','hashtags':'','at':'2027-01-03T19:00'},
                   follow_redirects=False)
        con = sqlite3.connect(os.environ['DBP'])
        row = con.execute("SELECT caption FROM posts WHERE id=1").fetchone(); con.close()
        assert 'new kwento' in row[0], row
    # safe replace: new sends OK -> old deleted+canceled; (mock reel flow)
    async def fake_start(pid, tok): return 'vid2', 'http://x'
    async def fake_upload(url, tok, path, size): return None
    async def fake_finish(pid, tok, vid, desc, when, ai): return {}
    deleted = []
    async def fake_delete(vid, tok): deleted.append(vid)
    fb.reel_start, fb.reel_upload, fb.reel_finish, fb.delete_video = fake_start, fake_upload, fake_finish, fake_delete
    con = sqlite3.connect(os.environ['DBP'])
    con.execute("INSERT INTO posts (id,page_id,batch,file_name,caption,scheduled_at,ai,status,video_id,thumb_name,error,created_at,replace_of)"
                " VALUES (2,1,'b2','new.mp4','new','2027-01-02 11:00:00',1,'waiting','','','',CURRENT_TIMESTAMP,1)")
    con.commit(); con.close()
    path = os.path.join(os.environ['UPD'], 'new.mp4'); open(path,'wb').write(b'x'*10)
    asyncio.run(app._send(path, 10, [2], ''))
    con = sqlite3.connect(os.environ['DBP'])
    rows = dict(con.execute("SELECT id,status FROM posts").fetchall()); con.close()
    assert rows[2] == 'scheduled' and rows[1] == 'canceled' and deleted == ['vid1'], (rows, deleted)
    print('ok')
""").replace("ROOT", repr(ROOT))

def test_post_edit_and_replace(tmp_path):
    env = {**os.environ, "DBP": str(tmp_path/"t.db"), "UPD": str(tmp_path/"up")}
    r = subprocess.run([sys.executable, "-c", SCRIPT], env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-3000:] + r.stdout[-1000:]
    assert "ok" in r.stdout
