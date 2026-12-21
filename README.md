# 观影英雄墙 · Hero Wall

把豆瓣「看过」的 **1412 部电影**（2007-06 → 2021-07，15 年、162 个月）挂成一面可按年 / 按月浏览的海报墙。
纯静态、无构建、无外部字体或 CDN，断网也能打开。

在线版：<https://est.github.io/2007-2021/>（GitHub Pages，由 `.github/workflows/pages.yml` 自动部署）

![top](preview.png)

悬停放大 + 浮签（其余海报不变暗）：

![hover](preview-hover.png)

点击海报翻开的「英雄档案」：

![modal](preview-modal.png)

## 当前数据成色

| 项目 | 数量 |
| --- | --- |
| 观影记录（movie / collect） | 1412 部 · 15 年 · 162 个月 · 770 部有评分（★5 242、★4 254、★3 188、★2 53、★1 33）· 288 条短评 |
| 真实海报封面 | **1412 / 1412（100%）**，`assets/posters/<id>.avif`（300px 宽 q58，共 23.7 MB，唯一发布格式；AVIF 比 WebP 小约 30%） |
| 封面原图存档 | 1412 张在 `cache/posters-orig/`（合计约 313 MB：豆瓣 `m_ratio` ~300×450 或 TMDB `w500` 或 IMDb 原图） |
| 海报 / 条目来源 | 豆瓣 API 213 · 豆瓣移动页 193 · TMDB 643 · IMDb 363 |
| 附加字段覆盖率 | 年份 100% · 类型 99.8% · 制片国家 100% · 导演 96% · 主演 97% · 片长 97% · 上映日期 99% · 豆瓣评分 402 部（其余为 TMDB/IMDb 兜底，无豆瓣评分） |

> 豆瓣条目接口对 IP 限流（`subject_ip_rate_limit`，约 40 次后触发、冷却时间会越来越长），因此海报与补充信息依次尝试 **豆瓣 API → 豆瓣移动页 → TMDB → IMDb**；观影记录本身（评分、日期、短评）始终只来自本地 doubak 备份。
> IMDb 的风头被限流影响很小，最后一步用它补齐了 363 部；TMDB 的搜索页只做标题 + 年份匹配，中文重映日期不可靠时按「标题精确 + 年份最近」宽松兜底。
> 封面原图与 AVIF 页面副本一一对应；无任何账号信息（`_page_url` 等）写入 `data/movies.js`。

## 目录结构

```
hero-wall/
├── index.html            页面骨架（masthead / 吸顶控制台 / 时间墙 / 英雄档案弹窗）
├── styles.css            全部样式：深色影院氛围、金色霓虹海报框、响应式
├── app.js                全部交互：分组渲染、筛选/搜索、悬停聚光、逐月回放、弹窗
├── preview*.png          README 截图
├── data/
│   └── movies.js         生成的 window.MOVIE_DATA（1412 条，约 890 KB）
├── assets/
│   └── posters/<id>.avif  页面用海报（300px 宽 q58；WebP 中间产物只在本地、被 git 忽略）
├── .github/workflows/
│   └── pages.yml          push 到 main 时把静态站发布到 GitHub Pages
├── cache/                （.gitignore，不进仓库）本地原始缓存
│   ├── meta/             豆瓣 rexxar API 原始 JSON（213 条，字段最全）
│   ├── meta_mobile/      豆瓣移动页解析出的条目信息（193 条）
│   ├── meta_tmdb/        TMDB 搜索匹配结果（643 条）
│   ├── meta_imdb/        IMDb suggestion 匹配结果（363 条）
│   └── posters-orig/     封面原图存档（1412 张）
└── scripts/
    ├── fetch_posters.py  抓元数据 + 封面（可断点续抓、限流冷却、四种来源）
    ├── convert_avif.py   从原图批量生成发布用的 AVIF 海报
    └── build_data.py     合并原始记录与缓存，生成 data/movies.js
```

## 打开方式

```bash
cd hero-wall
python3 -m http.server 8000
# 浏览器访问 http://127.0.0.1:8000/
```

（直接双击 `index.html` 也可以：`data/movies.js` 是普通 `<script>`，没有接口请求。）

## 交互

- **悬停放大**：鼠标移到某张海报上，它会被「提层」放大（scale 1.06）并点亮金色外发光，同时弹出浮签（片名 / 我的星级 / 观看日期 / 豆瓣评分 / 年份与类型）；其余海报保持原样不变暗。
- **英雄档案**：点击海报（或聚焦后按 Enter）打开弹窗——大海报、原名与别名、我的星级与打分日期、短评、上映年份 / 豆瓣评分 / 片长 / 制片国家 / 导演 / 主演 / 上映日期 / IMDb 编号 / 类型标签、在豆瓣打开。
  - `Esc` / 点击遮罩 / 右上角 × 关闭，焦点回到刚才的海报；弹窗内 `Tab` 焦点循环。
