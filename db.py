"""Database for the Reels Scheduler: connected Facebook accounts, their Pages, and scheduled posts."""
import datetime as dt
import logging
import os
import re

from sqlalchemy import (BigInteger, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint,
                        create_engine, func, inspect, select, text)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)


def _url() -> str:
    url = os.getenv("DATABASE_URL", "").strip() or "sqlite:///scheduler.db"
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg2://" + url[len("postgresql://"):]
    return url


log = logging.getLogger("db")
engine = create_engine(_url(), pool_pre_ping=True, pool_recycle=280, future=True)
Session = sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")


class Account(Base):
    """A Facebook account that was connected (it gives access to the Pages it manages)."""
    __tablename__ = "accounts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    fb_user_id: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    token_enc: Mapped[str] = mapped_column(Text, default="")
    connected_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    problem: Mapped[str] = mapped_column(String(300), default="")


class Page(Base):
    __tablename__ = "pages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    fb_page_id: Mapped[str] = mapped_column(String(40), unique=True)
    account_id: Mapped[int] = mapped_column(Integer, index=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    picture: Mapped[str] = mapped_column(String(600), default="")
    token_enc: Mapped[str] = mapped_column(Text, default="")
    slots: Mapped[str] = mapped_column(String(300), default="08:00, 12:00, 19:00")
    tags: Mapped[str] = mapped_column(String(500), default="")
    active: Mapped[bool] = mapped_column(default=True)
    gone: Mapped[bool] = mapped_column(default=False)          # no longer returned by Facebook for any account


class Post(Base):
    """One Reel for one Page."""
    __tablename__ = "posts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    page_id: Mapped[int] = mapped_column(Integer, index=True)
    batch: Mapped[str] = mapped_column(String(40), index=True, default="")
    file_name: Mapped[str] = mapped_column(String(200), default="")
    caption: Mapped[str] = mapped_column(Text, default="")
    scheduled_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True, index=True)   # UTC; None = post now
    ai: Mapped[bool] = mapped_column(default=True)
    status: Mapped[str] = mapped_column(String(20), default="waiting", index=True)
    # waiting -> sending -> scheduled -> posted   (or failed / canceled)
    video_id: Mapped[str] = mapped_column(String(40), default="")
    thumb_name: Mapped[str] = mapped_column(String(200), default="")   # custom cover photo file, if any
    thumb_data: Mapped[str] = mapped_column(Text, default="", server_default="")          # small base64 JPEG preview for cards
    thumb_url: Mapped[str] = mapped_column(String(600), default="", server_default="")    # cover URL fetched from Facebook
    replace_of: Mapped[int] = mapped_column(Integer, default=0)         # old post id to cancel after this sends OK
    error: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow, index=True)
    sent_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    checked_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)


class StatDay(Base):
    """One day of a Page's insights from Facebook (our copy, refreshed every few hours)."""
    __tablename__ = "stat_days"
    __table_args__ = (UniqueConstraint("page_id", "day"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    page_id: Mapped[int] = mapped_column(Integer, index=True)
    day: Mapped[str] = mapped_column(String(10))               # YYYY-MM-DD, Facebook's day
    views: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    viewers: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    video_views: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    engagements: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    follows: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    earn_micros: Mapped[int | None] = mapped_column(BigInteger, nullable=True)   # 1,000,000 = 1.00
    currency: Mapped[str] = mapped_column(String(3), default="")


class PageHealth(Base):
    """A Page's standing with Facebook (violations, restrictions) and what we could or couldn't read."""
    __tablename__ = "page_health"
    page_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    status: Mapped[str] = mapped_column(String(20), default="")     # ok / warning / restricted / suspended; "" = unknown
    detail: Mapped[str] = mapped_column(Text, default="")           # JSON: violations, restrictions, recommended_actions
    status_note: Mapped[str] = mapped_column(String(300), default="")
    stats_note: Mapped[str] = mapped_column(String(300), default="")
    earn_note: Mapped[str] = mapped_column(String(300), default="")
    checked_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)


class ReelStat(Base):
    """Lifetime numbers for one Reel on a Page."""
    __tablename__ = "reel_stats"
    video_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    page_id: Mapped[int] = mapped_column(Integer, index=True)
    title: Mapped[str] = mapped_column(String(300), default="")
    url: Mapped[str] = mapped_column(String(400), default="")
    created: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    plays: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    reach: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    avg_ms: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    likes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    social: Mapped[int | None] = mapped_column(BigInteger, nullable=True)    # comments + shares
    follows: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    checked_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)


