# paper-reading-html

从论文 PDF 生成可以直接在浏览器中阅读的中文精读页。原图、表格和算法按 300 DPI 提取，放在对应讲解旁。支持配套英文版、同章节切换和 GitHub Pages 合集。

## v2.2 阅读页

打开 [ReSET 模板节选](assets/template.html) 可以体验新版。首屏先说明论文解决什么问题，完整题名和出处放在下方。正文用双栏目录、窄屏章节条和分层图注组织长文。点图片可以看原尺寸，按 Esc 回到原来的位置。第五节可以切换三档采样温度，比较两个模型的得分。

- 参阅[改版 diff 和迁移方法](references/reader-v2.2.md)，了解如何保留旧页正文、双语锚点和站内链接。
- `scripts/sync_reader.py` 默认预览差异，加 `--check` 检查漂移，加 `--write` 才同步 v2.2 的通用样式和脚本。
- 源码检查和浏览器检查会验证新版的目录、主题、手机布局、看图、可选交互算例和双语切换。

```bash
# 在仓库根目录验证自带示例
python3 -m pip install pymupdf playwright
python3 -m playwright install chromium
(cd assets && python3 ../scripts/validate.py template.html && python3 ../scripts/render_assert.py template.html)
```

## 用法(A 方案:在 ZCode 里)

装有 ZCode 的机器上,把本仓库放进用户级技能目录即可被自动发现:

```bash
mkdir -p ~/.agents/skills && git clone https://github.com/qqtang-code/paper-reading-html ~/.agents/skills/paper-reading-html
```

然后直接对对话模型说:

- "帮我精读 https://arxiv.org/abs/XXXX.XXXXX 并生成 HTML"
- "精读这篇,并部署到我 github.io 的子路径"
- "把本地这个 PDF 做成精读页"
- 或强制触发:`/paper-reading-html <需求>`

单篇产出包括 HTML 和同目录 `figs/`。新合集条目用 `index.html` 放中文正文，`en.html` 放英文正文。

## 用法(B 方案:手动使用)

不依赖 Agent 时,脚本可独立串联:

```bash
# 1. 下载论文
curl -sL -o paper.pdf "https://arxiv.org/pdf/XXXX.XXXXX"

# 2. 定位图表 → crops.json(图注锚定、双栏感知、输出真实编号 fig1/table1,且默认含图注)
python3 scripts/locate_figs.py paper.pdf crops.json

# 3. 按 crops.json 渲染 300 DPI PNG
python3 scripts/extract_figs.py paper.pdf crops.json figs/

# 4. 几何审计:页号一致 / 像素一致 / 图注包含性 / 边框渗墨 / 覆盖合理性
python3 scripts/verify_crops.py paper.pdf crops.json

# 5. 以 assets/template.html 为骨架填写讲解(样式、图文配合结构已内置)
#    <img src="figs/fig1.png"> 挂在对应讲解段落里

# 6. 校验(两层都要过)
python3 scripts/validate.py 你的页面.html          # 源码层
python3 scripts/render_assert.py 你的页面.html     # 渲染层(需 playwright + chromium)
```

`locate_figs.py` 会打印每条裁剪的警告(`cap-outside` / `edge-ink` / `no-body` / `wide-span`),
有警告就按提示修 rect;`verify_crops.py` 会把"尺寸正常但内容错了"的框判 FAIL。

## 脚本与模板