- **键盘**：`← → ↑ ↓` 在可见海报间移动焦点，`Home / End` 跳到首尾，`/` 聚焦搜索框（`Esc` 清空搜索）。
- **筛选 chips**：全部 · ★5 · ★4 · ★3 · ★2 及以下 · 有短评 · 未评分；计数实时更新，空年份 / 空月份自动收起。
- **搜索**：按片名（中文 / 原名 / 别名）过滤，多关键词空格分隔（如 `哈利 魔法`），过滤后仍保持年 / 月分组。
- **年份索引**：吸顶控制台中的年份条随滚动高亮当前年份（scroll-spy），点击即时跳转；全部年份带条目数。
- **▶ 逐月回放**：从最早一个月开始逐月「登场」——属于该年的年份头与月份出现、卡片按序浮起、月份亮起 `NEW` 印章、自动滚动到最新月份并实时显示已登场数量与年份进度（`x / 12 个月`）。可暂停 / 继续 / 下一月 / 显示全部；结束后可从头重新回放。`prefers-reduced-motion` 下动画自动关闭。
- **响应式**：桌面多列海报网格；手机 3 列紧凑网格、年份条与筛选条横向滑动、弹窗变为纵向抽屉，无横向溢出。

## 设计说明

- **视觉**：近黑的蓝调影院底色 + 顶部一排暖色灯泡；海报用金色渐变胶片框包住，悬停时抬升 + 放大 + 外发光（其余不变暗）；年份用超大衬线数字做水印，月份用吸顶小牌（`07 月 · JUL`）分隔。
- **占位封面**：按 id 生成色相的渐变底 + 片名竖排排版，图片加载失败时会无缝退回占位；当前 1412 条全部有真实封面。
- **性能**：1412 张卡片由一次 `innerHTML` 拼装；图片 `loading="lazy" decoding="async"`；海报统一为 AVIF（300px 宽 q58，1412 张合计 23.7 MB）；实机 Edge 全页滚动后 1412 张图片全部加载成功、0 裂图。
- **安全**：短评、片名等文本全部 `textContent` / 转义写入；外链只拼接 `https://movie.douban.com/subject/<id>/` 与 IMDb 编号链接。
- **无障碍**：弹窗 `role=dialog` + 焦点圈定与归还；年份条 `role=tablist`；海报为 `<button>` 并有完整中文 `aria-label`；支持键盘导航与 `prefers-reduced-motion`。

## 数据管线

原始记录来自本地 doubak 备份里的 `capture/collections.ndjson`（放在项目上级目录，或通过 `--ndjson` 指定），只取 `media=movie` 且 `status=collect` 的 1412 条；`data/movies.js` 里只保留页面展示所需字段，不含账号链接等原始附加字段。

### 1. 抓元数据与封面：`scripts/fetch_posters.py`

| 层级 | 来源 | 能拿到什么 | 说明 |
| --- | --- | --- | --- |
| 1 | 豆瓣 rexxar API `m.douban.com/rexxar/api/v2/movie/<id>?for_mobile=1` | 海报 + 年份/类型/国家/片长/导演/主演/豆瓣评分 | 信息最全，但会 IP 限流（`code 1309 subject_ip_rate_limit`，约 40 次后触发）。`--upgrade-douban` 慢速模式下顺序请求、间隔约 2.3 秒，触发限流后指数退避冷却再继续。 |
| 2 | 豆瓣移动条目页 `m.douban.com/movie/subject/<id>/` | 海报（`og:image`）+ `sub-meta`（国家/类型/上映/片长）+ 豆瓣评分 | 被重定向到 `sec.douban.com` 时自动放弃。 |
| 3 | TMDB 搜索页 `www.themoviedb.org/search`（`curl_cffi` 浏览器指纹） | 海报 + 中文/原名标题 + 年份 | 严格标题匹配；年份只用可信的（zh-CN 地区上映日经常是重映年份，所以对「标题精确」的候选按年份最近宽松兜底）。剧集 `第 N 季` 退化为匹配剧集本体。 |
| 4 | IMDb suggestion `v3.sg.media-imdb.com/suggestion/x/<q>.json` | 海报 + 英文标题 + 年份 + IMDb 编号 | 无需 key；先查拉丁别名、再查中文片名；中文查询会返回英文译名，所以按「精确年份 + 媒体类型 + 排名」锚定，另支持集成本体匹配、字幕片段、缩写 + 年份等查询变体。 |
| 5 | 无 | 字体化占位封面（按 id 取色的渐变 + 片名排版） | 当前无条目使用。 |

