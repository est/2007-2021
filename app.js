(() => {
  "use strict";

  const DATA = window.MOVIE_DATA || {};
  const MOVIES = DATA.movies || [];
  const BY_ID = new Map(MOVIES.map((m) => [String(m.id), m]));
  const INDEX = new Map(MOVIES.map((m, i) => [String(m.id), i]));

  const MONTH_EN = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"];
  const REDUCED = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const SCROLL_BEHAVIOR = REDUCED ? "auto" : "smooth";

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  const body = document.body;
  const wall = $("#wall");
  const wallContent = $("#wallContent");
  const wallStatus = $("#wallStatus");
  const emptyEl = $("#empty");
  const consoleEl = $("#console");
  const yearChipsEl = $("#yearChips");
  const filtersEl = $("#filters");
  const searchEl = $("#search");
  const replayBtn = $("#replayBtn");
  const nextBtn = $("#nextBtn");
  const allBtn = $("#allBtn");
  const clearFiltersBtn = $("#clearFilters");
  const tip = $("#tip");
  const scrim = $("#scrim");
  const ticket = $("#ticket");
  const ticketClose = $("#ticketClose");

  const state = {
    filter: "all",
    query: "",
    hovered: null,
    lastFocus: null,
    ticketOpen: false,
    searchTimer: 0,
    tipRaf: 0,
    replay: { active: false, playing: false, revealed: 0, months: [], timer: 0, done: false, shown: 0 },
  };

  const esc = (value) =>
    String(value == null ? "" : value).replace(/[&<>"']/g, (ch) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[ch]));

  const pad = (n, len = 2) => String(n).padStart(len, "0");

  function hashHue(str) {
    let h = 2166136261;
    for (let i = 0; i < str.length; i++) {
      h ^= str.charCodeAt(i);
      h = Math.imul(h, 16777619);
    }
    return Math.abs(h) % 360;
  }

  function starsMarkup(rating) {
    if (!rating) return "";
    const full = Math.max(1, Math.min(5, rating));
    return "★".repeat(full) + '<span class="off">' + "★".repeat(5 - full) + "</span>";
  }

  function initialOf(title) {
    const t = (title || "").trim();
    if (!t) return "?";
    const ch = Array.from(t)[0];
    return /[a-z]/.test(ch) ? ch.toUpperCase() : ch;
  }

  function monthLabel(key) {
    const [y, m] = key.split("-");
    return `${y} 年 ${Number(m)} 月`;
  }

  /* ---------------------------------------------------------------------- *
   * Build grouping + render wall
   * ---------------------------------------------------------------------- */
  function groupMovies() {
    const monthMap = new Map();
    for (const m of MOVIES) {
      const key = (m.date || "").slice(0, 7);
      if (!/^\d{4}-\d{2}$/.test(key)) continue;
      let month = monthMap.get(key);
      if (!month) {
        month = { key, year: key.slice(0, 4), month: Number(key.slice(5, 7)), movies: [] };
        monthMap.set(key, month);
      }
      month.movies.push(m);
    }
    const months = Array.from(monthMap.values()).sort((a, b) => a.key.localeCompare(b.key));
    const yearMap = new Map();
    for (const month of months) {
      let year = yearMap.get(month.year);
      if (!year) {
        year = { year: month.year, months: [], movies: [] };
        yearMap.set(month.year, year);
      }
      year.months.push(month);
      year.movies.push(...month.movies);
    }
    const years = Array.from(yearMap.values()).sort((a, b) => a.year.localeCompare(b.year));
    return { months, years };
  }

  const GROUPED = groupMovies();

  function cardMarkup(m) {
    const id = String(m.id);
    const hue = hashHue(id);
    const title = m.title || "";
    const rating = m.rating || null;
    const day = (m.date || "").slice(5);
    const genre = (m.genres && m.genres[0]) || "电影";
    const hasPoster = !!m.poster;
    const q = [title, ...(m.alt || [])].join(" ").toLowerCase();
    const ratingBadge = rating
      ? `<span class="rate" aria-hidden="true">${starsMarkup(rating)}</span>`
      : '<span class="no-rate-badge" aria-hidden="true">未评分</span>';
    const noteBadge = m.comment ? '<span class="note-mark" aria-hidden="true">“</span>' : "";
    const img = hasPoster
      ? `<img src="${esc(m.poster)}" alt="" width="300" height="450" loading="lazy" decoding="async">`
      : "";
    const aria = `${title}，${m.date} 看过${rating ? "，我的评分 " + rating + " 星" : "，未评分"}${m.comment ? "，有短评" : ""}，查看英雄档案`;
    return (
      `<button class="hero${hasPoster ? "" : " no-poster"}" type="button" tabindex="-1"` +
      ` data-id="${esc(id)}" data-year="${esc(m.date.slice(0, 4))}" data-month="${esc(m.date.slice(0, 7))}"` +
      ` data-rating="${rating || ""}" data-comment="${m.comment ? "1" : "0"}" data-q="${esc(q)}"` +
      ` style="--h:${hue}" aria-label="${esc(aria)}">` +
        `<span class="poster-wrap" data-initial="${esc(initialOf(title))}" data-title="${esc(title)}">` +
          img + ratingBadge + noteBadge +
        `</span>` +
        `<span class="hero-caption">` +
          `<span class="hero-title">${esc(title)}</span>` +
          `<span class="hero-sub"><span>${esc(day)}</span><span class="dot"></span><span>${esc(genre)}</span></span>` +
        `</span>` +
      `</button>`
    );
  }

  function renderWall() {
    const parts = [];
    for (const year of GROUPED.years) {
      const fiveCnt = year.movies.filter((m) => m.rating === 5).length;
      const monthParts = [];
      for (const month of year.months) {
        const cards = month.movies.map(cardMarkup).join("");
        monthParts.push(
          `<section class="month" data-month="${esc(month.key)}" data-year="${esc(year.year)}" aria-labelledby="m-${esc(month.key)}">` +
            `<header class="month-head">` +
              `<h3 id="m-${esc(month.key)}">${pad(month.month)} 月<small>${MONTH_EN[month.month - 1]}</small></h3>` +
              `<span class="month-line"></span>` +
              `<span class="month-new">NEW</span>` +
              `<span class="month-count">${month.movies.length} 部</span>` +
            `</header>` +
            `<div class="posters">${cards}</div>` +
          `</section>`
        );
      }
      parts.push(
        `<section class="year" id="year-${esc(year.year)}" data-year="${esc(year.year)}">` +
          `<header class="year-head" data-year="${esc(year.year)}">` +
            `<div class="year-num">${esc(year.year)}</div>` +
            `<div class="year-meta">` +
              `<span class="ym-months">${year.months.length} 个月</span>` +
              `<span class="ym-total">${year.movies.length} 部</span>` +
              `<span class="year-rating">★5 · ${fiveCnt} 部</span>` +
            `</div>` +
          `</header>` +
          `<div class="months">${monthParts.join("")}</div>` +
        `</section>`
      );
    }
    wallContent.innerHTML = parts.join("");
  }

  function buildYearChips() {
    const parts = [`<button class="year-chip is-active" type="button" data-year="all" role="tab" aria-selected="true">全部</button>`];
    for (const year of GROUPED.years) {
      parts.push(
        `<button class="year-chip" type="button" data-year="${esc(year.year)}" role="tab" aria-selected="false">` +
          `${esc(year.year)}<i>${year.movies.length}</i></button>`
      );
    }
    yearChipsEl.innerHTML = parts.join("");
  }

  /* ---------------------------------------------------------------------- *
   * Stats + filter counts
   * ---------------------------------------------------------------------- */
  function initStats() {
    const years = new Set();
    const months = new Set();
    let comments = 0;
    let five = 0;
    const dist = { 1: 0, 2: 0, 3: 0, 4: 0, 5: 0 };
    for (const m of MOVIES) {
      if (m.date) {
        years.add(m.date.slice(0, 4));
        months.add(m.date.slice(0, 7));
      }
      if (m.comment) comments++;
      if (m.rating) {
        dist[m.rating] = (dist[m.rating] || 0) + 1;
        if (m.rating === 5) five++;
      }
    }
    const set = (id, val) => { const el = $(id); if (el) el.textContent = String(val); };
    set("#stat-total", MOVIES.length);
    set("#stat-years", years.size);
    set("#stat-months", months.size);
    set("#stat-comments", comments);
    set("#stat-five", five);
    set("#footTotal", MOVIES.length);

    const max = Math.max(1, ...Object.values(dist));
    const chart = $("#ratingChart");
    chart.replaceChildren();
    for (const score of [5, 4, 3, 2, 1]) {
      const count = dist[score] || 0;
      const wrap = document.createElement("div");
      wrap.className = "bar-wrap";
      wrap.title = `${score} 星：${count} 部`;
      const countEl = document.createElement("span");
      countEl.className = "bar-count";
      countEl.textContent = String(count);
      const track = document.createElement("span");
      track.className = "bar-track";
      const fill = document.createElement("span");
      fill.className = "bar-fill";
      fill.style.height = Math.max(count ? 3 : 0, Math.round((count / max) * 34)) + "px";
      track.appendChild(fill);
      const label = document.createElement("span");
      label.className = "bar-label";
      label.textContent = score + "★";
      wrap.append(countEl, track, label);
      chart.appendChild(wrap);
    }

    const counts = {
      all: MOVIES.length,
      r5: dist[5],
      r4: dist[4],
      r3: dist[3],
      r12: dist[1] + dist[2],
      commented: comments,
      unrated: MOVIES.filter((m) => !m.rating).length,
    };
    for (const chip of $$(".chip", filtersEl)) {
      const key = chip.dataset.filter;
      const i = $("i", chip);
      if (i && counts[key] != null) i.textContent = String(counts[key]);
    }
  }

  /* ---------------------------------------------------------------------- *
   * Filtering / search
   * ---------------------------------------------------------------------- */
  function matchesFilter(m) {
    switch (state.filter) {
      case "r5": return m.rating === 5;
      case "r4": return m.rating === 4;
      case "r3": return m.rating === 3;
      case "r12": return m.rating === 1 || m.rating === 2;
      case "commented": return !!m.comment;
      case "unrated": return !m.rating;
      default: return true;
    }
  }

  function applyFilters() {
    if (state.replay.active) showAll({ silent: true });
    const q = state.query.trim().toLowerCase();
    const terms = q ? q.split(/\s+/).filter(Boolean) : [];
    let totalShown = 0;
    const yearEls = $$(".year", wallContent);

    for (const yearEl of yearEls) {
      let yearShown = 0;
      let monthsShown = 0;
      const monthEls = $$(".month", yearEl);
      for (const monthEl of monthEls) {
        let monthShown = 0;
        const cards = $$(".hero", monthEl);
        for (const card of cards) {
          const m = BY_ID.get(card.dataset.id);
          if (!m) continue;
          let ok = matchesFilter(m);
          if (ok && terms.length) {
            const hay = card.dataset.q || "";
            ok = terms.every((t) => hay.includes(t));
          }
          card.classList.toggle("is-filtered-out", !ok);
          if (ok) monthShown++;
        }
        const monthCountEl = $(".month-count", monthEl);
        if (monthCountEl) monthCountEl.textContent = monthShown + " 部";
        const hideMonth = monthShown === 0;
        monthEl.classList.toggle("is-filtered-out", hideMonth);
        if (!hideMonth) {
          monthsShown++;
          yearShown += monthShown;
        }
      }
      const hideYear = yearShown === 0;
      yearEl.classList.toggle("is-filtered-out", hideYear);
      const ymMonths = $(".ym-months", yearEl);
      const ymTotal = $(".ym-total", yearEl);
      const totalMonths = $$(".month", yearEl).length;
      if (ymMonths) ymMonths.textContent = monthsShown === totalMonths ? `${totalMonths} 个月` : `${monthsShown} / ${totalMonths} 个月`;
      if (ymTotal) ymTotal.textContent = `${yearShown} 部`;
      const chip = $(`.year-chip[data-year="${yearEl.dataset.year}"]`, yearChipsEl);
      if (chip) chip.classList.toggle("is-empty", hideYear);
      totalShown += yearShown;
    }

    const filtered = state.filter !== "all" || terms.length > 0;
    if (filtered) {
      wallStatus.textContent = `筛选结果：${totalShown} 部 / 共 ${MOVIES.length} 部 · ${GROUPED.years.length} 年 ${GROUPED.months.length} 个月`;
    } else {
      wallStatus.textContent = `已展示 ${MOVIES.length} 部英雄 · ${GROUPED.years.length} 年 · ${GROUPED.months.length} 个月`;
    }
    emptyEl.hidden = totalShown > 0;
    syncTabStops();
    updateScrollSpy();
  }

  function resetFilters() {
    state.filter = "all";
    state.query = "";
    searchEl.value = "";
    for (const chip of $$(".chip", filtersEl)) chip.classList.toggle("is-active", chip.dataset.filter === "all");
  }

  function setFilter(filter) {
    if (state.filter === filter) return;
    state.filter = filter;
    for (const chip of $$(".chip", filtersEl)) chip.classList.toggle("is-active", chip.dataset.filter === filter);
    applyFilters();
  }

  let lastVisible = [];

  function refreshVisibleCards() {
    lastVisible = $$(".hero", wallContent).filter((card) => {
      if (card.classList.contains("is-filtered-out")) return false;
      return card.offsetParent !== null;
    });
    return lastVisible;
  }

  function syncTabStops() {
    const cards = refreshVisibleCards();
    for (const card of $$(".hero", wallContent)) card.tabIndex = -1;
    if (cards.length) cards[0].tabIndex = 0;
  }

  /* ---------------------------------------------------------------------- *
   * Hover / focus lift + tooltip
   * ---------------------------------------------------------------------- */
  function buildTip(m) {
    tip.replaceChildren();
    const strong = document.createElement("strong");
    strong.textContent = m.title;
    tip.appendChild(strong);
    const meta = document.createElement("div");
    meta.className = "tip-meta";
    if (m.rating) {
      const stars = document.createElement("span");
      stars.className = "tip-stars";
      stars.textContent = "★".repeat(m.rating) + "☆".repeat(5 - m.rating);
      meta.appendChild(stars);
      const dot = document.createElement("span");
      dot.textContent = "·";
      meta.appendChild(dot);
    }
    const date = document.createElement("span");
    date.textContent = `${m.date} 看过`;
    meta.appendChild(date);
    if (m.doubanRating) {
      const dot2 = document.createElement("span");
      dot2.textContent = "·";
      meta.appendChild(dot2);
      const db = document.createElement("span");
      db.textContent = `豆瓣 ${Number(m.doubanRating).toFixed(1)}`;
      meta.appendChild(db);
    }
    tip.appendChild(meta);
    const line = [m.year, ...(m.genres || []).slice(0, 3)].filter(Boolean).join(" · ");
    if (line) {
      const genres = document.createElement("div");
      genres.className = "tip-genres";
      genres.textContent = line;
      tip.appendChild(genres);
    }
  }

  function positionTip(card) {
    if (!state.hovered || state.hovered !== card || state.ticketOpen) return;
    const rect = card.querySelector(".poster-wrap").getBoundingClientRect();
    const tw = tip.offsetWidth;
    const th = tip.offsetHeight;
    let left = rect.left + rect.width / 2 - tw / 2;
    left = Math.max(8, Math.min(window.innerWidth - tw - 8, left));
    let top = rect.top - th - 10;
    if (top < 8) top = Math.min(window.innerHeight - th - 8, rect.bottom + 10);
    tip.style.left = `${Math.round(left)}px`;
    tip.style.top = `${Math.round(top)}px`;
  }

  function showTip(card) {
    if (state.ticketOpen) return;
    const m = BY_ID.get(card.dataset.id);
    if (!m) return;
    buildTip(m);
    tip.classList.add("show");
    positionTip(card);
  }

  function hideTip() {
    tip.classList.remove("show");
  }

  function liftCard(card) {
    if (!card || state.hovered === card) return;
    if (state.hovered) {
      state.hovered.classList.remove("is-lifted");
    }
    state.hovered = card;
    card.classList.add("is-lifted");
    wall.classList.add("has-lift");
    showTip(card);
  }

  function unliftCard(card) {
    if (!card || state.hovered !== card) return;
    card.classList.remove("is-lifted");
    wall.classList.remove("has-lift");
    state.hovered = null;
    hideTip();
  }

  /* ---------------------------------------------------------------------- *
   * Ticket / hero file dialog
   * ---------------------------------------------------------------------- */
  const ticketFields = {
    frame: $("#tFrame"),
    poster: $("#t-poster"),
    noPoster: $("#tNoPoster"),
    noPosterTitle: $("#t-no-poster-title"),
    no: $("#t-no"),
    name: $("#t-name"),
    alt: $("#t-alt"),
    stars: $("#t-stars"),
    ratingText: $("#t-rating-text"),
    date: $("#t-date"),
    comment: $("#t-comment"),
    meta: $("#t-meta"),
    tags: $("#t-tags"),
    link: $("#t-link"),
    source: $("#t-source"),
  };

  const SOURCE_LABEL = {
    douban_api: "条目信息与海报来自豆瓣",
    douban_mobile: "条目信息与海报来自豆瓣",
    tmdb: "豆瓣限流时的备用来源：海报来自 TMDB，其余字段由观影记录解析",
    imdb: "备用来源：海报来自 IMDb，其余字段由观影记录解析",
    none: "暂无海报与条目补充，仅展示观影记录",
  };

  let ticketMovie = null;

  function metaItem(label, value, opts = {}) {
    const frag = document.createDocumentFragment();
    const div = document.createElement("div");
    div.className = "meta-item" + (opts.wide ? " wide" : "");
    const dt = document.createElement("dt");
    dt.textContent = label;
    const dd = document.createElement("dd");
    if (opts.node) dd.appendChild(opts.node);
    else dd.textContent = value;
    div.append(dt, dd);
    frag.appendChild(div);
    return frag;
  }

  function fillTicket(m) {
    ticketMovie = m;
    const idx = (INDEX.get(String(m.id)) || 0) + 1;

    // poster
    ticketFields.frame.classList.remove("no-poster");
    ticketFields.noPoster.hidden = true;
    ticketFields.poster.alt = `《${m.title}》海报`;
    const showPosterFallback = () => {
      ticketFields.frame.classList.add("no-poster");
      ticketFields.noPoster.hidden = false;
      ticketFields.noPosterTitle.textContent = m.title;
    };
    if (m.poster) {
      ticketFields.poster.onload = () => {
        ticketFields.frame.classList.remove("no-poster");
        ticketFields.noPoster.hidden = true;
      };
      ticketFields.poster.onerror = showPosterFallback;
      ticketFields.poster.src = m.poster;
      if (ticketFields.poster.complete && ticketFields.poster.naturalWidth === 0) showPosterFallback();
    } else {
      ticketFields.poster.onload = null;
      ticketFields.poster.onerror = null;
      showPosterFallback();
      ticketFields.poster.removeAttribute("src");
    }

    ticketFields.no.textContent = "NO." + pad(idx, 4);
    ticketFields.name.textContent = m.title;
    const alts = m.alt || [];
    ticketFields.alt.textContent = alts.join(" / ");
    ticketFields.alt.style.display = alts.length ? "" : "none";

    // stars
    ticketFields.stars.replaceChildren();
    const r = m.rating || 0;
    for (let i = 1; i <= 5; i++) {
      const s = document.createElement("span");
      s.textContent = "★";
      if (i > r) s.className = "off";
      ticketFields.stars.appendChild(s);
    }
    ticketFields.ratingText.textContent = r ? `我的评分 · ${r} 星` : "未评分";
    ticketFields.date.textContent = `${m.date} 看过`;

    if (m.comment) {
      ticketFields.comment.textContent = m.comment;
      ticketFields.comment.classList.remove("is-empty");
    } else {
      ticketFields.comment.textContent = "这一部没有留下短评。";
      ticketFields.comment.classList.add("is-empty");
    }

    // meta
    ticketFields.meta.replaceChildren();
    const yearBits = [];
    if (m.year) yearBits.push(String(m.year));
    if (m.imdb) yearBits.push(`IMDb ${m.imdb}`);
    ticketFields.meta.appendChild(metaItem("上映年份", (m.year ? String(m.year) : "—")));
    if (m.doubanRating != null) {
      const span = document.createElement("span");
      span.className = "douban-score";
      span.textContent = Number(m.doubanRating).toFixed(1);
      const small = document.createElement("small");
      small.textContent = " / 10";
      span.appendChild(small);
      ticketFields.meta.appendChild(metaItem("豆瓣评分", null, { node: span }));
    } else {
      ticketFields.meta.appendChild(metaItem("片长", m.duration || "—"));
    }
    if (m.doubanRating != null) {
      ticketFields.meta.appendChild(metaItem("片长", m.duration || "—"));
    }
    if (m.countries && m.countries.length) {
      ticketFields.meta.appendChild(metaItem("制片国家 / 地区", m.countries.join(" / ")));
    }
    if (m.directors && m.directors.length) {
      ticketFields.meta.appendChild(metaItem("导演", m.directors.join(" / "), { wide: true }));
    }
    if (m.actors && m.actors.length) {
      ticketFields.meta.appendChild(metaItem("主演", m.actors.join(" / "), { wide: true }));
    }
    if (m.release) {
      ticketFields.meta.appendChild(metaItem("上映日期", m.release, { wide: true }));
    }
    if (m.imdb && /^tt\d+$/.test(m.imdb)) {
      const link = document.createElement("a");
      link.href = `https://www.imdb.com/title/${m.imdb}/`;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = `${m.imdb} ↗`;
      ticketFields.meta.appendChild(metaItem("IMDb", null, { node: link }));
    }

    // genre tags
    ticketFields.tags.replaceChildren();
    for (const g of m.genres || []) {
      const tag = document.createElement("span");
      tag.className = "tag";
      tag.textContent = g;
      ticketFields.tags.appendChild(tag);
    }
    ticketFields.tags.style.display = (m.genres && m.genres.length) ? "" : "none";

    ticketFields.link.href = `https://movie.douban.com/subject/${encodeURIComponent(String(m.id))}/`;
    ticketFields.source.textContent = SOURCE_LABEL[m.source] || SOURCE_LABEL.none;
  }

  function openTicket(card) {
    const m = BY_ID.get(card.dataset.id);
    if (!m) return;
    state.lastFocus = card;
    hideTip();
    fillTicket(m);
    state.ticketOpen = true;
    scrim.hidden = false;
    ticket.hidden = false;
    body.classList.add("modal-open");
    ticketClose.focus({ preventScroll: true });
  }

  function closeTicket() {
    if (!state.ticketOpen) return;
    state.ticketOpen = false;
    scrim.hidden = true;
    ticket.hidden = true;
    body.classList.remove("modal-open");
    ticketMovie = null;
    const target = state.lastFocus;
    state.lastFocus = null;
    if (target && typeof target.focus === "function" && document.contains(target)) {
      target.focus({ preventScroll: true });
    }
  }

  function ticketFocusables() {
    return $$('button:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])', ticket)
      .filter((el) => el.offsetParent !== null);
  }

  function trapFocus(event) {
    if (event.key !== "Tab" || !state.ticketOpen) return;
    const items = ticketFocusables();
    if (!items.length) return;
    const first = items[0];
    const last = items[items.length - 1];
    const active = document.activeElement;
    if (event.shiftKey && (active === first || !ticket.contains(active))) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && active === last) {
      event.preventDefault();
      first.focus();
    }
  }

  /* ---------------------------------------------------------------------- *
   * Replay (month-by-month reveal)
   * ---------------------------------------------------------------------- */
  function clearReplayTimer() {
    if (state.replay.timer) {
      clearTimeout(state.replay.timer);
      state.replay.timer = 0;
    }
  }

  function updateReplayButtons() {
    const r = state.replay;
    if (!r.active) {
      replayBtn.disabled = false;
      replayBtn.textContent = "▶ 逐月回放";
      nextBtn.hidden = true;
      nextBtn.disabled = false;
      allBtn.hidden = true;
      return;
    }
    nextBtn.hidden = false;
    allBtn.hidden = false;
    if (r.done) {
      replayBtn.disabled = false;
      replayBtn.textContent = "↺ 重新回放";
      nextBtn.disabled = true;
    } else if (r.playing) {
      replayBtn.disabled = false;
      replayBtn.textContent = "⏸ 暂停";
      nextBtn.disabled = false;
    } else {
      replayBtn.disabled = false;
      replayBtn.textContent = "▶ 自动播放";
      nextBtn.disabled = false;
    }
  }

  function setReplayStatus(extra) {
    const r = state.replay;
    if (!r.active) return;
    wallStatus.textContent = extra || `逐月回放 · 已登场 ${r.shown} / ${MOVIES.length} 部 · ${r.revealed} / ${r.months.length} 个月`;
  }

  function enterReplay(startAuto = true) {
    clearReplayTimer();
    if (state.filter !== "all" || state.query.trim()) resetFilters();
    // Ensure every card is unfiltered before hiding months.
    for (const card of $$(".hero", wallContent)) card.classList.remove("is-filtered-out");
    for (const yearEl of $$(".year", wallContent)) {
      yearEl.classList.remove("is-filtered-out");
      const ym = $(".ym-months", yearEl);
      const yt = $(".ym-total", yearEl);
      const months = $$(".month", yearEl);
      const items = $$(".hero", yearEl);
      if (ym) ym.textContent = `${months.length} 个月`;
      if (yt) yt.textContent = `${items.length} 部`;
      const chip = $(`.year-chip[data-year="${yearEl.dataset.year}"]`, yearChipsEl);
      if (chip) chip.classList.remove("is-empty");
    }
    const r = state.replay;
    r.active = true;
    r.playing = false;
    r.revealed = 0;
    r.shown = 0;
    r.done = false;
    r.months = $$(".month", wallContent);
    for (const monthEl of r.months) {
      monthEl.classList.add("is-replay-hidden");
      monthEl.classList.remove("is-enter", "is-current");
      const countEl = $(".month-count", monthEl);
      if (countEl) countEl.dataset.orig = countEl.textContent;
      for (const card of $$(".hero", monthEl)) card.classList.remove("is-filtered-out");
    }
    for (const yearEl of $$(".year", wallContent)) {
      yearEl.classList.add("is-replay-hidden");
      const ym = $(".ym-months", yearEl);
      const yt = $(".ym-total", yearEl);
      if (ym) ym.textContent = `0 / ${$$(".month", yearEl).length} 个月`;
      if (yt) yt.textContent = "0 部";
    }
    wall.classList.add("is-replay-on");
    wallStatus.classList.add("is-replay");
    emptyEl.hidden = true;
    updateReplayButtons();
    revealNextMonth();
    if (startAuto && !r.done) startReplayTimer();
    updateReplayButtons();
    syncTabStops();
  }

  function revealNextMonth() {
    const r = state.replay;
    if (!r.active) return false;
    if (r.revealed >= r.months.length) {
      finishReplay();
      return false;
    }
    const monthEl = r.months[r.revealed];
    r.revealed += 1;
    const yearEl = monthEl.closest(".year");
    if (yearEl) {
      yearEl.classList.remove("is-replay-hidden");
      const monthsAll = $$(".month", yearEl);
      const visMonths = monthsAll.filter((m) => !m.classList.contains("is-replay-hidden")).length;
      const visCards = monthsAll
        .filter((m) => !m.classList.contains("is-replay-hidden"))
        .reduce((sum, m) => sum + $$(".hero", m).length, 0);
      const ym = $(".ym-months", yearEl);
      const yt = $(".ym-total", yearEl);
      if (ym) ym.textContent = visMonths === monthsAll.length ? `${monthsAll.length} 个月` : `${visMonths} / ${monthsAll.length} 个月`;
      if (yt) yt.textContent = `${visCards} 部`;
    }
    monthEl.classList.remove("is-replay-hidden");
    for (const other of r.months) other.classList.remove("is-current");
    monthEl.classList.add("is-current", "is-enter");
    const cards = $$(".hero", monthEl);
    cards.forEach((card, i) => card.style.setProperty("--i", String(Math.min(i, 24))));
    r.shown += cards.length;
    window.setTimeout(() => monthEl.classList.remove("is-enter"), 1100);
    const key = monthEl.dataset.month;
    setReplayStatus(`逐月回放 · ${monthLabel(key)} · 新增 ${cards.length} 部 · 已登场 ${r.shown} / ${MOVIES.length} 部`);
    scrollToMonth(monthEl);
    syncTabStops();
    if (r.revealed >= r.months.length) finishReplay();
    return true;
  }

  function finishReplay() {
    const r = state.replay;
    r.done = true;
    r.playing = false;
    clearReplayTimer();
    updateReplayButtons();
    setReplayStatus(`回放完成 · ${MOVIES.length} 部英雄全部登场 · ${GROUPED.years.length} 年 ${GROUPED.months.length} 个月`);
  }

  function startReplayTimer() {
    const r = state.replay;
    if (!r.active || r.done) return;
    clearReplayTimer();
    r.playing = true;
    updateReplayButtons();
    const tick = () => {
      if (!state.replay.playing || !state.replay.active) return;
      const ok = revealNextMonth();
      if (ok && state.replay.playing && !state.replay.done) {
        state.replay.timer = window.setTimeout(tick, 1150);
      } else {
        state.replay.playing = false;
        updateReplayButtons();
      }
    };
    state.replay.timer = window.setTimeout(tick, 1150);
  }

  function pauseReplay() {
    state.replay.playing = false;
    clearReplayTimer();
    updateReplayButtons();
  }

  function toggleReplay() {
    const r = state.replay;
    if (!r.active || r.done) {
      enterReplay(true);
      return;
    }
    if (r.playing) pauseReplay();
    else startReplayTimer();
  }

  function showAll({ silent = false } = {}) {
    const r = state.replay;
    clearReplayTimer();
    r.active = false;
    r.playing = false;
    r.done = false;
    for (const monthEl of $$(".month", wallContent)) {
      monthEl.classList.remove("is-replay-hidden", "is-enter", "is-current");
      const countEl = $(".month-count", monthEl);
      if (countEl && countEl.dataset.orig) {
        countEl.textContent = countEl.dataset.orig;
        delete countEl.dataset.orig;
      }
    }
    for (const yearEl of $$(".year", wallContent)) {
      yearEl.classList.remove("is-replay-hidden");
      const months = $$(".month", yearEl);
      const ym = $(".ym-months", yearEl);
      const yt = $(".ym-total", yearEl);
      if (ym) ym.textContent = `${months.length} 个月`;
      if (yt) yt.textContent = `${$$(".hero", yearEl).length} 部`;
    }
    wall.classList.remove("is-replay-on");
    wallStatus.classList.remove("is-replay");
    updateReplayButtons();
    if (!silent) {
      wallStatus.textContent = `已展示 ${MOVIES.length} 部英雄 · ${GROUPED.years.length} 年 · ${GROUPED.months.length} 个月`;
    }
    syncTabStops();
    updateScrollSpy();
  }

  function scrollToMonth(monthEl) {
    const offset = (consoleEl.offsetHeight || 110) + 10;
    const top = monthEl.getBoundingClientRect().top + window.scrollY - offset;
    window.scrollTo({ top: Math.max(0, top), behavior: SCROLL_BEHAVIOR });
  }

  function scrollToYear(year) {
    if (year === "all") {
      window.scrollTo({ top: 0, behavior: "instant" });
      return;
    }
    const el = $(`#year-${year}`);
    if (!el) return;
    const offset = (consoleEl.offsetHeight || 110) + 14;
    const top = el.getBoundingClientRect().top + window.scrollY - offset;
    // Year jumps can span tens of thousands of pixels; an instant jump is far
    // snappier than a multi-second smooth animation.
    window.scrollTo({ top: Math.max(0, top), behavior: "instant" });
  }

  /* ---------------------------------------------------------------------- *
   * Scroll spy + console height
   * ---------------------------------------------------------------------- */
  let spyRaf = 0;

  function updateScrollSpy() {
    const chips = $$(".year-chip", yearChipsEl);
    if (!chips.length) return;
    const threshold = (consoleEl.offsetHeight || 110) + 96;
    const years = $$(".year", wallContent).filter((el) => !el.classList.contains("is-filtered-out") && el.offsetParent !== null);
    let active = "all";
    for (const el of years) {
      if (el.getBoundingClientRect().top <= threshold) active = el.dataset.year;
      else break;
    }
    // Near the very top (masthead visible) highlight "全部".
    if (window.scrollY < 180) active = "all";
    for (const chip of chips) {
      const on = chip.dataset.year === active;
      chip.classList.toggle("is-active", on);
      chip.setAttribute("aria-selected", on ? "true" : "false");
    }
    const activeChip = chips.find((c) => c.dataset.year === active);
    if (activeChip && yearChipsEl.scrollWidth > yearChipsEl.clientWidth) {
      const left = activeChip.offsetLeft - yearChipsEl.clientWidth / 2 + activeChip.offsetWidth / 2;
      if (Math.abs(yearChipsEl.scrollLeft - left) > yearChipsEl.clientWidth * 0.45) {
        yearChipsEl.scrollTo({ left: Math.max(0, left), behavior: "auto" });
      }
    }
  }

  function onScroll() {
    if (spyRaf) return;
    spyRaf = window.requestAnimationFrame(() => {
      spyRaf = 0;
      updateScrollSpy();
      if (state.hovered) hideTip();
    });
  }

  /* ---------------------------------------------------------------------- *
   * Event wiring
   * ---------------------------------------------------------------------- */
  function wireEvents() {
    // let CSS know the real sticky console height
    const setConsoleH = () => {
      document.documentElement.style.setProperty("--console-h", `${consoleEl.offsetHeight}px`);
    };
    setConsoleH();
    if (window.ResizeObserver) new ResizeObserver(setConsoleH).observe(consoleEl);
    else window.addEventListener("resize", setConsoleH);

    // image load / error (capture because load/error don't bubble)
    wall.addEventListener("load", (event) => {
      const target = event.target;
      if (target && target.tagName === "IMG") target.classList.add("is-loaded");
    }, true);
    wall.addEventListener("error", (event) => {
      const target = event.target;
      if (target && target.tagName === "IMG") {
        const card = target.closest(".hero");
        if (card) card.classList.add("no-poster");
      }
    }, true);

    // year chips (jump + scroll spy)
    yearChipsEl.addEventListener("click", (event) => {
      const chip = event.target.closest(".year-chip");
      if (!chip) return;
      if (state.replay.active) showAll({ silent: true });
      if (state.filter !== "all" || state.query.trim()) {
        // jumping within a filtered wall: keep the filter, just scroll.
      }
      scrollToYear(chip.dataset.year);
    });

    // filters
    filtersEl.addEventListener("click", (event) => {
      const chip = event.target.closest(".chip");
      if (!chip) return;
      setFilter(chip.dataset.filter);
    });

    // search
    searchEl.addEventListener("input", () => {
      window.clearTimeout(state.searchTimer);
      state.searchTimer = window.setTimeout(() => {
        state.query = searchEl.value || "";
        applyFilters();
      }, 110);
    });
    searchEl.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && searchEl.value) {
        event.stopPropagation();
        searchEl.value = "";
        state.query = "";
        applyFilters();
      }
    });

    clearFiltersBtn.addEventListener("click", () => {
      resetFilters();
      applyFilters();
      searchEl.focus();
    });

    // replay controls
    replayBtn.addEventListener("click", toggleReplay);
    nextBtn.addEventListener("click", () => {
      const r = state.replay;
      if (!r.active) return;
      if (r.playing) pauseReplay();
      if (!r.done) revealNextMonth();
      updateReplayButtons();
    });
    allBtn.addEventListener("click", () => showAll());

    // hover lift via delegation
    wall.addEventListener("pointerover", (event) => {
      if (event.pointerType === "touch") return;
      const card = event.target.closest(".hero");
      if (!card) return;
      const from = event.relatedTarget && event.relatedTarget.closest ? event.relatedTarget.closest(".hero") : null;
      if (from === card) return;
      liftCard(card);
    });
    wall.addEventListener("pointerout", (event) => {
      const card = event.target.closest(".hero");
      if (!card) return;
      const to = event.relatedTarget && event.relatedTarget.closest ? event.relatedTarget.closest(".hero") : null;
      if (to === card) return;
      unliftCard(card);
    });
    wall.addEventListener("pointercancel", () => {
      if (state.hovered) unliftCard(state.hovered);
    });

    // focus lift (keyboard focus only: avoid leaving a mouse-clicked card lifted after Esc)
    wall.addEventListener("focusin", (event) => {
      const card = event.target.closest(".hero");
      if (!card) return;
      for (const c of $$(".hero", wallContent)) c.tabIndex = c === card ? 0 : -1;
      if (!card.matches(":focus-visible")) return;
      if (state.hovered !== card) {
        liftCard(card);
      }
    });
    wall.addEventListener("focusout", (event) => {
      const card = event.target.closest(".hero");
      if (!card) return;
      const to = event.relatedTarget;
      if (to && card.contains(to)) return;
      unliftCard(card);
    });

    // click + keyboard on wall
    wall.addEventListener("click", (event) => {
      const card = event.target.closest(".hero");
      if (!card || event.target.closest("a")) return;
      if (window.matchMedia("(hover: none)").matches && state.hovered === card) {
        unliftCard(card);
      }
      openTicket(card);
    });

    wall.addEventListener("keydown", (event) => {
      const card = event.target.closest(".hero");
      if (!card) return;
      const cards = refreshVisibleCards();
      const idx = cards.indexOf(card);
      if (idx < 0) return;
      let next = -1;
      switch (event.key) {
        case "ArrowRight": next = idx + 1; break;
        case "ArrowLeft": next = idx - 1; break;
        case "ArrowDown": next = idx + 6; break;
        case "ArrowUp": next = idx - 6; break;
        case "Home": next = 0; break;
        case "End": next = cards.length - 1; break;
        default: return;
      }
      if (next >= 0 && next < cards.length && next !== idx) {
        event.preventDefault();
        cards[next].focus();
        cards[next].scrollIntoView({ block: "nearest", inline: "nearest", behavior: REDUCED ? "auto" : "smooth" });
      }
    });

    // ticket close
    ticketClose.addEventListener("click", closeTicket);
    scrim.addEventListener("click", closeTicket);

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && state.ticketOpen) {
        event.preventDefault();
        closeTicket();
        return;
      }
      if (state.ticketOpen) {
        trapFocus(event);
        return;
      }
      if (event.target && (event.target.tagName === "INPUT" || event.target.tagName === "TEXTAREA")) return;
      if (event.key === "/" && !event.metaKey && !event.ctrlKey && !event.altKey) {
        event.preventDefault();
        searchEl.focus();
        searchEl.select();
      }
    });

    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", () => {
      updateScrollSpy();
      if (state.hovered) positionTip(state.hovered);
    });
  }

  /* ---------------------------------------------------------------------- *
   * Boot
   * ---------------------------------------------------------------------- */
  function boot() {
    if (!MOVIES.length) {
      wallStatus.textContent = "没有找到观影记录（data/movies.js 为空）。";
      return;
    }
    initStats();
    buildYearChips();
    renderWall();
    wireEvents();
    applyFilters();
    syncTabStops();
    updateScrollSpy();
  }

  boot();
})();
