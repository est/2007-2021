#!/usr/bin/env python3
"""Fetch movie metadata + posters for the Hero Wall.

Source of truth: the doubak bundle's capture/collections.ndjson (movie/collect).

Poster/metadata tiers (first success wins):
  1. Douban rexxar API (`m.douban.com/rexxar/api/v2/movie/<id>`) — richest data.
     It is IP rate-limited (`subject_ip_rate_limit`, HTTP 400 code 1309) after
     roughly 30-40 rapid requests, so the fetcher runs sequentially with a
     configurable pacing interval and backs off with cooldowns when blocked.
  2. Douban mobile subject page (`m.douban.com/movie/subject/<id>/`) — lighter
     HTML (og:image + sub-meta); gets redirected to sec.douban.com when the IP
     is flagged.
  3. TMDB search page (`www.themoviedb.org/search`) via curl_cffi browser
     impersonation — independent "other site" fallback with strict title+year
     matching.
  4. IMDb suggestion API — strict title/year matching, no key required.
  5. Otherwise the card falls back to a typographic placeholder in the page.

Everything is resumable and cached locally:
  cache/meta/<id>.json          raw Douban rexxar API response
  cache/meta_mobile/<id>.json   parsed Douban mobile page metadata
  cache/meta_tmdb/<id>.json     TMDB fallback record
  cache/posters-orig/<id>.*     archived original cover (Douban m_ratio ~300x450, or TMDB)
  assets/posters/<id>.webp      local WebP intermediate (300w, q78, git-ignored);
                                scripts/convert_avif.py turns the originals into the
                                published assets/posters/<id>.avif

Usage:
  python scripts/fetch_posters.py [--limit N] [--interval 2.0]
  python scripts/fetch_posters.py --fallback-tmdb    # only fill missing via TMDB
"""
from __future__ import annotations

import argparse
import html as html_mod
import io
import json
import random
import re
import time
from pathlib import Path
from urllib.parse import quote

import requests
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parent
CACHE = ROOT / "cache"
META = CACHE / "meta"
META_MOBILE = CACHE / "meta_mobile"
META_TMDB = CACHE / "meta_tmdb"
META_IMDB = CACHE / "meta_imdb"
ORIG = CACHE / "posters-orig"
PUBLIC = ROOT / "assets" / "posters"
FAILURES = CACHE / "failures.json"

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
UA_MOBILE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
)
DOUBAN_API_HEADERS = {
    "User-Agent": UA,
    "Referer": "https://movie.douban.com/",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}
IMG_HEADERS = {
    "User-Agent": UA,
    "Referer": "https://movie.douban.com/",
    "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
}
IMDB_HEADERS = {
    "User-Agent": UA,
    "Accept": "application/json, text/plain, */*",
}

WEBP_WIDTH = 300
WEBP_QUALITY = 78
GENRE_VOCAB = {
    "剧情", "喜剧", "动作", "爱情", "科幻", "动画", "悬疑", "惊悚", "恐怖", "犯罪",
    "奇幻", "冒险", "战争", "历史", "传记", "音乐", "歌舞", "家庭", "儿童", "古装",
    "武侠", "纪录片", "短片", "色情", "情色", "真人秀", "脱口秀", "灾难", "西部", "运动",
    "同性", "黑色电影", "鬼怪", "戏曲", "舞台艺术", "冒险片", "音乐剧", "惊悚片",
}


def log(*parts):
    print(*parts, flush=True)


def now() -> str:
    return time.strftime("%FT%TZ", time.gmtime())


def find_bundle_ndjson() -> Path:
    candidates = sorted(WORKSPACE.glob("doubak-bundle-*/capture/collections.ndjson"))
    if not candidates:
        raise SystemExit(f"No doubak bundle found under {WORKSPACE}")
    return candidates[-1]