class YTChannel(Base):
    """A connected YouTube channel (one Google OAuth grant can be re-connected to refresh tokens)."""
    __tablename__ = "yt_channels"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    yt_channel_id: Mapped[str] = mapped_column(String(60), unique=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    handle: Mapped[str] = mapped_column(String(120), default="")
    picture: Mapped[str] = mapped_column(String(600), default="")
    uploads_playlist: Mapped[str] = mapped_column(String(80), default="")
    access_enc: Mapped[str] = mapped_column(Text, default="")
    refresh_enc: Mapped[str] = mapped_column(Text, default="")
    expires_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    problem: Mapped[str] = mapped_column(String(300), default="")
    connected_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)


class YTPost(Base):
    """One video uploaded/scheduled to one YouTube channel from here."""
    __tablename__ = "yt_posts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    channel_id: Mapped[int] = mapped_column(Integer, index=True)
    file_name: Mapped[str] = mapped_column(String(200), default="")
    title: Mapped[str] = mapped_column(String(200), default="")
    scheduled_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)  # UTC publishAt
    privacy: Mapped[str] = mapped_column(String(20), default="private")
    ai: Mapped[bool] = mapped_column(default=True)
    status: Mapped[str] = mapped_column(String(20), default="waiting", index=True)
    video_id: Mapped[str] = mapped_column(String(40), default="")
    thumb_data: Mapped[str] = mapped_column(Text, default="", server_default="")          # small base64 JPEG preview for cards
    thumb_url: Mapped[str] = mapped_column(String(600), default="", server_default="")
    error: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow, index=True)
    sent_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)


def _ensure_column(table: str, col: str, ddl: str) -> None:
    """Add a column to an existing table if it's not there yet (safe, non-destructive)."""
    try:
        cols = {c["name"] for c in inspect(engine).get_columns(table)}
    except Exception:
        return
    if col not in cols:
        try:
            with engine.begin() as conn:
                conn.execute(text(f'ALTER TABLE "{table}" ADD COLUMN "{col}" {ddl}'))
        except Exception:
            # Another worker may have added it first; re-check before giving up.
            cols = {c["name"] for c in inspect(engine).get_columns(table)}
            if col not in cols:
                raise


def _ensure_all_columns() -> None:
    """Upgrade pre-YouTube / partial databases in place.

    create_all() creates missing tables (yt_channels/yt_posts on an old DB)
    but never adds columns to a table that already exists, so a partial or
    older table would make every query touching the new column 500.
    Added columns are nullable with a simple default, so existing rows survive.
    """
    insp = inspect(engine)
    existing = set(insp.get_table_names())
    for table in Base.metadata.sorted_tables:
        if table.name not in existing:
            continue
        have = {c["name"] for c in insp.get_columns(table.name)}
        for col in table.columns:
            if col.name in have or col.primary_key:
                continue
            ddl = col.type.compile(dialect=engine.dialect)
            default = getattr(col.default, "arg", None) if col.default is not None else None
            if isinstance(default, bool):
                ddl += " DEFAULT " + ("TRUE" if default else "FALSE")
            elif isinstance(default, (int, float)):
                ddl += f" DEFAULT {default}"
            elif isinstance(default, str):
                ddl += " DEFAULT '" + default.replace("'", "''") + "'"
            _ensure_column(table.name, col.name, ddl)
    _harden_legacy_columns()