| 文件 | 作用 |
|---|---|
| `scripts/locate_figs.py` | 定位 Figure/Table → `crops.json`(图注锚定、双栏感知、排除页眉页脚、真实编号) |
| `scripts/extract_figs.py` | `crops.json` → 300 DPI PNG(固定 300,不缩放) |
| `scripts/verify_crops.py` | 几何审计:`crops.json` ↔ PDF ↔ `figs/`(页号/像素/图注包含/边框渗墨/覆盖) |
| `scripts/validate.py` | 源码层校验:图片存在 + 响应式、图表编号 1..N、锚点、标签平衡、空表格壳、**`$..$` 与美元金额冲突**;exit 0=PASS、1=FAIL(推荐项缺项以 WARN 提示) |
| `scripts/render_assert.py` | 渲染层断言:Chromium 加载后核对**金额字面存活**、KaTeX 节点数与错误、破图、横向溢出、console/pageerror;exit 0/1/2 |
| `scripts/check_collection.py` | 合集一致性:门户卡片序号唯一且 DOM 单调、README↔卡片、图数/表数从磁盘重算 |
| `scripts/add_pagerefs.py` | 从 `crops.json` 给每张图注注入原文页码 `span.pgref`(幂等,自动补 CSS) |
| `scripts/vendor_check.py` | 校验 `vendor/lieflat-charts/` 副本完整、许可证随副本分发(CI 也跑) |

| `scripts/sync_reader.py` | 同步 v2.2 模板的三个公共区块，默认只输出 diff |
| `assets/template.html` | 可运行的 ReSET 节选，附 `assets/figs/fig1.png` 和 `assets/crops.json` |
| `references/reader-v2.2.md` | 版式差异、旧页迁移、按章节切换语言和验收方法 |
| `assets/chart-figure.html` | **本页自绘图表的插入片段**(`data-selfchart` + 「本页自绘」标注,复制即用) |
| `references/lieflat-charts.md` | **本页自绘图表的完整规程**:何时画 + 交付契约 + 用法 + 许可说明 |
| `vendor/lieflat-charts/` | 图表法典**副本**(catalog / galleries / tokens / reports,1.4MB,离线可用;PolyForm **非商业**许可) |
| `SKILL.md` | ZCode 技能主体:完整流程与铁律 |

> 同一行里的 `$0.583` 和 `$7.23` 可能被旧版 KaTeX 当成公式边界。新版行内公式用 `\(...\)`，浏览器测试会检查金额是否仍按原文显示。

## 产出规范(铁律)

1. **图片等比缩放、绝不裁剪**:`<img>` 不加固定像素宽高,响应式由 CSS `figure.fig img { max-width:100%; height:auto }` 保证;图片文件本身保持 300 DPI 原图。
2. **图表随讲解内嵌**:每个 Figure/Table 出现在对应讲解段落里(讲原理 → 图/表在旁 → 逐点解读),禁止独立"图表库"章节。
3. **图表不重不漏**:Figure 与 Table 数量与论文一致,图注里的 `Figure N:` / `Table N:` 标签
   1..N 不重不漏(校验器会 FAIL)。若某张图来自作者自绘而非论文,它**不占编号**、必须标
   「本页自绘 / Self-drawn」并带 `data-selfchart="1"`(见第 8 条)。
4. **表格一律用"图"呈现,禁止空表格壳**:每个 Table 页面呈现为
   `<div class="tbl-wrap"><figure class="fig"><img src="figs/tableN.png">…<figcaption>…</figcaption></figure></div>`
   ——图注(标题 + 中文解读)放 figcaption,里面是表格 300 DPI 原图;
   **禁止**为标题再包一层只含 `<caption>` 的空 `<table class="data">` 壳
   (宽度会缩成窄长条,且删除时易误伤嵌套的表格图片)。
   校验器会检测"只有 caption、无内容单元格"的空壳表并判 FAIL;
   术语速查这类真实数据表不受影响(须带 thead/tbody 内容行)。
5. 文本/结构用文件写入,避免 heredoc 转义;超长 HTML 分 part1/part2 写后 cat 合并。
6. **阅读体验**。新页面保留 `data-reader="2.2"`、封面、两套一致的导航、阅读进度和打印样式。使用 `.zh` 或 `.ex` 解释图表，`.pgref` 标页码。保留术语速查、可聚焦的图片和原尺寸看图。
7. **实验对照**。需要切换同一组实验的不同设置时可以用 `.trial`。每个按钮对应一段真实结果，附来源、基线和推算依据，打印时展开所有结果。
8. **自绘图表与论文图表严格区分(可选能力)**:论文给不出一张关键对照/推导视图时,可按
   `references/lieflat-charts.md` 自绘一张(选型与绘制走 `vendor/lieflat-charts/` 的法典)。三条硬规则:
   **不占用 Figure/Table 编号**、**每个数字都能回到原文(推算标「整理/推算」,不得引入论文之外的数字)**、
   **单文件可离线**(优先 SVG/PNG 放 `figs/` 用 `<img>` 引用)。校验器会检查标注与编号合规。