def load_movies(ndjson: Path):
    rows = []
    with ndjson.open(encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            rec = json.loads(line)
            if rec.get("media") == "movie" and rec.get("status") == "collect":
                rows.append(rec)
    return rows


def read_json(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("_fetched_ok"):
            return data
    except Exception:
        pass
    return None


def parse_year_from_intro(intro: str | None) -> int | None:
    if not intro:
        return None
    m = re.search(r"(19|20)\d{2}", intro[:60])
    return int(m.group(0)) if m else None


def norm_title(s: str) -> str:
    s = (s or "").lower()
    s = re.sub(r"\band\b", "&", s)
    s = re.sub(r"[\s:：\-—–'\"!?,.·&()（）\[\]【】/]+", "", s)
    return s


def clean_query(q: str) -> str:
    q = re.sub(
        r"\s*(第[一二三四五六七八九十\d]+[季部集]|Season\s*\d+|Series\s*\d+)\s*$", "", q, flags=re.I
    )
    return q.strip()


# --------------------------------------------------------------------------- #
# Tier 1: Douban rexxar API
# --------------------------------------------------------------------------- #
def fetch_douban_api_meta(sid: str, session: requests.Session) -> tuple[dict | None, str | None, bool]:
    """Returns (meta, error, rate_limited)."""
    url = f"https://m.douban.com/rexxar/api/v2/movie/{sid}?for_mobile=1"
    try:
        r = session.get(url, headers=DOUBAN_API_HEADERS, timeout=20, allow_redirects=True)
    except Exception as exc:  # noqa: BLE001
        return None, f"{type(exc).__name__}: {exc}", False
    ct = r.headers.get("content-type", "")
    if r.status_code == 200 and "json" in ct:
        try:
            data = r.json()
        except Exception:  # noqa: BLE001
            return None, "invalid json", False
        if isinstance(data, dict) and data.get("title"):
            data["_fetched_ok"] = True
            data["_source"] = "douban_api"
            data["_subject_id"] = sid
            data["_fetched_at"] = now()
            return data, None, False
        return None, f"unexpected json keys={list(data)[:6]}", False
    body = r.text[:300]
    limited = "subject_ip_rate_limit" in body or '"code":1309' in body or "1309" in body and "rate" in body
    if limited or r.status_code in (403, 429):
        return None, f"HTTP {r.status_code} ip-rate-limit", True
    if r.status_code == 418:
        return None, "HTTP 418 (anti-bot)", True
    return None, f"HTTP {r.status_code} {ct[:30]} {body[:120]}", False


def swap_poster_size(url: str, size: str) -> str:
    return re.sub(r"/view/photo/[a-z]+_ratio_poster/", f"/view/photo/{size}_ratio_poster/", url)


def poster_url_from_api(meta: dict) -> str | None:
    pic = meta.get("pic") or {}
    return pic.get("large") or pic.get("normal") or meta.get("cover_url")


def download_image(session: requests.Session, url: str, headers: dict) -> bytes | None:
    if url.startswith("//"):
        url = "https:" + url
    try:
        r = session.get(url, headers=headers, timeout=30)
        ct = r.headers.get("content-type", "")
        if r.status_code == 200 and ct.startswith("image/") and len(r.content) > 400:
            return r.content
    except Exception:  # noqa: BLE001
        pass
    return None


def fetch_douban_poster(session: requests.Session, meta: dict) -> bytes | None:
    """Grab the archived original. Prefer m_ratio (~300x450, the page size we
    display); fall back to s_ratio / l_ratio / signed mobile URL."""
    urls: list[str] = []
    base = poster_url_from_api(meta)
    if base:
        urls += [swap_poster_size(base, size) for size in ("m", "s", "l")]
        urls.append(base)
    signed = meta.get("poster_signed")
    if signed:
        urls.append(html_mod.unescape(signed))
    for url in dict.fromkeys(urls):
        blob = download_image(session, url, IMG_HEADERS)
        if blob:
            return blob
    return None


# --------------------------------------------------------------------------- #
# Tier 2: Douban mobile subject page
# --------------------------------------------------------------------------- #
def parse_sub_meta(text: str) -> dict:
    """Parse `sub-meta`: '美国 / 动作 / 科幻 / 2021-07-07(中国香港)上映 / 片长133分钟'."""
    out: dict = {"countries": [], "genres": [], "release": None, "duration": None}
    if not text:
        return out
    parts = [p.strip() for p in text.split("/") if p.strip()]
    first_genre_idx = None
    for i, p in enumerate(parts):
        if p in GENRE_VOCAB:
            first_genre_idx = i
            break
        if i < 2 and first_genre_idx is None and "、" in p and any(x in GENRE_VOCAB for x in p.split("、")):
            first_genre_idx = i
            break
    for i, p in enumerate(parts):
        if re.match(r"^\d{4}(-\d{2}){0,2}", p) or re.search(r"上映$", p):
            out["release"] = re.sub(r"上映$", "", p).strip()
            continue
        m = re.match(r"^片长\s*(.+)$", p)
        if m:
            out["duration"] = m.group(1).strip()
            continue
        expanded = p.split("、") if first_genre_idx is not None and i >= first_genre_idx else [p]
        for tok in expanded:
            tok = tok.strip()
            if tok in GENRE_VOCAB:
                out["genres"].append(tok)
            elif first_genre_idx is not None and i < first_genre_idx and not re.search(r"\d", tok):
                out["countries"].append(tok)
    out["genres"] = list(dict.fromkeys(out["genres"]))
    out["countries"] = list(dict.fromkeys(out["countries"]))
    return out


def fetch_mobile_meta(movie: dict, session: requests.Session) -> tuple[dict | None, str | None]:
    sid = movie["subject_id"]
    url = f"https://m.douban.com/movie/subject/{sid}/"
    try:
        r = session.get(url, headers={"User-Agent": UA_MOBILE, "Accept-Language": "zh-CN,zh;q=0.9"}, timeout=20)
        h = r.text
        if r.status_code != 200 or len(h) < 3000 or "og:image" not in h:
            if "sec.douban.com" in r.url or len(h) < 1500 or r.status_code in (302, 403, 418):
                return None, f"blocked HTTP {r.status_code} len={len(h)}"
            return None, f"HTTP {r.status_code} no-og"
        og = re.search(r'og:image"\s+content="([^"]+)"', h)
        if not og:
            return None, "no og:image"
        signed = html_mod.unescape(og.group(1))
        pid_m = re.search(r"/public/(p\d+)\.", signed)
        if not pid_m:
            return None, "no poster pid"
        pid = pid_m.group(1)
        meta = {
            "_fetched_ok": True,
            "_source": "douban_mobile",
            "_subject_id": sid,
            "_fetched_at": now(),
            "poster_pid": pid,
            "poster_url": f"https://img3.doubanio.com/view/photo/m_ratio_poster/public/{pid}.jpg",
            "poster_signed": signed,
        }
        t = re.search(r'og:title"\s+content="([^"]+)"', h)
        if t:
            meta["title"] = re.sub(r"\s*-\s*(电影|电视剧)\s*$", "", html_mod.unescape(t.group(1))).strip()
        sm = re.search(r'class="sub-meta">\s*([^<]+?)\s*</div>', h)
        if sm:
            raw = html_mod.unescape(sm.group(1)).strip()
            meta.update(parse_sub_meta(raw))
            meta["sub_meta_raw"] = raw
        desc = re.search(r'<meta name="description" content="([^"]*)"', h)
        if desc:
            d = html_mod.unescape(desc.group(1))
            rm = re.search(r"豆瓣评分：\s*([\d.]+)", d)
            if rm:
                meta["douban_rating"] = float(rm.group(1))
        ot = re.search(r"original-title[^>]*>\s*([^<]+?)\s*</div>", h)
        if ot:
            meta["original_title"] = html_mod.unescape(ot.group(1)).strip()
        return meta, None
    except Exception as exc:  # noqa: BLE001
        return None, f"{type(exc).__name__}: {exc}"


# --------------------------------------------------------------------------- #
# Tier 3: TMDB search (curl_cffi browser impersonation)
# --------------------------------------------------------------------------- #
def tmdb_client():
    try:
        from curl_cffi import requests as cffi_requests
        return cffi_requests.Session(impersonate="chrome")
    except Exception as exc:  # noqa: BLE001
        log(f"  [tmdb] curl_cffi unavailable: {exc}")
        return None


def parse_tmdb_cards(html_text: str) -> list[dict]:
    cards = []
    for chunk in re.split(r'class="comp:media-card', html_text)[1:]:
        m = re.search(r'href="/(movie|tv)/(\d+)(?:-[a-z0-9-]*)?', chunk)
        if not m:
            continue
        kind, tid = m.group(1), m.group(2)
        h2 = re.search(r"<h2[^>]*>(.*?)</h2>", chunk, re.S)
        title_zh, title_en = None, None
        if h2:
            spans = re.findall(r"<span[^>]*>(.*?)</span>", h2.group(1), re.S)
            cleaned = [html_mod.unescape(re.sub(r"<[^>]+>", "", s)).strip() for s in spans]
            cleaned = [c for c in cleaned if c]
            if cleaned:
                # first span is localized title, second is original title in parens
                title_zh = cleaned[0]
                if len(cleaned) > 1:
                    title_en = re.sub(r"^\(|\)$", "", cleaned[1]).strip()
        date = re.search(r'class="release_date[^"]*">(.*?)</span>', chunk)
        release = html_mod.unescape(re.sub(r"<[^>]+>", "", date.group(1))).strip() if date else ""
        year_m = re.search(r"(\d{4})", release)
        year = int(year_m.group(1)) if year_m else None
        img = re.search(r'<img src="([^"]+)"[^>]*class="poster', chunk)
        poster = html_mod.unescape(img.group(1)) if img else None
        cards.append({
            "kind": kind, "id": tid, "title": title_zh, "original_title": title_en,
            "year": year, "poster": poster, "release": release,
        })
    return cards


def score_tmdb_candidate(card: dict, titles: list[str], base_titles: list[str],
                         want_year: int | None, rank: int, exact_only: bool = False) -> float:
    if not card.get("poster"):
        return -99
    cand_titles = [card.get("title") or "", card.get("original_title") or ""]
    nc = [norm_title(t) for t in cand_titles if t]
    exact, fuzzy, base_hit = 0.0, 0.0, 0.0
    for t in titles:
        nt = norm_title(t)
        if not nt:
            continue
        for n in nc:
            if not n:
                continue
            if n == nt:
                exact = max(exact, 6.0)
            elif len(nt) >= 2 and len(n) >= 2 and (n in nt or nt in n):
                # a candidate label much longer than the matched title is usually a
                # featurette / different work ("WALL·E's Treasures & Trinkets", "Batman
                # Unmasked: The Psychology of The Dark Knight")
                if nt in n and len(n) > len(nt) * 1.6 + 4:
                    continue
                fuzzy = max(fuzzy, 3.2)
    for t in base_titles:
        nt = norm_title(t)
        if nt and nt in nc:
            base_hit = max(base_hit, 5.4)
    if exact_only:
        # lenient fallback for exact-title matches whose localized release date is
        # implausible (TMDB zh-CN dates are often China re-release dates)
        if exact <= 0:
            return -99
        yr = card.get("year")
        if want_year:
            if not isinstance(yr, int):
                return -99
            diff = abs(yr - want_year)
        else:
            # no reference year: only trust a top-ranked movie-kind exact match
            return 5.8 if (card.get("kind") == "movie" and rank == 0) else -99
        return round(5.9 + (0.15 if card.get("kind") == "movie" else 0) - min(diff, 60) * 0.02 - rank * 0.15, 3)
    if exact <= 0 and base_hit <= 0 and fuzzy <= 0:
        return -99
    score = max(exact, base_hit, fuzzy)
    yr = card.get("year")
    if base_hit > 0 and exact <= 0:
        # matched after stripping "Season N / 第N季": release year of the base
        # show/movie naturally differs from the season's first-air year
        if card.get("kind") == "tv":
            score += 0.15
    elif want_year and yr:
        diff = abs(yr - want_year)
        score += {0: 3.0, 1: 1.6, 2: 0.0}.get(diff, -4.0)
    elif want_year and not yr:
        score -= 0.5
    if card.get("kind") == "movie":
        score += 0.15
    score -= rank * 0.2
    return score


def fetch_tmdb_meta(movie: dict, session) -> dict | None:
    sid = movie["subject_id"]
    title = (movie.get("title") or "").strip()
    alts = [a for a in (movie.get("alt_titles") or []) if a]
    want_year = parse_year_from_intro(movie.get("intro"))
    titles = [title] + alts
    queries = []
    for t in [title] + [a for a in alts if re.search(r"[A-Za-z]", a)] + alts:
        q = clean_query(t)
        if q and q not in queries:
            queries.append(q)
    # Chinese titles with a sub-title ("阿凡提的故事之种金子") often only match their
    # series / main title on TMDB, so also try the prefix before 之/：/space.
    for t in [title] + alts:
        if re.search(r"[\u3400-\u9fff]", t):
            prefix = re.split(r"之|：|:|，|、| ", t)[0].strip()
            if len(prefix) >= 3 and prefix != t and prefix not in queries:
                queries.append(prefix)
    queries = queries[:5]
    best = None  # (score, card, query)
    fallback = None  # lenient exact-title match with an implausible localized date
    for q in queries:
        try:
            r = session.get(
                "https://www.themoviedb.org/search",
                params={"query": q, "language": "zh-CN"},
                timeout=25,
            )
        except Exception as exc:  # noqa: BLE001
            log(f"  [tmdb-err] {sid}: {exc}")
            continue
        if r.status_code != 200 or "comp:media-card" not in r.text:
            time.sleep(1.5)
            continue
        base_titles = [clean_query(t) for t in titles if clean_query(t) not in titles]
        for rank, card in enumerate(parse_tmdb_cards(r.text)[:12]):
            s = score_tmdb_candidate(card, titles, base_titles, want_year, rank)
            if s >= 4.5 and (best is None or s > best[0]):
                best = (s, card, q)
            if want_year:
                ex = score_tmdb_candidate(card, titles, base_titles, want_year, rank, exact_only=True)
                if ex >= 4.5 and (fallback is None or ex > fallback[0]):
                    fallback = (ex, card, q)
        # exact title + exact year is good enough; skip extra queries
        if best and best[0] >= 8.0:
            break
    if best is None:
        best = fallback
    if not best:
        return None
    score, card, q = best
    return {
        "_fetched_ok": True,
        "_source": "tmdb",
        "_subject_id": sid,
        "_fetched_at": now(),
        "title": card["title"] or title,
        "original_title": card["original_title"],
        "year": str(card["year"] or want_year or ""),
        "tmdb_id": card["id"],
        "tmdb_kind": card["kind"],
        "poster_url": card["poster"],
        "_score": round(score, 2),
        "_query": q,
    }


def tmdb_image_variants(url: str) -> list[str]:
    """TMDB image hosts: image.tmdb.org is unreachable from this network, but
    the same Bunny CDN answers on tmdb-image-prod.b-cdn.net."""
    path = None
    m = re.search(r"/t/p/([^/]+)/(.+)$", url)
    if m:
        path = f"{m.group(1)}/{m.group(2)}"
    out = []
    if path:
        base, rest = path.split("/", 1)
        big = "w500"
        if base.startswith("w94") or base.startswith("w188") or base.startswith("w300"):
            out.append(f"https://tmdb-image-prod.b-cdn.net/t/p/{big}/{rest}")
        out.append(f"https://tmdb-image-prod.b-cdn.net/t/p/{path}")
    out.append(url)
    return out


def fetch_tmdb_poster(session, meta: dict) -> bytes | None:
    url = meta.get("poster_url") or ""
    if not url:
        return None
    for u in tmdb_image_variants(url):
        blob = download_image(session, u, {"User-Agent": UA})
        if blob:
            return blob
    return None


# --------------------------------------------------------------------------- #
# Tier 4: IMDb suggestion API (strict matching, no key)
# --------------------------------------------------------------------------- #
def imdb_search(session: requests.Session, query: str) -> list[dict]:
    url = f"https://v3.sg.media-imdb.com/suggestion/x/{quote(query, safe='')}.json"
    for attempt in range(2):
        try:
            r = session.get(url, headers=IMDB_HEADERS, timeout=20)
            if r.status_code == 200:
                return (r.json().get("d") or [])
            if r.status_code in (429, 503):
                time.sleep(2 + attempt * 2)
        except Exception:  # noqa: BLE001
            time.sleep(1)
    return []


_NUM_WORDS = {"0": "zero", "1": "one", "2": "two", "3": "three", "4": "four", "5": "five",
              "6": "six", "7": "seven", "8": "eight", "9": "nine", "10": "ten"}


def _imdb_tokens(text: str) -> set[str]:
    import unicodedata
    stop = {"the", "a", "an", "of", "and", "in", "to", "on", "for", "with", "at", "by", "presents", "season"}
    txt = unicodedata.normalize("NFKD", (text or "").lower())
    txt = "".join(ch for ch in txt if not unicodedata.combining(ch))
    out = set()
    for t in re.findall(r"[a-z0-9]+", txt):
        t = _NUM_WORDS.get(t, t)
        if t not in stop:
            out.add(t)
    return out


def score_imdb_candidate(c: dict, titles: list[str], base_titles: list[str],
                         want_year: int | None, rank: int, cjk_query: bool = False,
                         query: str = "") -> float:
    lbl = c.get("l") or ""
    img = (c.get("i") or {}).get("imageUrl")
    qid = c.get("qid") or c.get("q") or ""
    if not c.get("id") or not img:
        return -99
    allowed_qid = ("movie", "tvMovie", "tvSeries", "tvMiniSeries", "short", "tvShort", "video")
    if qid and qid not in allowed_qid:
        return -99
    nl = norm_title(lbl)
    if not nl:
        return -99
    exact, fuzzy, base_hit = 0.0, 0.0, 0.0
    if query and nl == norm_title(query):
        exact = 6.0
    for t in titles:
        nt = norm_title(t)
        if not nt:
            continue
        if nl == nt:
            exact = max(exact, 6.0)
        elif len(nt) >= 4 and len(nl) >= 4 and (nt in nl or nl in nt):
            fuzzy = max(fuzzy, 3.3)
    for t in base_titles:
        nt = norm_title(t)
        if not nt:
            continue
        if nt == nl:
            base_hit = max(base_hit, 5.5)
        elif len(nt) >= 6 and (nt in nl or nl in nt):
            fuzzy = max(fuzzy, 3.4)
        else:
            # "American Pie Presents Book of Love" vs "...: The Book of Love"
            qt = _imdb_tokens(t)
            ct = _imdb_tokens(lbl)
            if len(qt) >= 2 and qt == ct:
                fuzzy = max(fuzzy, 3.4)
    # token-set match on the raw query / title: ignores stopwords, punctuation and
    # spelled-out vs digit numbers ("Fantastic 4" ~ "Fantastic Four")
    for qt_src in ([query] + titles):
        qt = _imdb_tokens(qt_src)
        ct = _imdb_tokens(lbl)
        if len(qt) >= 2 and qt == ct:
            fuzzy = max(fuzzy, 3.4)
    # shared main title before ':' (e.g. "Pars: Kiraz operasyonu" ~ "Pars: Operation Cherry")
    for qt_src in ([query] + titles):
        q_main = (qt_src or "").split(":")[0].strip().lower()
        c_main = lbl.split(":")[0].strip().lower()
        if len(q_main) >= 4 and q_main == c_main and q_main.isascii():
            fuzzy = max(fuzzy, 3.4)
    yr = c.get("y")
    if exact <= 0 and fuzzy <= 0 and base_hit <= 0:
        # IMDb resolves localized titles (Chinese AKA titles, translated titles like
        # "Deux frères" -> "Two Brothers") to their English/primary label, so the
        # returned label often does not resemble the query. Anchor on exact release
        # year + media type instead: rank 0 for any query, rank 0-1 for CJK queries.
        if want_year and isinstance(yr, int) and yr == want_year and qid in allowed_qid:
            if rank == 0:
                return 5.2
            if rank == 1 and cjk_query:
                return 4.9
        return -99
    if exact <= 0 and base_hit <= 0 and rank > 2:
        return -99
    score = max(exact, base_hit, fuzzy)
    if base_hit > 0 and exact <= 0:
        # stripped "Season N / 第N季": accept the base series regardless of its
        # start year vs the season year, as long as it is a series and not newer
        if qid in ("tvSeries", "tvMiniSeries") and (not want_year or not isinstance(yr, int) or yr <= want_year):
            score += 0.6
        elif want_year and isinstance(yr, int) and abs(yr - want_year) > 2:
            return -99
    elif want_year and isinstance(yr, int):
        diff = abs(yr - want_year)
        if exact >= 6.0 and qid in ("tvSeries", "tvMiniSeries") and diff <= 8:
            # exact title match for a series whose IMDb start year differs a bit
            score += 0.2
        elif exact >= 6.0:
            score += {0: 3.0, 1: 1.5, 2: 0.0}.get(diff, -99)
            if score < 0:
                return -99
        else:
            # fuzzy matches must land on the exact year; a one-year drift often
            # means a similarly-named different film (e.g. "Into the Wild" vs "The Wild")
            score += {0: 3.0, 1: 1.0}.get(diff, -99)
    elif want_year and not yr:
        score -= 0.5
    if qid in allowed_qid:
        score += 0.2
    score -= rank * 0.25
    return score


def fetch_imdb_meta(movie: dict, session: requests.Session) -> dict | None:
    sid = movie["subject_id"]
    title = (movie.get("title") or "").strip()
    alts = [a for a in (movie.get("alt_titles") or []) if a]
    want_year = parse_year_from_intro(movie.get("intro"))
    titles = [title] + alts
    queries: list[str] = []

    def add(q):
        q = (q or "").strip()
        if q and q not in queries:
            queries.append(q)

    for a in alts:
        if re.search(r"[A-Za-z]", a):
            add(clean_query(a))
    q0 = clean_query(title)
    add(q0)
    for a in alts:
        add(clean_query(a))
    # extra query shapes derived from Latin titles / mixed CJK+Latin alt titles
    extras: list[str] = []
    for t in [title] + alts:
        if not re.search(r"[A-Za-z]", t):
            continue
        base = clean_query(t)
        if re.search(r"[\u3400-\u9fff\u3040-\u30ff\uac00-\ud7af]", t):
            # mixed CJK + Latin alt title: try the Latin-only part, e.g. "匹诺曹 pinocho" -> "pinocho"
            latin = re.sub(r"[^A-Za-z0-9 '\-:&]+", " ", t).strip()
            latin = re.sub(r"\s+", " ", latin)
            if len(latin) >= 4:
                extras.append(latin)
        if ":" in base:
            sub = base.split(":")[-1].strip()
            if len(sub) >= 5 and re.search(r"[A-Za-z]", sub):
                extras.append(sub)
        words = [w for w in re.findall(r"[A-Za-z]+", base) if len(w) > 2]
        if want_year and len(words) >= 3:
            acronym = "".join(w[0] for w in words).upper()
            extras.append(f"{acronym} {want_year}")
    for e in extras:
        add(e)
    queries = queries[:6]
    base_titles = [clean_query(t) for t in titles if clean_query(t) not in titles]

    best = None  # (score, candidate, query)
    for q in queries:
        cjk = bool(re.search(r"[\u3400-\u9fff\u3040-\u30ff\uac00-\ud7af]", q)) and not re.search(r"[A-Za-z]", q)
        for rank, c in enumerate(imdb_search(session, q)[:10]):
            sc = score_imdb_candidate(c, titles, base_titles, want_year, rank, cjk_query=cjk, query=q)
            if sc < 4.5:
                continue
            if best is None or sc > best[0]:
                best = (sc, c, q)
        if best and best[0] >= 8.0:
            break
    if not best:
        return None
    score, c, q = best
    img = (c.get("i") or {}).get("imageUrl") or ""
    if img.startswith("//"):
        img = "https:" + img
    return {
        "_fetched_ok": True,
        "_source": "imdb",
        "_subject_id": sid,
        "_fetched_at": now(),
        "title": c.get("l") or title,
        "original_title": c.get("l"),
        "year": str(c.get("y") or want_year or ""),
        "poster_url": img,
        "imdb_id": c.get("id"),
        "qid": c.get("qid") or c.get("q"),
        "_score": round(score, 2),
        "_query": q,
    }


def fetch_imdb_cover(session: requests.Session, meta: dict) -> bytes | None:
    url = meta.get("poster_url")
    if not url:
        return None
    small = re.sub(r"\._V1_[^/]*\.(jpg|png)$", r"._V1_SX600_.jpg", url)
    for u in dict.fromkeys([url, small]):
        blob = download_image(session, u, IMDB_HEADERS)
        if blob:
            return blob
    return None


# --------------------------------------------------------------------------- #
# Save helpers
# --------------------------------------------------------------------------- #
def make_webp(blob: bytes) -> bytes:
    im = Image.open(io.BytesIO(blob)).convert("RGB")
    w, h = im.size
    if w > WEBP_WIDTH:
        nh = max(1, round(h * WEBP_WIDTH / w))
        im = im.resize((WEBP_WIDTH, nh), Image.LANCZOS)
    out = io.BytesIO()
    im.save(out, "WEBP", quality=WEBP_QUALITY, method=4)
    return out.getvalue()


def ext_from_blob(blob: bytes) -> str:
    if blob[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if blob[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if blob[:4] == b"RIFF" and blob[8:12] == b"WEBP":
        return ".webp"
    return ".jpg"


def save_poster(sid: str, blob: bytes) -> bool:
    try:
        ext = ext_from_blob(blob)
        for old in ORIG.glob(f"{sid}.*"):
            if old.name != f"{sid}{ext}":
                old.unlink(missing_ok=True)
        (ORIG / f"{sid}{ext}").write_bytes(blob)
        (PUBLIC / f"{sid}.webp").write_bytes(make_webp(blob))
        return True
    except Exception as exc:  # noqa: BLE001
        log(f"  [save-err] {sid}: {exc}")
        return False


def ensure_poster(sid: str, source: str, meta: dict, session: requests.Session, tmdb_session=None) -> bool:
    if (PUBLIC / f"{sid}.webp").exists() and any(ORIG.glob(f"{sid}.*")):
        return True
    if source == "douban_api":
        blob = fetch_douban_poster(session, meta)
    elif source == "douban_mobile":
        pid = meta.get("poster_pid")
        urls = [meta.get("poster_url")]
        if pid:
            for host in ("img1", "img3", "img9"):
                for size in ("m", "s"):
                    urls.append(f"https://{host}.doubanio.com/view/photo/{size}_ratio_poster/public/{pid}.jpg")
        if meta.get("poster_signed"):
            urls.append(html_mod.unescape(meta["poster_signed"]))
        blob = None
        for u in dict.fromkeys(urls):
            if not u:
                continue
            blob = download_image(session, u, IMG_HEADERS)
            if blob:
                break
    elif source == "tmdb":
        blob = fetch_tmdb_poster(tmdb_session, meta) if tmdb_session else None
    elif source == "imdb":
        blob = fetch_imdb_cover(session, meta)
    else:
        blob = None
    return bool(blob and save_poster(sid, blob))


def find_existing_meta(sid: str) -> tuple[str | None, dict | None]:
    for source, folder in (("douban_api", META), ("douban_mobile", META_MOBILE),
                           ("tmdb", META_TMDB), ("imdb", META_IMDB)):
        meta = read_json(folder / f"{sid}.json")
        if meta:
            return source, meta
    return None, None


# --------------------------------------------------------------------------- #
# Orchestration
# --------------------------------------------------------------------------- #
class Pacer:
    def __init__(self, interval: float):
        self.interval = interval
        self.next_at = 0.0

    def wait(self):
        now_t = time.time()
        if self.next_at > now_t:
            time.sleep(self.next_at - now_t)
        self.next_at = time.time() + self.interval + random.random() * 0.15


def write_failures(ids: list[str]):
    if not ids:
        return
    prev = set()
    if FAILURES.exists():
        try:
            prev = set(json.loads(FAILURES.read_text(encoding="utf-8")).get("ids", []))
        except Exception:  # noqa: BLE001
            prev = set()
    FAILURES.write_text(
        json.dumps({"ids": sorted(prev | set(ids)), "updated_at": now()}, indent=1),
        encoding="utf-8",
    )


def attempt_api(sid: str, movie: dict, douban: requests.Session, pacer: Pacer,
                max_block_wait: float, state: dict) -> tuple[dict | None, str | None]:
    """Try Douban rexxar API with pacing; on IP rate limit cool down and retry
    until max_block_wait is exceeded (returns (None, "rate-limited") then)."""
    while True:
        pacer.wait()
        api_meta, err, limited = fetch_douban_api_meta(sid, douban)
        if api_meta:
            state["block_started"] = 0.0
            return api_meta, None
        if limited:
            if not state.get("block_started"):
                state["block_started"] = time.time()
                log(f"  [api-limited] {now()} cooling down")
            waited = time.time() - state["block_started"]
            if waited > max_block_wait:
                return None, "rate-limited"
            cooldown = min(180.0, 30.0 * (1.5 ** min(6, int(waited // 30))))
            time.sleep(cooldown)
            continue
        return None, err


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ndjson", type=Path, default=None)
    ap.add_argument("--limit", type=int, default=0, help="only process first N pending items (0 = all)")
    ap.add_argument("--interval", type=float, default=2.0, help="seconds between requests")
    ap.add_argument("--workers", type=int, default=4, help="parallel workers for --fallback-imdb")
    ap.add_argument("--only-failures", action="store_true")
    ap.add_argument("--fallback-tmdb", action="store_true", help="fill missing items using TMDB")
    ap.add_argument("--fallback-imdb", action="store_true", help="fill missing items using IMDb suggestion API (strict match)")
    ap.add_argument("--upgrade-douban", action="store_true",
                    help="slow pass: try Douban API for items not yet backed by Douban (replaces TMDB posters)")
    ap.add_argument("--max-block-wait", type=float, default=900.0,
                    help="max total seconds to keep waiting while API is rate-limited before exiting")
    args = ap.parse_args()

    for d in (META, META_MOBILE, META_TMDB, META_IMDB, ORIG, PUBLIC):
        d.mkdir(parents=True, exist_ok=True)

    ndjson = args.ndjson or find_bundle_ndjson()
    movies = load_movies(ndjson)
    log(f"movies: {len(movies)} from {ndjson}")

    only = None
    if args.only_failures and FAILURES.exists():
        only = set(json.loads(FAILURES.read_text(encoding="utf-8")).get("ids", []))

    pending = []
    for m in movies:
        sid = m["subject_id"]
        if only is not None and sid not in only:
            continue
        has_douban = bool(read_json(META / f"{sid}.json") or read_json(META_MOBILE / f"{sid}.json"))
        if args.upgrade_douban:
            if has_douban:
                continue
        else:
            if (PUBLIC / f"{sid}.webp").exists() and any(ORIG.glob(f"{sid}.*")):
                continue
            if (args.fallback_tmdb or args.fallback_imdb) and has_douban:
                continue
            if args.fallback_imdb and (read_json(META_TMDB / f"{sid}.json") or read_json(META_IMDB / f"{sid}.json")):
                continue
        pending.append(m)
    if args.limit:
        pending = pending[: args.limit]
    mode = "upgrade" if args.upgrade_douban else "imdb" if args.fallback_imdb else "tmdb" if args.fallback_tmdb else "douban"
    log(f"pending: {len(pending)} (mode={mode})")
    if not pending:
        return

    if args.fallback_imdb:
        import threading
        from concurrent.futures import ThreadPoolExecutor, as_completed
        tl = threading.local()

        def get_imdb_session():
            sess = getattr(tl, "session", None)
            if sess is None:
                sess = requests.Session()
                sess.headers.update({"User-Agent": UA})
                tl.session = sess
            return sess

        def imdb_work(movie):
            sid = movie["subject_id"]
            meta = fetch_imdb_meta(movie, get_imdb_session())
            if not meta:
                return sid, "imdb-miss"
            (META_IMDB / f"{sid}.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
            blob = fetch_imdb_cover(get_imdb_session(), meta)
            if blob and save_poster(sid, blob):
                return sid, "ok:imdb"
            return sid, "imdb-noposter"

        counts: dict[str, int] = {}
        failed: list[str] = []
        t0 = time.time()
        workers = max(1, getattr(args, "workers", 4))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = [pool.submit(imdb_work, m) for m in pending]
            for n, fut in enumerate(as_completed(futs), 1):
                sid, status = fut.result()
                counts[status] = counts.get(status, 0) + 1
                if status != "ok:imdb":
                    failed.append(sid)
                if n % 25 == 0 or n == len(pending):
                    log(f"  {n}/{len(pending)}  {time.time() - t0:.0f}s  {counts}")
        if failed:
            prev = set()
            if FAILURES.exists():
                try:
                    prev = set(json.loads(FAILURES.read_text(encoding="utf-8")).get("ids", []))
                except Exception:  # noqa: BLE001
                    prev = set()
            FAILURES.write_text(
                json.dumps({"ids": sorted(prev | set(failed)), "updated_at": now()}, indent=1),
                encoding="utf-8",
            )
        log("done", counts, "failed:", len(failed))
        return

    douban = requests.Session()
    douban.headers.update({"User-Agent": UA})
    tmdb = tmdb_client()
    imdb = requests.Session()
    imdb.headers.update({"User-Agent": UA})
    pacer = Pacer(args.interval)
    counts: dict[str, int] = {}
    failed: list[str] = []
    state: dict = {"block_started": 0.0}
    t0 = time.time()

    for n, movie in enumerate(pending, 1):
        sid = movie["subject_id"]
        status = "fail"

        if args.upgrade_douban:
            api_meta, err = attempt_api(sid, movie, douban, pacer, args.max_block_wait, state)
            if api_meta is None and err == "rate-limited":
                log(f"  [api-limited] waited >{args.max_block_wait:.0f}s; exiting (processed {n - 1})")
                log("done (partial)", counts)
                return
            if api_meta:
                (META / f"{sid}.json").write_text(json.dumps(api_meta, ensure_ascii=False), encoding="utf-8")
                blob = fetch_douban_poster(douban, api_meta)
                ok = bool(blob and save_poster(sid, blob))
                status = "up:douban_api" if ok else "up:douban_api-noposter"
            else:
                log(f"  [miss] {sid} {movie.get('title')}: api={err}")
                status = "up:miss"
            counts[status] = counts.get(status, 0) + 1
            if n % 25 == 0 or n == len(pending):
                log(f"  {n}/{len(pending)}  {time.time() - t0:.0f}s  {counts}")
            continue

        source, meta = find_existing_meta(sid)

        if source is None and not args.fallback_tmdb and not args.fallback_imdb:
            api_meta, err = attempt_api(sid, movie, douban, pacer, args.max_block_wait, state)
            if api_meta is None and err == "rate-limited":
                log(f"  [api-limited] waited >{args.max_block_wait:.0f}s; exiting (processed {n - 1})")
                if failed:
                    write_failures(failed)
                log("done (partial)", counts, "failed:", len(failed))
                return
            if api_meta:
                (META / f"{sid}.json").write_text(json.dumps(api_meta, ensure_ascii=False), encoding="utf-8")
                source, meta = "douban_api", api_meta
            else:
                time.sleep(0.3)
                mob_meta, mob_err = fetch_mobile_meta(movie, douban)
                if mob_meta:
                    (META_MOBILE / f"{sid}.json").write_text(json.dumps(mob_meta, ensure_ascii=False), encoding="utf-8")
                    source, meta = "douban_mobile", mob_meta
                else:
                    log(f"  [miss] {sid} {movie.get('title')}: api={err} mobile={mob_err}")

        if source is None and args.fallback_imdb:
            meta = fetch_imdb_meta(movie, imdb)
            time.sleep(0.25)
            if meta:
                (META_IMDB / f"{sid}.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
                source = "imdb"
            else:
                log(f"  [imdb-miss] {sid} {movie.get('title')}")

        if source is None and args.fallback_tmdb:
            tmeta = fetch_tmdb_meta(movie, tmdb)
            pacer.wait()
            if tmeta:
                (META_TMDB / f"{sid}.json").write_text(json.dumps(tmeta, ensure_ascii=False), encoding="utf-8")
                source, meta = "tmdb", tmeta
                record = {
                    "id": sid, "title": movie.get("title"), "alt": movie.get("alt_titles"),
                    "year": parse_year_from_intro(movie.get("intro")), "tmdb": tmeta,
                }
                with (CACHE / "tmdb_matches.ndjson").open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(record, ensure_ascii=False) + "\n")
            else:
                log(f"  [tmdb-miss] {sid} {movie.get('title')}")

        if source is None:
            status = "fail"
            failed.append(sid)
        else:
            ok = ensure_poster(sid, source, meta, douban, tmdb)
            if ok:
                status = f"ok:{source}"
            elif (PUBLIC / f"{sid}.webp").exists():
                status = f"skip:{source}"
            else:
                status = "fail-no-poster"
                failed.append(sid)
        counts[status] = counts.get(status, 0) + 1

        if n % 50 == 0 or n == len(pending):
            log(f"  {n}/{len(pending)}  {time.time() - t0:.0f}s  {counts}")

    if failed:
        write_failures(failed)
    log("done", counts, "failed:", len(failed))
    if failed:
        log("failures sample:", failed[:12])


if __name__ == "__main__":
    main()
