#!/usr/bin/env python3
"""Merge bundle records + cached metadata into data/movies.js for the Hero Wall.

Usage:
  python scripts/build_data.py [--ndjson PATH] [--out data/movies.js]
"""
from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parent
CACHE = ROOT / "cache"
META = CACHE / "meta"
META_MOBILE = CACHE / "meta_mobile"
META_TMDB = CACHE / "meta_tmdb"
META_IMDB = CACHE / "meta_imdb"

GENRE_VOCAB = {
    "剧情", "喜剧", "动作", "爱情", "科幻", "动画", "悬疑", "惊悚", "恐怖", "犯罪",
    "奇幻", "冒险", "战争", "历史", "传记", "音乐", "歌舞", "家庭", "儿童", "古装",
    "武侠", "纪录片", "短片", "情色", "色情", "真人秀", "脱口秀", "灾难", "西部", "运动",
    "同性", "黑色电影", "鬼怪", "戏曲", "舞台艺术", "冒险片", "音乐剧",
}

COUNTRY_VOCAB = {
    "中国大陆", "中国香港", "中国台湾", "美国", "英国", "法国", "日本", "韩国", "德国",
    "意大利", "西班牙", "印度", "加拿大", "澳大利亚", "新西兰", "俄罗斯", "苏联", "泰国",
    "越南", "马来西亚", "新加坡", "印度尼西亚", "菲律宾", "柬埔寨", "缅甸", "蒙古", "巴西",
    "阿根廷", "墨西哥", "智利", "哥伦比亚", "秘鲁", "古巴", "委内瑞拉", "乌拉圭", "巴拉圭",
    "玻利维亚", "厄瓜多尔", "瑞典", "挪威", "丹麦", "芬兰", "冰岛", "荷兰", "比利时",
    "瑞士", "奥地利", "波兰", "捷克", "斯洛伐克", "匈牙利", "罗马尼亚", "保加利亚", "塞尔维亚",
    "克罗地亚", "斯洛文尼亚", "波黑", "北马其顿", "阿尔巴尼亚", "希腊", "土耳其", "以色列",
    "伊朗", "伊拉克", "黎巴嫩", "约旦", "叙利亚", "沙特阿拉伯", "阿联酋", "卡塔尔", "科威特",
    "埃及", "摩洛哥", "突尼斯", "阿尔及利亚", "南非", "尼日利亚", "肯尼亚", "加纳", "埃塞俄比亚",
    "爱尔兰", "葡萄牙", "卢森堡", "马耳他", "塞浦路斯", "乌克兰", "白俄罗斯", "立陶宛", "拉脱维亚",
    "爱沙尼亚", "格鲁吉亚", "亚美尼亚", "阿塞拜疆", "哈萨克斯坦", "乌兹别克斯坦", "巴基斯坦",
    "孟加拉国", "斯里兰卡", "尼泊尔", "阿富汗", "巴勒斯坦", "也门", "阿曼", "巴林", "缅甸",
    "西德", "东德", "南斯拉夫", "捷克斯洛伐克", "南斯拉夫联盟共和国", "中国", "香港", "台湾",
    "澳门", "内地", "英国属地", "波多黎各", "多米尼加", "巴拿马", "危地马拉", "洪都拉斯",
    "萨尔瓦多", "尼加拉瓜", "哥斯达黎加", "牙买加", "海地", "巴哈马", "斐济", "巴布亚新几内亚",
    "摩纳哥", "安道尔", "列支敦士登", "圣马力诺", "黑山", "科索沃", "摩尔多瓦", "坦桑尼亚",
    "乌干达", "津巴布韦", "赞比亚", "莫桑比克", "安哥拉", "喀麦隆", "塞内加尔", "科特迪瓦",
    "苏丹", "利比亚", "索马里", "卢旺达", "布隆迪", "马达加斯加", "毛里求斯", "老挝", "文莱",
    "东帝汶", "不丹", "马尔代夫", "朝鲜", "韩国", "日本", "台湾", "香港",
}