def _harden_legacy_columns() -> None:
    """Fix legacy/partial prod tables that break inserts (Postgres):
    NOT NULL columns the model treats as optional/defaulted, varchar columns
    shorter than the model (token/name truncation errors), and integer PKs
    with no sequence/default (id NOT NULL violation on insert)."""
    if engine.dialect.name != "postgresql":
        return
    insp = inspect(engine)
    existing = set(insp.get_table_names())
    for table in Base.metadata.sorted_tables:
        if table.name not in existing:
            continue
        cols = {c["name"]: c for c in insp.get_columns(table.name)}
        stmts = []
        for col in table.columns:
            have = cols.get(col.name)
            if have is None:
                continue
            if not have["nullable"] and (col.nullable or col.default is not None) and not col.primary_key:
                stmts.append(f'ALTER TABLE "{table.name}" ALTER COLUMN "{col.name}" DROP NOT NULL')
            want_len = getattr(col.type, "length", None)
            have_len = getattr(have["type"], "length", None)
            if isinstance(col.type, Text) and have_len:
                stmts.append(f'ALTER TABLE "{table.name}" ALTER COLUMN "{col.name}" TYPE TEXT')
            elif want_len and have_len and have_len < want_len:
                stmts.append(f'ALTER TABLE "{table.name}" ALTER COLUMN "{col.name}" TYPE VARCHAR({want_len})')
            if col.primary_key and isinstance(col.type, Integer) and not have.get("default") \
                    and not have.get("autoincrement"):
                seq = f"{table.name}_{col.name}_seq"
                stmts.append(f'CREATE SEQUENCE IF NOT EXISTS "{seq}" OWNED BY "{table.name}"."{col.name}"')
                stmts.append("SELECT setval(\'\"" + seq + "\"\', COALESCE((SELECT MAX(\"" + col.name + "\") FROM \"" + table.name + "\"), 0) + 1, false)")
                stmts.append(f'ALTER TABLE "{table.name}" ALTER COLUMN "{col.name}" SET DEFAULT nextval(\'"{seq}"\')')
        for stmt in stmts:
            try:
                with engine.begin() as conn:
                    conn.execute(text(stmt))
            except Exception as e:  # best effort; save fallback still covers inserts
                log.warning("legacy migration skipped (%s): %s", db_error_code(e), stmt.split(" ALTER ")[0])


def db_error_code(e: BaseException) -> str:
    """Safe short code for flash/logs: SQLSTATE when present, else class name.
    Never includes message text, params, tokens or connection strings."""
    orig = getattr(e, "orig", None)
    state = getattr(orig, "pgcode", None) or getattr(orig, "sqlstate", None)
    if state and re.fullmatch(r"[0-9A-Z]{5}", str(state)):
        return f"DB-{state}"
    name = type(orig or e).__name__
    return "DB-" + re.sub(r"[^A-Za-z0-9]", "", name)[:24]


def _log_db_error(where: str, e: BaseException) -> str:
    code = db_error_code(e)
    orig = getattr(e, "orig", None)
    detail = ""
    diag = getattr(orig, "diag", None)
    for attr in ("constraint_name", "column_name", "table_name"):
        val = getattr(diag, attr, None)
        if val and re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", str(val)):
            detail += f" {attr}={val}"
    log.error("%s failed code=%s type=%s%s", where, code, type(orig or e).__name__, detail)
    return code


def init() -> None:
    Base.metadata.create_all(engine)
    _ensure_all_columns()
    try:
        dedupe_yt_channels()
    except Exception:
        pass  # never block startup; list_yt_channels still dedupes for display


def _yt_keeper(rows: list):
    """Best row to keep among duplicates of one channel: has a refresh token,
    then newest connected_at, then highest id."""
    return max(rows, key=lambda r: (bool(r.refresh_enc), r.connected_at or dt.datetime.min, r.id))


def dedupe_yt_channels() -> int:
    """Collapse duplicate yt_channels rows (same yt_channel_id) into one.

    Older/partial DBs may lack the unique constraint, so reconnects could
    insert a fresh row each time and the YouTube tab showed the same channel
    many times. Keeps the newest row with a valid refresh token, carries over
    any refresh token/access from the duplicates, re-points queued uploads to
    the keeper, and deletes the rest. Returns rows removed.
    """
    removed = 0
    with Session.begin() as s:
        groups: dict = {}
        for ch in s.scalars(select(YTChannel)):
            if ch.yt_channel_id:
                groups.setdefault(ch.yt_channel_id, []).append(ch)
        for rows in groups.values():
            if len(rows) < 2:
                continue
            keep = _yt_keeper(rows)
            for dup in rows:
                if dup is keep:
                    continue
                if not keep.refresh_enc and dup.refresh_enc:
                    keep.refresh_enc = dup.refresh_enc
                if not keep.access_enc and dup.access_enc:
                    keep.access_enc, keep.expires_at = dup.access_enc, dup.expires_at
                for post in s.scalars(select(YTPost).where(YTPost.channel_id == dup.id)):
                    post.channel_id = keep.id
                s.delete(dup)
                removed += 1
    return removed