9. **溯源标注(推荐,校验器 WARN 提醒)**:速览章"读数约定"(数字以原文为准,整理/推算显式标注)、上游方法的行内引用、点评章"技术来源一览"表与"未披露、值得补测"清单、每张图注末尾的原文页码(`span.pgref`,脚本注入)。详见 `SKILL.md` 的"溯源与深读增强"。

## 中英双语版(可选)

要求"英文版 / 中英切换 / 面向国际读者"时,在同一论文目录生成 `en.html`(与中文页共用 `figs/`):旗舰论文做**完整英文镜像**(全章节逐段翻译),常规论文做**英文速读版**(速览 + 论文全部图表原图注 + 解读)。语言行为由 `localStorage['pr-lang']` 统一约定——首次访问跟随浏览器语言,之后记住读者选择:

- 精读页顶栏 中/EN 按钮互相跳转,切换时先写偏好再导航;
- 合集门户用"双 span + CSS 显隐"做**页内即时切换**(不复制页面、两种语言都可被搜索引擎索引、首帧前设置语言不闪屏);
- 精读页按文件固定语言。历史分流入口保留既有路径和无脚本兜底链接，切换器直接链接对方正文。

校验器会检查切换器指向的目标文件真实存在。完整模式与代码样例见 `SKILL.md` 第 7 步。

## 部署到 GitHub Pages(可选)

```bash
gh repo create <PaperName>-Project-Page --public --source=. --push
gh api -X POST repos/<user>/<PaperName>-Project-Page/pages \
  -f "source[branch]=main" -f "source[path]=/"
# → https://<user>.github.io/<PaperName>-Project-Page/
```

## 实例

- [ReSET 中文精读](https://qqtang-code.github.io/Paper-Reading-Collection/efficient-inference/reset/)包含 8 张图和 16 张表。
- [PISA 中文版](https://qqtang-code.github.io/Paper-Reading-Collection/attention-kv-cache/pisa/)和[英文版](https://qqtang-code.github.io/Paper-Reading-Collection/attention-kv-cache/pisa/en.html)示范章节映射。
- [双语合集](https://qqtang-code.github.io/Paper-Reading-Collection/)按注意力与 KV 缓存、高效推理、评测基准组织。

## 许可证

MIT。本仓库以"读者的使用体验"为第一优先级:任何环节让你困惑,欢迎开 issue 或 PR。

### 第三方依赖与混合许可(重要)

`vendor/lieflat-charts/` 是 **lieflat-charts** skill 的副本(图表选型 / 模板骨架 / 设计 token),
用于"本页自绘图表"能力。它的许可证是 **PolyForm Noncommercial License 1.0.0(非商业)**,
与本仓库其余部分的 MIT **不同**,且 MIT 无法覆盖它。

因此:**带 `vendor/lieflat-charts/` 的仓库整体只能用于非商业目的**。
- 许可证原文随副本一起分发(`vendor/lieflat-charts/LICENSE`),搬运时不得删改;
- 出处、版本摘要(manifest digest)与刷新方法见 `vendor/lieflat-charts/VENDORED.md`;
- 若要在商业场景使用本仓库,**删掉 `vendor/lieflat-charts/` 即可** —— 其余流程(图表提取、校验、
  中英双语页、部署)没有任何非 MIT 依赖,只是"自绘图表"这一步需要换成别的图表库;
- 上游开发者是「躺在废墟里」,公开分发用它产出的图表内容时请署名。

自检:`python3 scripts/vendor_check.py`(CI 也会跑)。