LANG_VOCAB = {
    "英语", "汉语普通话", "普通话", "粤语", "日语", "法语", "西班牙语", "德语", "韩语", "意大利语",
    "俄语", "葡萄牙语", "阿拉伯语", "印地语", "泰语", "越南语", "瑞典语", "挪威语", "丹麦语",
    "芬兰语", "荷兰语", "波兰语", "捷克语", "匈牙利语", "希腊语", "土耳其语", "希伯来语",
    "拉丁语", "冰岛语", "乌克兰语", "罗马尼亚语", "保加利亚语", "塞尔维亚语", "克罗地亚语",
    "波斯语", "马来语", "印尼语", "印度尼西亚语", "菲律宾语", "他加禄语", "孟加拉语", "乌尔都语",
    "旁遮普语", "泰米尔语", "泰卢固语", "马拉地语", "古吉拉特语", "尼泊尔语", "缅甸语", "高棉语",
    "蒙古语", "藏语", "维吾尔语", "哈萨克语", "斯瓦西里语", "南非语", "毛利语", "夏威夷语",
    "加泰罗尼亚语", "巴斯克语", "加利西亚语", "爱尔兰语", "苏格兰盖尔语", "威尔士语", "马其顿语",
    "斯洛伐克语", "斯洛文尼亚语", "阿尔巴尼亚语", "爱沙尼亚语", "拉脱维亚语", "立陶宛语",
    "格鲁吉亚语", "亚美尼亚语", "阿塞拜疆语", "哈萨克语", "乌兹别克语", "无对白", "汉语方言",
    "上海话", "闽南语", "四川话", "东北话", "手语", "世界语", "意第绪语", "吉普赛语", "弗拉芒语",
}


def find_bundle_ndjson() -> Path:
    candidates = sorted(WORKSPACE.glob("doubak-bundle-*/capture/collections.ndjson"))
    if not candidates:
        raise SystemExit(f"No doubak bundle found under {WORKSPACE}")
    return candidates[-1]