# ---------- settings ----------
def get_setting(key: str, default: str = "") -> str:
    with Session() as s:
        row = s.get(Setting, key)
        return row.value if row else default


def set_setting(key: str, value: str) -> None:
    with Session.begin() as s:
        row = s.get(Setting, key)
        if row:
            row.value = value
        else:
            s.add(Setting(key=key, value=value))


# ---------- accounts and pages ----------
def save_account(fb_user_id: str, name: str, token_enc: str, pages: list) -> tuple:
    """pages: [{fb_page_id, name, picture, token_enc}]. Returns (account, new_pages, updated_pages)."""
    with Session.begin() as s:
        acc = s.scalars(select(Account).where(Account.fb_user_id == fb_user_id)).first()
        if acc is None:
            acc = Account(fb_user_id=fb_user_id)
            s.add(acc)
        acc.name, acc.token_enc, acc.connected_at, acc.problem = name[:200], token_enc, utcnow(), ""
        s.flush()
        new = upd = 0
        for p in pages:
            row = s.scalars(select(Page).where(Page.fb_page_id == p["fb_page_id"])).first()
            if row is None:
                row = Page(fb_page_id=p["fb_page_id"])
                s.add(row)
                new += 1
            else:
                upd += 1
            row.account_id, row.name, row.picture, row.token_enc, row.gone = (
                acc.id, p["name"][:200], p.get("picture", "")[:600], p["token_enc"], False)
        return acc, new, upd


def list_accounts() -> list:
    with Session() as s:
        return list(s.scalars(select(Account).order_by(Account.name)))


def remove_account(acc_id: int) -> None:
    with Session.begin() as s:
        acc = s.get(Account, acc_id)
        if acc:
            for p in s.scalars(select(Page).where(Page.account_id == acc_id)):
                p.token_enc, p.gone = "", True
            s.delete(acc)


def set_account_problem(acc_id: int, msg: str) -> None:
    with Session.begin() as s:
        acc = s.get(Account, acc_id)
        if acc:
            acc.problem = msg[:300]


def list_pages(usable_only: bool = False) -> list:
    with Session() as s:
        q = select(Page).order_by(func.lower(Page.name))
        if usable_only:
            q = q.where(Page.active.is_(True), Page.gone.is_(False), Page.token_enc != "")
        return list(s.scalars(q))


def get_page(pid: int):
    with Session() as s:
        return s.get(Page, pid)


def update_page(pid: int, slots: str, tags: str, active: bool) -> None:
    with Session.begin() as s:
        p = s.get(Page, pid)
        if p:
            p.slots, p.tags, p.active = slots[:300], tags[:500], active


# ---------- posts ----------
def add_posts(rows: list) -> list:
    with Session.begin() as s:
        objs = [Post(**r) for r in rows]
        s.add_all(objs)
        s.flush()
        return [o.id for o in objs]


def get_posts(ids: list) -> list:
    if not ids:
        return []
    with Session() as s:
        return list(s.scalars(select(Post).where(Post.id.in_(ids))))


def update_post(pid: int, **kw) -> None:
    with Session.begin() as s:
        p = s.get(Post, pid)
        if p:
            for k, v in kw.items():
                setattr(p, k, v)


def taken_times(page_id: int) -> set:
    """Times already used on this Page by posts that are still coming."""
    with Session() as s:
        return set(s.scalars(select(Post.scheduled_at).where(
            Post.page_id == page_id, Post.scheduled_at.is_not(None),
            Post.status.in_(("waiting", "sending", "scheduled")))))


def sent_last_day(page_id: int) -> int:
    """Reels sent to Facebook for this Page in the last 24 hours, plus ones waiting to be sent."""
    since = utcnow() - dt.timedelta(hours=24)
    with Session() as s:
        sent = s.scalar(select(func.count()).select_from(Post).where(
            Post.page_id == page_id, Post.sent_at >= since)) or 0
        pending = s.scalar(select(func.count()).select_from(Post).where(
            Post.page_id == page_id, Post.status.in_(("waiting", "sending")))) or 0
        return sent + pending


def upcoming_posts() -> list:
    with Session() as s:
        return list(s.scalars(select(Post).where(Post.status.in_(("waiting", "sending", "scheduled")))
                              .order_by(Post.scheduled_at.is_(None).desc(), Post.scheduled_at, Post.id)))


PENDING_STATUSES = ("waiting", "sending", "scheduled")