原图存档：豆瓣取 `m_ratio_poster`（约 300×450），TMDB 取 `w500`（走同 CDN 的 `tmdb-image-prod.b-cdn.net`），IMDb 取原图；存到 `cache/posters-orig/<id>.jpg`。
页面副本：`fetch_posters.py` 先用 Pillow 缩到 300px 宽写一份本地 WebP 中间产物 `assets/posters/<id>.webp`（被 `.gitignore` 忽略，不进仓库）；`scripts/convert_avif.py` 再从原图生成发布用的 AVIF（quality 58, speed 6）→ `assets/posters/<id>.avif`。
每条记录的来源写入 `data/movies.js` 的 `source` 字段（`douban_api / douban_mobile / tmdb / imdb`），`poster` 为 AVIF 相对路径。

常用命令：

```bash
# 正常抓取（处理还没有海报的条目；豆瓣 API 为主，失败降级）
python3 scripts/fetch_posters.py --interval 2.1

# 只用 TMDB 补齐缺失海报
python3 scripts/fetch_posters.py --fallback-tmdb --interval 1.2

# 只用 IMDb 补齐缺失海报（并行）
python3 scripts/fetch_posters.py --fallback-imdb --workers 4

# 慢速升级：对已用 TMDB/IMDb 兜底的条目逐个尝试豆瓣 API，成功则替换为豆瓣原始封面 + 完整元数据
python3 scripts/fetch_posters.py --upgrade-douban --interval 2.3 --max-block-wait 1800

# 只重跑失败清单
python3 scripts/fetch_posters.py --fallback-imdb --only-failures
```

### 2. 生成 AVIF 副本：`scripts/convert_avif.py`

```bash
python3 scripts/convert_avif.py            # 300px 宽 · quality 58 · speed 6
# avif files: 1412  total=23.7MB  (6 线程约 45 秒)
```

从 `cache/posters-orig/` 的原图重新缩放编码（不是从 WebP 二次压缩）；已存在的 AVIF 默认跳过，`--force` 可重建。AVIF q58 在 300px 尺寸下观感与原尺寸一致，体积约为 WebP q78 的 70%；只有 AVIF 会被提交、发布。

### 3. 生成页面数据：`scripts/build_data.py`

```bash
python3 scripts/build_data.py
# wrote data/movies.js | movies=1412 posters=1412 doubanRating=402 sources={'imdb': 363, 'tmdb': 643, 'douban_api': 213, 'douban_mobile': 193}
```

- **元数据优先级**：豆瓣 API → 豆瓣移动页 → TMDB/IMDb 的标题与年份 → 从 ndjson 的 `intro` 解析兜底。
- `intro` 是一条斜杠分隔的豆瓣条目摘要（上映日期 / 主演 / 国家 / 导演 / 片长 / 又名 / 类型 / 编剧 / 语言），脚本按词表（类型、国家、语言）分类并利用「国家块」「片长」「又名」锚点推断演员与导演；对豆瓣 API 已知的 41 条做对照：类型 41/41、国家 41/41、片长 41/41、导演 27/41（差异主要是剧集的多位分集导演，属于真实补充）。
- 输出字段：`id,title,alt,rating,date,comment,year,release,genres,countries,duration,directors,actors,doubanRating,poster,source`（TMDB 条目附带 `tmdb:"movie|tv/<id>"`，IMDb 条目附带 `imdb:"tt…"`）。

### 4. 本机环境

- Python 3（脚本依赖 `requests`、`Pillow`、`curl_cffi`：`pip install requests pillow curl_cffi`）。
- 无需构建工具；页面端零依赖；页面用到的所有数据与图片都已生成在 `data/` 和 `assets/` 里，不需要 Python 也能直接打开。

## 数据与版权

- 观影记录（评分、日期、短评）来自本人 doubak 备份；条目信息与海报来自豆瓣 / TMDB / IMDb，仅作本地个人存档展示，不用于分发。
- 封面原图完整保留在 `cache/posters-orig/`（与 `assets/posters/` 的 AVIF 副本一一对应）。

## 部署（GitHub Pages）

- 仓库：`git@github.com:est/2007-2021.git`（分支 `main`），线上地址 <https://est.github.io/2007-2021/>。
- `.github/workflows/pages.yml`：push 到 `main` 或手动 `workflow_dispatch` 时，用官方 `actions/configure-pages` + `actions/upload-pages-artifact`（上传仓库根目录）+ `actions/deploy-pages` 发布。
- 仓库设置里 Pages 的 Source 为 **GitHub Actions**；无需构建步骤，推上去就是成品。