def load_json(path: Path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def clean_people(items) -> list[str]:
    names = []
    for item in items or []:
        name = item.get("name") if isinstance(item, dict) else item
        if isinstance(name, str) and name.strip():
            names.append(name.strip())
    return list(dict.fromkeys(names))


def clean_list(items) -> list[str]:
    out = []
    for item in items or []:
        if isinstance(item, dict):
            item = item.get("name") or item.get("title")
        if isinstance(item, str) and item.strip():
            out.append(item.strip())
    return list(dict.fromkeys(out))


_DATE_RE = re.compile(r"^\d{4}(?:-\d{1,2}){0,2}(?:\([^)]*\))?$")
_URL_RE = re.compile(r"^(?:https?://)?(?:www\.)?[A-Za-z0-9-]+\.(?:com|cn|net|org|jp|tv|co|io|me|info|cc|hk|tw|fr|de|uk|ru|kr|it|es|es|edu)(?:/\S*)?$", re.I)
_DUR_RE = re.compile(r"(?:\d+(?:\s*[-–~]\s*\d+)?\s*分钟|\d+\s*小时\s*\d*\s*分钟?|片长\s*\d+)")
_DUR_TOKEN_RE = re.compile(r"^(?:片长\s*)?\d+(?:\s*[-–~]\s*\d+)?\s*分钟$")


def _is_person_token(tok: str) -> bool:
    if not tok or tok in GENRE_VOCAB or tok in COUNTRY_VOCAB or tok in LANG_VOCAB:
        return False
    if _DATE_RE.match(tok) or "分钟" in tok or _URL_RE.match(tok):
        return False
    if tok.startswith("片长") or tok.startswith("又名") or tok.startswith("官方网站"):
        return False
    return True


def split_intro(intro: str) -> list[str]:
    """Split on ' / ' separators that are not inside parentheses."""
    masked = re.sub(r"\([^)]*\)", lambda m: m.group(0).replace("/", "\u0001"), intro)
    parts = [p.strip().replace("\u0001", "/") for p in re.split(r"\s*/\s*", masked)]
    return [p for p in parts if p]


def parse_intro(intro: str | None, title: str | None = None, alts: list[str] | None = None) -> dict:
    """Best-effort parse of Douban's slash-joined intro line, e.g.:
    '2021-07-07(中国香港) / 2021-07-09(美国/美国网络) / 斯嘉丽·约翰逊 / ... / 美国 / 凯特·绍特兰 / 133分钟 / 黑寡妇 / 动作 / 科幻 / 冒险 / 编剧... / 英语 / 俄语'
    Section order on Douban: dates / actors / countries / [website] / directors / duration / aka / genres / writers / languages.
    Fields may be missing, so we classify tokens and infer actor/director runs from anchors.
    """
    out = {
        "genres": [], "year": None, "duration": None, "countries": [],
        "release": None, "directors": [], "actors": [], "languages": [], "aka": [],
    }
    if not intro:
        return out
    toks = split_intro(intro)
    raw_titles = [t.strip() for t in ([title] if title else []) + list(alts or []) if t and t.strip()]
    extra_bases = [re.sub(r"\s*第[一二三四五六七八九十\d]+[季部]$", "", t).strip() for t in raw_titles]
    extra_bases += [re.sub(r"\s*(Season\s*\d+|Series\s*\d+)$", "", t, flags=re.I).strip() for t in raw_titles]
    title_set = {t.lower() for t in raw_titles + extra_bases if t}

    # classify each token
    kinds = []
    for t in toks:
        if _DATE_RE.match(t):
            kinds.append("date")
        elif "分钟" in t and re.match(r"^(?:片长\s*)?\d+", t):
            kinds.append("duration")
        elif t in GENRE_VOCAB:
            kinds.append("genre")
        elif t in LANG_VOCAB:
            kinds.append("lang")
        elif t in COUNTRY_VOCAB:
            kinds.append("country")
        elif _URL_RE.match(t):
            kinds.append("url")
        else:
            kinds.append("other")

    # dates / year / release
    date_toks = [t for t, k in zip(toks, kinds) if k == "date"]
    if date_toks:
        m = re.search(r"(19|20)\d{2}", date_toks[0])
        if m:
            out["year"] = int(m.group(0))
        # release: nicer to keep full date strings; store first date's date part + region
        out["release"] = " / ".join(date_toks[:2])

    # duration
    dur_toks = [t for t, k in zip(toks, kinds) if k == "duration"]
    if dur_toks:
        d = dur_toks[0].replace("片长", "").strip()
        out["duration"] = d

    # genres: only take genre tokens at/after the duration position (if duration
    # exists), otherwise take all; avoids matching a movie literally named e.g. 喜剧.
    dur_idx = next((i for i, k in enumerate(kinds) if k == "duration"), None)
    genres = []
    for i, (t, k) in enumerate(zip(toks, kinds)):
        if k == "genre" and (dur_idx is None or i > dur_idx):
            genres.append(t)
    if not genres:
        genres = [t for t, k in zip(toks, kinds) if k == "genre"]
    out["genres"] = list(dict.fromkeys(genres))

    # countries: contiguous runs of country tokens
    country_idxs = [i for i, k in enumerate(kinds) if k == "country"]
    if country_idxs:
        # Prefer the longest contiguous run after the dates (country block)
        runs: list[list[int]] = []
        cur = [country_idxs[0]]
        for idx in country_idxs[1:]:
            if idx == cur[-1] + 1:
                cur.append(idx)
            else:
                runs.append(cur)
                cur = [idx]
        runs.append(cur)
        # pick run that is not inside the genre/语言 tail (country block appears earlier)
        runs.sort(key=lambda r: (-len(r), r[0]))
        best = runs[0]
        out["countries"] = list(dict.fromkeys(toks[i] for i in best))
        country_block = best
    else:
        country_block = []

    # actors / directors: only when we have a country block anchor between them
    if country_block:
        c_start, c_end = country_block[0], country_block[-1]
        # actors: 'other' tokens after the last date token and before country block
        last_date = max((i for i, k in enumerate(kinds) if k == "date"), default=-1)
        actor_toks = [toks[i] for i in range(last_date + 1, c_start) if kinds[i] == "other"]
        out["actors"] = list(dict.fromkeys(actor_toks))
        # directors: 'other' tokens after country block, skipping url tokens,
        # until the duration token (or aka/genre if no duration)
        stop = dur_idx if dur_idx is not None else next(
            (i for i in range(c_end + 1, len(kinds)) if kinds[i] in ("genre", "lang", "country")), len(kinds)
        )
        director_toks = []
        for i in range(c_end + 1, stop):
            if kinds[i] != "other":
                continue
            # an aka-title token (same as this film's title / alt title) marks the end of the director run
            if toks[i].strip().lower() in title_set:
                break
            director_toks.append(toks[i])
        out["directors"] = list(dict.fromkeys(director_toks))[:8]

    out["languages"] = list(dict.fromkeys(t for t, k in zip(toks, kinds) if k == "lang"))
    return out


def build_movie(rec: dict) -> dict:
    sid = str(rec["subject_id"])
    title = (rec.get("title") or "").strip()
    alts = [a.strip() for a in (rec.get("alt_titles") or []) if isinstance(a, str) and a.strip()]
    alts = [a for a in dict.fromkeys(alts) if a != title and a.lower() != title.lower()]

    api = load_json(META / f"{sid}.json") or {}
    mob = load_json(META_MOBILE / f"{sid}.json") or {}
    tmdb = load_json(META_TMDB / f"{sid}.json") or {}
    imdb = load_json(META_IMDB / f"{sid}.json") or {}
    intro = parse_intro(rec.get("intro"), title=title, alts=alts)
    has_api = api.get("_fetched_ok") is True
    has_mob = mob.get("_fetched_ok") is True
    has_tmdb = tmdb.get("_fetched_ok") is True
    has_imdb = imdb.get("_fetched_ok") is True
    source = ("douban_api" if has_api else "douban_mobile" if has_mob
              else "tmdb" if has_tmdb else "imdb" if has_imdb else "none")

    genres = []
    if has_api:
        genres = clean_list(api.get("genres"))
    if not genres and has_mob:
        genres = clean_list(mob.get("genres"))
    if not genres:
        genres = intro["genres"]

    countries = []
    if has_api:
        countries = clean_list(api.get("countries"))
    if not countries and has_mob:
        countries = clean_list(mob.get("countries"))
    if not countries:
        countries = intro["countries"]

    year = None
    if has_api and api.get("year"):
        try:
            year = int(str(api["year"])[:4])
        except ValueError:
            year = None
    if year is None and has_mob:
        m = re.search(r"(19|20)\d{2}", str(mob.get("release") or "") + " " + str(mob.get("sub_meta_raw") or ""))
        if m:
            year = int(m.group(0))
    if year is None:
        year = intro["year"]
    if year is None and has_tmdb and tmdb.get("year"):
        try:
            year = int(str(tmdb["year"])[:4])
        except ValueError:
            year = None
    if year is None and has_imdb and imdb.get("year"):
        try:
            year = int(str(imdb["year"])[:4])
        except ValueError:
            year = None

    duration = None
    if has_api:
        durs = clean_list(api.get("durations"))
        duration = durs[0] if durs else None
    if not duration and has_mob:
        duration = mob.get("duration")
    if not duration:
        duration = intro["duration"]

    if has_api:
        directors = clean_people(api.get("directors"))
        actors = clean_people(api.get("actors"))[:10]
    elif has_mob:
        directors = intro["directors"]
        actors = intro["actors"][:10]
    else:
        directors = intro["directors"]
        actors = intro["actors"][:10]

    douban_rating = None
    if has_api and isinstance(api.get("rating"), dict):
        douban_rating = api["rating"].get("value")
    if douban_rating is None and has_mob and mob.get("douban_rating") is not None:
        douban_rating = mob.get("douban_rating")

    if has_mob and mob.get("release"):
        release = mob.get("release")
    elif has_api:
        rels = clean_list(api.get("pubdate"))
        release = rels[0] if rels else None
    else:
        release = intro["release"]
    if not release:
        release = intro["release"]

    # enrich alt titles with original titles from metadata
    for extra in (tmdb.get("original_title"), imdb.get("original_title"), mob.get("original_title"), api.get("original_title")):
        if isinstance(extra, str) and extra.strip():
            e = extra.strip()
            # strip year suffix e.g. "Black Widow（2021）"
            e = re.sub(r"[（(]\d{4}[）)]\s*$", "", e).strip()
            if e and e != title and e.lower() != title.lower() and e not in alts:
                alts.append(e)

    # AVIF is the only published poster format (WebP intermediates stay local & untracked)
    poster_path = ROOT / "assets" / "posters" / f"{sid}.avif"
    poster = f"assets/posters/{sid}.avif" if poster_path.exists() else None

    movie = {
        "id": sid,
        "title": title,
        "alt": alts,
        "rating": rec.get("rating") if isinstance(rec.get("rating"), int) else None,
        "date": rec.get("marked_date"),
        "comment": (rec.get("comment") or "").strip() or None,
        "year": year,
        "release": release,
        "genres": genres,
        "countries": countries,
        "duration": duration,
        "directors": directors,
        "actors": actors,
        "doubanRating": douban_rating,
        "poster": poster,
        "source": source,
    }
    if has_tmdb and tmdb.get("tmdb_id"):
        movie["tmdb"] = f"{tmdb.get('tmdb_kind', 'movie')}/{tmdb['tmdb_id']}"
    if has_imdb and imdb.get("imdb_id"):
        movie["imdb"] = imdb["imdb_id"]
    return movie


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ndjson", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "movies.js")
    args = ap.parse_args()

    ndjson = args.ndjson or find_bundle_ndjson()
    recs = []
    with ndjson.open(encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            r = json.loads(line)
            if r.get("media") == "movie" and r.get("status") == "collect":
                recs.append(r)

    movies = [build_movie(r) for r in recs]
    movies.sort(key=lambda m: (m.get("date") or "", m["id"]))
    sources: dict[str, int] = {}
    for m in movies:
        sources[m["source"]] = sources.get(m["source"], 0) + 1
    with_poster = sum(1 for m in movies if m["poster"])
    with_rating = sum(1 for m in movies if m["doubanRating"] is not None)
    payload = {
        "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "total": len(movies),
        "withPoster": with_poster,
        "withDoubanRating": with_rating,
        "sources": sources,
        "movies": movies,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    js = "window.MOVIE_DATA = " + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + ";\n"
    args.out.write_text(js, encoding="utf-8")
    print(f"wrote {args.out} | movies={len(movies)} posters={with_poster} doubanRating={with_rating} "
          f"sources={sources} size={args.out.stat().st_size/1024:.0f}KB")


if __name__ == "__main__":
    main()