def pending_counts() -> dict:
    """Exact pending uploads still coming: Facebook Reels + YouTube videos."""
    with Session() as s:
        fb = s.scalar(select(func.count()).select_from(Post).where(
            Post.status.in_(PENDING_STATUSES))) or 0
        yt = s.scalar(select(func.count()).select_from(YTPost).where(
            YTPost.status.in_(PENDING_STATUSES))) or 0
        return {"fb": fb, "yt": yt, "total": fb + yt}


def strip_thumb_warning(error: str) -> str:
    """Remove a stale "Thumbnail wasn't accepted..." note, keep any other note."""
    e = (error or "").strip()
    if "Thumbnail wasn't accepted" not in e:
        return e
    # Warning is written first; a later note (e.g. replace-cancel problem) follows it.
    m = re.search(r"\s*New video scheduled, but old one could not be removed.*$", e, re.S)
    tail = m.group(0).strip() if m else ""
    head = e[:e.index("Thumbnail wasn't accepted")].strip()
    return " ".join(x for x in (head, tail) if x)[:500]


def is_stale_thumb_warning(error: str) -> bool:
    """Old FB #100 format rejection: thumbnails are normalized to JPEG now,
    so once a cover exists this warning no longer describes the post."""
    e = error or ""
    return "Thumbnail wasn't accepted" in e and ("(#100)" in e or "Invalid image file" in e)


def clear_stale_thumb_warnings() -> int:
    """Auto-clear old #100 thumbnail warnings on posts that have a cover
    (stored preview or cover URL fetched from Facebook/YouTube)."""
    n = 0
    with Session.begin() as s:
        for post in s.scalars(select(Post).where(Post.error.like("%Thumbnail wasn't accepted%"))):
            if is_stale_thumb_warning(post.error) and (post.thumb_data or post.thumb_url):
                post.error = strip_thumb_warning(post.error); n += 1
        for post in s.scalars(select(YTPost).where(YTPost.error.like("%Thumbnail wasn't accepted%"))):
            if is_stale_thumb_warning(post.error) and (post.thumb_data or post.thumb_url or post.video_id):
                post.error = strip_thumb_warning(post.error); n += 1
    return n


def _upload_row(platform, post, owner_name, owner_pic):
    title = (getattr(post, "title", "") or "").strip()
    caption = (getattr(post, "caption", "") or "").strip()
    when = post.scheduled_at or post.sent_at or post.created_at
    link = ""
    if post.video_id:
        link = (f"https://www.facebook.com/reel/{post.video_id}" if platform == "fb"
                else f"https://youtu.be/{post.video_id}")
    thumb = ""
    if getattr(post, "thumb_data", ""):
        thumb = "data:image/jpeg;base64," + post.thumb_data
    elif getattr(post, "thumb_url", ""):
        thumb = post.thumb_url
    elif platform == "yt" and post.video_id:
        thumb = f"https://i.ytimg.com/vi/{post.video_id}/hqdefault.jpg"
    return {"platform": platform, "id": post.id, "owner": owner_name, "pic": owner_pic, "thumb": thumb,
            "video_id": post.video_id or "",
            "title": title or (re.sub(r"\s*#\w+", "", caption.split("\n")[0]).strip()[:120] if caption else post.file_name),
            "caption": caption[:220], "file": post.file_name, "status": post.status,
            "scheduled_at": post.scheduled_at, "when_at": when, "link": link,
            "error": post.error or ""}


def pending_uploads(limit: int = 60) -> list:
    """Pending FB+YT uploads (waiting/sending/scheduled future), soonest first."""
    now = utcnow()
    with Session() as s:
        pages = {p.id: p for p in s.scalars(select(Page))}
        chans = {c.id: c for c in s.scalars(select(YTChannel))}
        rows = [_upload_row("fb", p, pages[p.page_id].name if p.page_id in pages else "(removed Page)",
                            pages[p.page_id].picture if p.page_id in pages else "")
                for p in s.scalars(select(Post).where(Post.status.in_(PENDING_STATUSES)))]
        rows += [_upload_row("yt", p, chans[p.channel_id].name if p.channel_id in chans else "(removed channel)",
                             chans[p.channel_id].picture if p.channel_id in chans else "")
                 for p in s.scalars(select(YTPost).where(YTPost.status.in_(PENDING_STATUSES)))
                 if not (p.status == "scheduled" and p.scheduled_at and p.scheduled_at <= now)]
    rows.sort(key=lambda r: (r["scheduled_at"] is None, r["scheduled_at"] or r["when_at"] or now))
    return rows[:limit]


