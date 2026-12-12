# 阅读页 v2.2 改版差异与迁移

新版参考 [MSA2](https://qqtang-code.github.io/Paper-Reading-Collection/attention-kv-cache/msa2/) 和 [MFlashKV](https://qqtang-code.github.io/Paper-Reading-Collection/efficient-inference/mflashkv/) 的阅读顺序。可查看[合集 19 篇中英文页面的实际 diff](https://github.com/qqtang-code/Paper-Reading-Collection/commit/bdc8d9c4cd9659720d922aa3b1d709077a8e8b5f)，也可在本地打开 [ReSET 节选](../assets/template.html) 调试。

## 这次改了什么

| 阅读环节 | 旧页常见布局 | v2.2 |
|---|---|---|
| 了解问题 | 长论文题名、摘要和全部署名挤在一起 | 短名、机制副题、一个问题、主题标签、原文与署名依次出现。长导读可以折叠 |
| 找章节 | 桌面顶栏和正文目录，手机可能隐藏跳转 | 目录列出所有章节。桌面跳转和窄屏章节条列出相同的主要章节，滚动时同步高亮 |
| 读长文 | 文字和大图共用宽栏 | 正文最大净宽 894px。数字卡写明比较基线，图注分隔线下区分原句、解读和页码 |
| 看细节 | 点击图片后只适应屏幕 | 再次点击按原尺寸查看点击处。键盘 Enter 或空格打开，Z 切换尺寸，Esc 关闭并归还焦点 |
| 对照证据 | 读者来回查表 | 可选的 `.trial` 在同一位置切换实验条件和结果，打印时展开全部结果 |
| 读双语 | 切换后从页首开始 | 记录语言偏好并跳到对应章节，速读版可按语义合并映射 |
| 验收 | 旧页面部分体验项只告警 | 新版标记启用结构和 Chromium 交互断言。无标记的存档页沿用旧检查 |

## 首次迁移旧版

先确定要改的是正文。目录下的 `index.html` 有时只负责语言分流。若存在 `location.replace`，找到真正承载 `<section>` 的中文文件和 `en.html`，保留旧入口。

1. 记录各版本每节的 ID、正文、公式、图片路径和替代文字、图表编号、表格单元格、原文链接和图注。单独保存现有工作区差异。通过原 PDF、现有导读和正文核实首屏信息。
2. 复制模板的顶栏、封面、正文容器、看图弹层和公共区块。移入原目录和各节，保留原顺序、原锚点及脚注。更新语言、标题、社交分享地址和返回合集链接。每篇单独写副题与问题。已有长导读可用原生 `details` 展开。
3. 沿用原来的 KaTeX 资源路径、分隔符及加载顺序。旧页若在交互脚本中初始化离线 KaTeX，先把初始化拆成独立脚本。把论文专有样式和脚本放在三个公共区块之外。检查代码片段、推导、表格、自绘图、美元和中英切换。
4. 完成结构迁移后再加 `data-reader="2.2"`。同一章节用相同 ID，速读版见下方映射。逐节与基线核对，确认只改动预期内容。避免借改版重新编号或丢失原有手写批注。

### 最小结构 diff

以下是节选。完整 CSS、脚本、弹层和语义结构以 `assets/template.html` 为准。

```diff
-<html lang="zh-CN">
+<html lang="zh-CN" data-reader="2.2">
-<body>
+<body id="top">
-<header class="hero" id="top">
+<header class="hero system">
   <div class="wrap">
-    <h1>ReSET: Accurate Latency-Critical NVFP4 Reasoning via Step-Aware Temperature Scaling</h1>
+    <div class="kicker"><a href="../../index.html">← 论文精读合集</a><span>高效推理</span></div>
+    <h1>ReSET<small>按推理步骤调整采样温度</small></h1>
+    <div class="subtitle">量化后，一个数字采错就可能改变整道题的答案。怎样在解码时减少这类错误？</div>
+    <div class="topics"><span class="pill">NVFP4</span><span class="pill">步骤熵</span></div>
+    <div class="meta">
+      <a class="paper" href="https://arxiv.org/abs/2606.13233" lang="en">ReSET: Accurate Latency-Critical NVFP4 Reasoning via Step-Aware Temperature Scaling ↗</a>
+      <span>Sihwa Lee, Janghwan Lee, Donghoon Yoo et al.</span>
+    </div>
   </div>
 </header>
-<div class="wrap">
+<main class="wrap">
```

正文结束用 `</main>` 闭合。`hero model` 是藏蓝色，`hero system` 是深青色，`hero benchmark` 是靛紫色。合集页面中的 `../../index.html` 按实际目录层级调整。使用模板节选时替换所有 ReSET 内容、`example_paper.pdf`、图表和裁剪坐标。

### 双语映射

中文 4 节、英文 3 节时，若中文第 2、3 节合并为英文第 2 节，可这样链接。列表按本页完整章节顺序排列，独立于顶栏跳转数。

```html
<!-- 中文版 -->
<a class="lang-toggle" href="en.html" hreflang="en" data-sections="s1 s2 s2 s3">EN</a>
<!-- 英文版 -->
<a class="lang-toggle" href="index.html" hreflang="zh-CN" data-sections="s1 s2 s4">中文</a>
```

## 后续同步通用样式和脚本

`scripts/sync_reader.py` 用模板中的 `reader-theme`、`reader-style`、`reader-script` 覆盖页面内同名区块。仅接受显式列出的 v2.2 页面。该工具会保留区块外的正文、目录、署名、封面、专用代码和 KaTeX。首次迁移不适用此命令。

在精读页目录运行，`SKILL_DIR` 指向本技能仓库。历史文件名按实际替换。

```bash
python3 "$SKILL_DIR/scripts/sync_reader.py" index.html en.html
python3 "$SKILL_DIR/scripts/sync_reader.py" --write index.html en.html
python3 "$SKILL_DIR/scripts/sync_reader.py" --check index.html en.html
python3 "$SKILL_DIR/scripts/validate.py" index.html en.html
python3 "$SKILL_DIR/scripts/render_assert.py" index.html en.html
```

第一行只输出 unified diff。`--write` 在整批输入通过检查后写入改动。`--check` 无差异时返回 0，有差异时列出文件并返回 1。输入无效、版本不符、重复或缺少区块时返回 2。

## 发布前后

- 本地对比迁移前后的章节、图片、公式、表格数据和链接。检查窄屏、长标题、深色主题、图像放大和浏览器打印预览。宽表和长公式允许容器内滚动，页面本身应保持视口宽度。KaTeX 的绝对定位 MathML 需要由 `.katex{position:relative}` 限定，避免整页被撑宽。
- 合集根目录运行 `python3 "$SKILL_DIR/scripts/check_collection.py" .`。检查 `git diff --cached`，只提交本次改动。
- 等 GitHub Pages 的构建提交与推送提交一致、状态为 `built` 后，执行 `python3 verify_live.py`。分流入口和实际语言文件均应列入核验。必要时对比部署后的 HTML 和该提交中的文件。