def posted_uploads(limit: int = 30) -> list:
    """Posted history FB+YT, newest first. YT Premiere past its time counts posted."""
    now = utcnow()
    with Session() as s:
        pages = {p.id: p for p in s.scalars(select(Page))}
        chans = {c.id: c for c in s.scalars(select(YTChannel))}
        rows = [_upload_row("fb", p, pages[p.page_id].name if p.page_id in pages else "(removed Page)",
                            pages[p.page_id].picture if p.page_id in pages else "")
                for p in s.scalars(select(Post).where(Post.status == "posted"))]
        rows += [_upload_row("yt", p, chans[p.channel_id].name if p.channel_id in chans else "(removed channel)",
                             chans[p.channel_id].picture if p.channel_id in chans else "")
                 for p in s.scalars(select(YTPost).where(
                     (YTPost.status == "posted") |
                     ((YTPost.status == "scheduled") & (YTPost.scheduled_at.is_not(None)) &
                      (YTPost.scheduled_at <= now))))]
    for r in rows:
        r["status"] = "posted"
    rows.sort(key=lambda r: r["when_at"] or now, reverse=True)
    return rows[:limit]


def recent_posts(days: int = 7, limit: int = 60) -> list:
    since = utcnow() - dt.timedelta(days=days)
    with Session() as s:
        return list(s.scalars(select(Post).where(Post.status.in_(("posted", "failed", "canceled")),
                                                 Post.created_at >= since)
                              .order_by(Post.created_at.desc()).limit(limit)))


def posts_to_check(limit: int = 15) -> list:
    """Scheduled posts whose time has passed (or 'post now' ones): ask Facebook if they went live."""
    now = utcnow()
    with Session() as s:
        return list(s.scalars(select(Post).where(
            Post.status == "scheduled",
            (Post.scheduled_at.is_(None)) | (Post.scheduled_at <= now - dt.timedelta(minutes=2)),
            (Post.checked_at.is_(None)) | (Post.checked_at <= now - dt.timedelta(minutes=3)))
            .order_by(Post.scheduled_at).limit(limit)))


def stale_sending(minutes: int = 45) -> list:
    since = utcnow() - dt.timedelta(minutes=minutes)
    with Session() as s:
        return list(s.scalars(select(Post).where(Post.status.in_(("waiting", "sending")), Post.created_at < since)))


def clear_finished() -> int:
    from sqlalchemy import delete
    with Session.begin() as s:
        r = s.execute(delete(Post).where(Post.status.in_(("failed", "canceled"))))
        return r.rowcount or 0


# ---------- analytics ----------
STAT_FIELDS = ("views", "viewers", "video_views", "engagements", "follows", "earn_micros", "currency")


def save_stat_days(page_id: int, days: dict) -> None:
    """days: {'YYYY-MM-DD': {field: value}}; only the fields given are changed."""
    if not days:
        return
    with Session.begin() as s:
        have = {r.day: r for r in s.scalars(select(StatDay).where(StatDay.page_id == page_id, StatDay.day.in_(list(days))))}
        for day, vals in days.items():
            row = have.get(day)
            if row is None:
                row = StatDay(page_id=page_id, day=day)
                s.add(row)
            for k, v in vals.items():
                if k in STAT_FIELDS:
                    setattr(row, k, v)


def stat_days(page_ids: list, first_day: str) -> list:
    if not page_ids:
        return []
    with Session() as s:
        q = select(StatDay).where(StatDay.page_id.in_(page_ids), StatDay.day >= first_day).order_by(StatDay.day)
        return list(s.scalars(q))


def latest_stat_day(page_ids: list) -> str:
    if not page_ids:
        return ""
    with Session() as s:
        return s.scalar(select(func.max(StatDay.day)).where(StatDay.page_id.in_(page_ids),
                                                            StatDay.views.is_not(None))) or ""


def save_health(page_id: int, **kw) -> None:
    with Session.begin() as s:
        row = s.get(PageHealth, page_id)
        if row is None:
            row = PageHealth(page_id=page_id)
            s.add(row)
        for k, v in kw.items():
            setattr(row, k, v)


def health_all() -> dict:
    with Session() as s:
        return {h.page_id: h for h in s.scalars(select(PageHealth))}


def save_reels(page_id: int, rows: list) -> None:
    if not rows:
        return
    with Session.begin() as s:
        for r in rows:
            row = s.get(ReelStat, r["video_id"])
            if row is None:
                row = ReelStat(video_id=r["video_id"], page_id=page_id)
                s.add(row)
            for k, v in r.items():
                setattr(row, k, v)


def reels_for(page_id: int, limit: int = 25) -> list:
    with Session() as s:
        q = select(ReelStat).where(ReelStat.page_id == page_id).order_by(ReelStat.created.desc()).limit(limit)
        return list(s.scalars(q))


# ---------- YouTube ----------
def _save_yt_channel_orm(row: dict, access_enc: str, refresh_enc: str, expires_at) -> tuple:
    """Insert/update one channel by yt_channel_id (reconnect updates, never duplicates).

    Keeps the old refresh token if Google didn't send a new one; if neither old
    nor new exists the channel is flagged so the UI tells Dave to reconnect.
    Returns (channel, is_new, has_refresh_token).
    """
    with Session.begin() as s:
        rows = list(s.scalars(select(YTChannel).where(YTChannel.yt_channel_id == row["channel_id"])))
        new = not rows
        if new:
            ch = YTChannel(yt_channel_id=row["channel_id"])
            s.add(ch)
        else:
            ch = _yt_keeper(rows)
            for dup in rows:  # collapse any pre-existing duplicates into the keeper
                if dup is ch:
                    continue
                if not ch.refresh_enc and dup.refresh_enc:
                    ch.refresh_enc = dup.refresh_enc
                for post in s.scalars(select(YTPost).where(YTPost.channel_id == dup.id)):
                    post.channel_id = ch.id
                s.delete(dup)
        ch.name, ch.handle = row.get("name", "")[:200], row.get("handle", "")[:120]
        ch.picture, ch.uploads_playlist = row.get("picture", "")[:600], row.get("uploads_playlist", "")[:80]
        ch.access_enc, ch.expires_at, ch.connected_at = access_enc, expires_at, utcnow()
        if refresh_enc:
            ch.refresh_enc = refresh_enc
        ch.problem = "" if ch.refresh_enc else (
            "No refresh token saved. Tap Connect YouTube channel, pick this "
            "channel's Google account, and approve again.")
        s.flush()
        return ch, new, bool(ch.refresh_enc)


def _legacy_default(col: dict):
    """Value for an unknown/extra NOT NULL column with no DB default."""
    t = col["type"]
    if isinstance(t, Boolean):
        return False
    if isinstance(t, (Integer, BigInteger)):
        return 0
    if isinstance(t, Float):
        return 0.0
    if isinstance(t, DateTime):
        return utcnow()
    return ""


def _save_yt_channel_raw(row: dict, access_enc: str, refresh_enc: str, expires_at) -> tuple:
    """Fallback insert/update using only columns that actually exist, filling
    extra legacy NOT NULL columns and generating id when the table has no
    autoincrement/sequence. Truncates strings to the real column length."""
    cols = {c["name"]: c for c in inspect(engine).get_columns("yt_channels")}
    values = {
        "yt_channel_id": row["channel_id"], "name": row.get("name", ""),
        "handle": row.get("handle", ""), "picture": row.get("picture", ""),
        "uploads_playlist": row.get("uploads_playlist", ""),
        "access_enc": access_enc, "expires_at": expires_at, "connected_at": utcnow(),
    }
    with engine.begin() as conn:
        existing = []
        if "yt_channel_id" in cols:
            cid_len = getattr(cols["yt_channel_id"]["type"], "length", None)
            existing = conn.execute(text(
                'SELECT * FROM "yt_channels" WHERE "yt_channel_id" IN (:cid, :cid_short)'),
                {"cid": row["channel_id"],
                 "cid_short": row["channel_id"][:cid_len] if cid_len else row["channel_id"]}).mappings().all()
        old_refresh = next((r.get("refresh_enc") for r in existing if r.get("refresh_enc")), "")
        values["refresh_enc"] = refresh_enc or old_refresh or ""
        values["problem"] = "" if values["refresh_enc"] else (
            "No refresh token saved. Tap Connect YouTube channel, pick this "
            "channel's Google account, and approve again.")
        values = {k: v for k, v in values.items() if k in cols}
        for k, v in list(values.items()):
            length = getattr(cols[k]["type"], "length", None)
            if isinstance(v, str) and length:
                values[k] = v[:length]
        if existing:
            keep = max(existing, key=lambda r: (bool(r.get("refresh_enc")), r.get("id") or 0))
            sets = ", ".join(f'"{k}" = :{k}' for k in values)
            conn.execute(text(f'UPDATE "yt_channels" SET {sets} WHERE "id" = :_id'),
                         {**values, "_id": keep["id"]})
            for dup in existing:
                if dup["id"] != keep["id"]:
                    conn.execute(text('DELETE FROM "yt_channels" WHERE "id" = :_id'), {"_id": dup["id"]})
            ch_id, new = keep["id"], False
        else:
            for name, col in cols.items():
                if name not in values and not col["nullable"] and not col.get("default"):
                    values[name] = _legacy_default(col)
            if "id" in cols and not cols["id"].get("default") and not cols["id"].get("autoincrement"):
                values["id"] = (conn.execute(text(
                    'SELECT COALESCE(MAX("id"), 0) + 1 FROM "yt_channels"')).scalar() or 1)
            names = ", ".join(f'"{k}"' for k in values)
            binds = ", ".join(f":{k}" for k in values)
            conn.execute(text(f'INSERT INTO "yt_channels" ({names}) VALUES ({binds})'), values)
            ch_id = values.get("id")
            if ch_id is None:
                ch_id = conn.execute(text(
                    'SELECT "id" FROM "yt_channels" WHERE "yt_channel_id" = :cid'),
                    {"cid": row["channel_id"]}).scalar()
            new = True
    with Session() as s:
        ch = s.get(YTChannel, ch_id)
    return ch, new, bool(values.get("refresh_enc"))


def save_yt_channel(row: dict, access_enc: str, refresh_enc: str, expires_at) -> tuple:
    """Save with self-healing: migrate legacy schema, ORM save, and on failure
    a raw minimal insert. Raises only if both fail (sanitized log + code)."""
    try:
        init()
    except Exception as e:
        _log_db_error("yt schema migration", e)
    try:
        return _save_yt_channel_orm(row, access_enc, refresh_enc, expires_at)
    except Exception as e:
        _log_db_error("yt channel ORM save (trying raw fallback)", e)
        try:
            return _save_yt_channel_raw(row, access_enc, refresh_enc, expires_at)
        except Exception as e2:
            _log_db_error("yt channel raw save", e2)
            raise


def list_yt_channels() -> list:
    """Only connected channels, one row per yt_channel_id (newest valid token wins)."""
    with Session() as s:
        rows = list(s.scalars(select(YTChannel).order_by(func.lower(YTChannel.name))))
    best: dict = {}
    for ch in rows:
        if not ch.yt_channel_id:
            continue
        cur = best.get(ch.yt_channel_id)
        if cur is None or _yt_keeper([cur, ch]) is ch:
            best[ch.yt_channel_id] = ch
    return sorted(best.values(), key=lambda c: (c.name or "").lower())


def get_yt_channel(cid: int):
    with Session() as s:
        return s.get(YTChannel, cid)


def update_yt_channel(cid: int, **kw) -> None:
    with Session.begin() as s:
        ch = s.get(YTChannel, cid)
        if ch:
            for k, v in kw.items():
                setattr(ch, k, v)


def remove_yt_channel(cid: int) -> None:
    with Session.begin() as s:
        ch = s.get(YTChannel, cid)
        if ch:
            s.delete(ch)


def add_yt_posts(rows: list) -> list:
    with Session.begin() as s:
        objs = [YTPost(**r) for r in rows]
        s.add_all(objs)
        s.flush()
        return [o.id for o in objs]


def get_yt_posts(ids: list) -> list:
    if not ids:
        return []
    with Session() as s:
        return list(s.scalars(select(YTPost).where(YTPost.id.in_(ids))))


def update_yt_post(pid: int, **kw) -> None:
    with Session.begin() as s:
        p = s.get(YTPost, pid)
        if p:
            for k, v in kw.items():
                setattr(p, k, v)


def recent_yt_posts(limit: int = 30) -> list:
    with Session() as s:
        return list(s.scalars(select(YTPost).order_by(YTPost.created_at.desc()).limit(limit)))
