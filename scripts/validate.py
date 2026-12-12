#!/usr/bin/env python3
"""Validate a paper-reading HTML page: images, figures, tables, anchors, tags.

Usage:
    validate.py page.html [sibling.html ...]

Passing several files validates them as a *pair/set*: bilingual pages link to
each other with <a class="lang-toggle" href="en.html">, so validating one file
alone would fail on a sibling that is being produced in parallel. When the
siblings are given, a lang-toggle target that matches one of them counts as
resolved (this removes the chicken-and-egg between index.html and en.html).

Exit codes:
    0 = PASS, 1 = FAIL (problems printed to stdout), 2 = usage error.
"""
import os
import re
import sys
from collections import Counter
from html.parser import HTMLParser


# ---------------------------------------------------------------------------
# dollar-vs-math conflict detection
# ---------------------------------------------------------------------------
# KaTeX auto-render can be wired with `{left:'$', right:'$'}` as an inline
# delimiter. That is fine for a page whose only `$` are genuine math, but a page
# that also reports USD costs (`$0.583`, `$7.23`, …) has its dollar signs paired
# up as formulas: every second amount opens a span and the prose in between is
# rendered as italic gibberish. The failure is invisible to source-level checks
# (the HTML is perfectly valid), so it must be detected here.
#
# Detection strategy: simulate the delimiter pairing the renderer performs, then
# judge whether any resulting span is prose rather than math. Genuine math
# contains LaTeX commands / operators / single-letter symbols; prose contains
# multi-letter words or CJK characters.

_MATH_FUNCS = {"sin", "cos", "tan", "log", "exp", "max", "min", "arg",
               "lim", "sup", "inf", "det", "mod", "gcd", "sec", "csc", "cot",
               "frac", "sqrt", "cdot", "times", "approx", "text", "mathrm",
               "begin", "end", "left", "right", "quad", "qquad", "sum", "prod"}
# words that essentially never appear inside genuine inline math
_PROSE_WORDS = {"the", "and", "for", "with", "compared", "than", "from", "that",
                "this", "which", "while", "where", "cost", "costs", "instance",
                "instances", "tokens", "token", "accuracy", "input", "output"}
_CJK = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")


def _strip_noise(src):
    """Remove script/style/comment blocks — their `$` are not prose."""
    src = re.sub(r"<script\b.*?</script>", " ", src, flags=re.S | re.I)
    src = re.sub(r"<style\b.*?</style>", " ", src, flags=re.S | re.I)
    src = re.sub(r"<!--.*?-->", " ", src, flags=re.S)
    return src


def _inline_dollar_delimiter_enabled(src):
    """True when the page wires KaTeX with $...$ as an inline delimiter."""
    return bool(re.search(r"left\s*:\s*['\"]\$['\"]\s*,\s*right\s*:\s*['\"]\$['\"]", src))


def _math_looking(span):
    """Heuristic: does this `$…$` span look like math rather than prose?

    Judged by removing LaTeX syntax, then looking for content that only prose
    would have: CJK characters, or English function/content words. Short
    identifiers (``x``, ``wp``, ``N_k``) and LaTeX commands are treated as math
    so that legitimate pages are never flagged.
    """
    s = span.strip()
    if not s:
        return True
    if len(s) > 300:
        return False
    # strip text-in-math wrappers first: \text{块数} / \mathrm{prefill} are legal math
    s_probe = re.sub(r"\\(?:text|mathrm|mathbf|mathit|mbox|operatorname)\s*\{[^{}]*\}", " ", s)
    if _CJK.search(s_probe):
        return False
    # a backslash command anywhere is a strong signal that this is real LaTeX
    if re.search(r"\\[A-Za-z]+", s_probe):
        return True
    plain = re.sub(r"\{[^{}]*\}", " ", s_probe)
    plain = re.sub(r"[_^]", " ", plain)
    hits = 0
    for word in re.findall(r"[A-Za-z]{3,}", plain):
        low = word.lower()
        if low in _MATH_FUNCS:
            continue
        # >=4 letters, or an explicit prose stopword, counts as prose evidence
        if len(low) >= 4 or low in _PROSE_WORDS:
            hits += 1
    return hits < 2


def check_dollar_math_conflict(src):
    """Return a list of human-readable problems for `$..$` swallowing USD amounts."""
    if not _inline_dollar_delimiter_enabled(src):
        return []

    body = _strip_noise(src)
    # blank out display math $$…$$ so its dollars are not counted as inline ones
    body = re.sub(r"\$\$.*?\$\$", " ", body, flags=re.S)
    # an escaped \$ is a literal dollar sign, not a delimiter
    body = body.replace("\\$", "\x00")

    positions = [m.start() for m in re.finditer(r"\$", body)]
    problems = []
    if len(positions) % 2:
        problems.append(
            f"unbalanced `$` count ({len(positions)}) while KaTeX uses $..$ as an inline "
            f"delimiter — one amount will swallow the rest of the paragraph; use \\(...\\) "
            f"for inline math and remove the $..$ delimiter")
        return problems

    suspects = []
    for i in range(0, len(positions), 2):
        a, b = positions[i], positions[i + 1]
        span = body[a + 1:b]
        if not _math_looking(span):
            text = " ".join(span.split())[:60]
            suspects.append(text)

    if suspects:
        shown = "; ".join(f"“{s}”" for s in suspects[:3])
        more = f" (+{len(suspects) - 3} more)" if len(suspects) > 3 else ""
        problems.append(
            f"`$..$` inline delimiter conflicts with {len(suspects)} USD amount(s): the "
            f"renderer would typeset the prose between them as italic math "
            f"(e.g. {shown}{more}). Report the costs literally and use \\(...\\) for "
            f"real inline math, then drop the {{left:'$',right:'$'}} delimiter entry")
    return problems


# ---------------------------------------------------------------------------
# crops.json ↔ page cross-check
# ---------------------------------------------------------------------------
_EXHIBIT_KEY = re.compile(r"^(fig|table|algo)\d+$")


def check_crops_coverage(path, src):
    """Report (as warnings) exhibits whose crops.json wiring is incomplete.

    crops.json drives add_pagerefs.py / verify_crops.py, so a mismatch means some
    exhibit cannot get a source page ref or a geometric audit. It does not break
    the rendered page, so this stays advisory rather than failing the build.
    """
    crops_path = os.path.join(os.path.dirname(os.path.abspath(path)), "crops.json")
    if not os.path.exists(crops_path):
        return []
    import json
    try:
        with open(crops_path, encoding="utf-8") as f:
            keys = set(json.load(f).keys())
    except (ValueError, OSError):
        return [f"crops.json next to the page is unreadable ({crops_path})"]

    referenced = set()
    for m in re.finditer(r'<img src="figs/([^"/]+)\.png"', src):
        if _EXHIBIT_KEY.match(m.group(1)):
            referenced.add(m.group(1))

    warns = []
    uncovered = sorted(referenced - keys)
    if uncovered:
        warns.append(
            f"{len(uncovered)} embedded exhibit(s) missing from crops.json: {uncovered} — "
            f"add entries so scripts/add_pagerefs.py can give them a source page ref "
            f"and scripts/verify_crops.py can audit their crop boxes")
    unused = sorted(keys - referenced)
    if unused:
        warns.append(f"crops.json entries not embedded on this page: {unused}")
    return warns


# ---------------------------------------------------------------------------
# Opt-in v2.2 reader contract
# ---------------------------------------------------------------------------
class _Reader22(HTMLParser):
    """Collect scoped elements without treating a nested </div> as the end
    of the entire hero, navigation strip or interactive example."""
    VOID = set("area base br col embed hr img input link meta param source track wbr".split())

    def __init__(self):
        super().__init__()
        self.stack = []
        self.ids = Counter()
        self.sections, self.jumps, self.mobile, self.toc = [], [], [], []
        self.cover = set()
        self.headlines = 0
        self.progress = False
        self.trials = []

    def inside(self, tag=None, cls=None):
        return any((not tag or t == tag) and (not cls or cls in classes)
                   for t, classes, _ in self.stack)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").split()
        ident = attrs.get("id")
        if ident:
            self.ids[ident] += 1
        if tag == "h1" and self.inside("header", "hero"):
            self.headlines += 1
        if tag == "section":
            self.sections.append("#" + (ident or ""))
        if self.inside("nav", "topbar") and ident == "readProgress":
            self.progress = True
        if tag == "a":
            href = (attrs.get("href") or "").strip()
            if self.inside("nav", "topbar"):
                if "jump" in classes:
                    self.jumps.append(href)
                if self.inside(cls="linkbar"):
                    self.mobile.append(href)
            if self.inside("nav", "toc") and href.startswith("#"):
                self.toc.append(href)
            if ("paper" in classes and self.inside("header", "hero")
                    and self.inside("div", "meta") and href and not href.startswith("#")):
                self.cover.add("div.meta a.paper[href]")

        polite = attrs.get("aria-live") == "polite"
        if "trial" in classes:
            self.trials.append(Counter())
        if self.inside(cls="trial"):
            trial = self.trials[-1]
            if tag == "button" and self.inside(cls="choices"):
                trial["buttons"] += 1
            if "result" in classes:
                trial["results"] += 1
                if not polite and not any(live for _, _, live in self.stack):
                    trial["silent"] += 1

        if tag not in self.VOID:
            self.stack.append((tag, classes, polite))

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break

    def handle_data(self, text):
        if text.strip() and self.inside("header", "hero"):
            if self.inside("h1"):
                self.cover.add("h1 small" if self.inside("small") else "h1 short name")
            if self.inside("div", "subtitle"):
                self.cover.add("div.subtitle")
            if self.inside("div", "meta") and self.inside("a", "paper"):
                self.cover.add("paper title")


def check_reader22(src):
    """Only marked pages opt in. Archived readers retain their old checks."""
    reader = _Reader22()
    reader.feed(_strip_noise(src))
    reader.close()
    errors = []
    duplicates = sorted(i for i, n in reader.ids.items() if n > 1)
    if duplicates:
        errors.append(f"duplicate ids: {duplicates}")
    if reader.headlines != 1:
        errors.append("header.hero must have exactly one h1")
    required = {"h1 short name", "h1 small", "div.subtitle", "div.meta a.paper[href]", "paper title"}
    if required - reader.cover:
        errors.append(f"missing header.hero content: {sorted(required - reader.cover)}")
    if not reader.progress:
        errors.append("missing reading progress bar .topbar #readProgress")
    css = "\n".join(re.findall(r"<style\b[^>]*>(.*?)</style>", src, re.S | re.I))
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    if not re.search(r"figure\.fig\s+figcaption\s*\{[^}]*\bborder-top\s*:\s*"
                     r"1px\s+solid\s+var\(\s*--border\s*\)", css):
        errors.append("missing figure.fig figcaption divider (border-top:1px solid var(--border))")

    # The compact desktop and mobile strips may show a subset of a long TOC.
    if not reader.jumps or reader.jumps != reader.mobile:
        errors.append(f"topbar .jump anchors {reader.jumps} and .linkbar anchors "
                      f"{reader.mobile} must match and be nonempty")
    for label, links in ((".jump", reader.jumps), (".toc", reader.toc)):
        if len(links) != len(set(links)):
            errors.append(f"duplicate {label} links: {links}")
    unresolved = [s for s in reader.toc if s[1:] not in reader.ids]
    if unresolved:
        errors.append(f"unresolved .toc links: {unresolved}")
    missing = [s for s in reader.sections if s not in reader.toc or s == "#"]
    if not reader.sections or missing:
        errors.append(f".toc must include every section id; missing: {missing}")
    if [s for s in reader.toc if s in reader.jumps] != reader.jumps:
        errors.append(".jump anchors must be a subset of .toc links in reading order")

    for i, trial in enumerate(reader.trials, 1):
        if trial["buttons"] < 2 or trial["buttons"] != trial["results"]:
            errors.append(f"trial #{i}: expected one .result per .choices button (at least two); "
                          f"got {trial['buttons']} buttons and {trial['results']} results")
        if trial["silent"]:
            errors.append(f'trial #{i}: each .result needs an aria-live="polite" region')
    return errors


# ---------------------------------------------------------------------------
# page validation
# ---------------------------------------------------------------------------
def validate_one(path, siblings=()):
    src = open(path, encoding="utf-8").read()
    problems, warns = [], []

    # 1. images exist; responsive comes from the CSS rule (figure.fig img), not inline attrs
    imgs = re.findall(r'<img src="([^"]+)"', src)
    missing = [i for i in imgs if not os.path.exists(i)]
    if missing:
        problems.append(f"missing images: {missing}\n"
                        f"        (run validate.py from the directory containing the HTML, so relative paths like figs/ resolve)")
    if not re.search(r"figure\.fig\s+img\s*\{[^}]*max-width:\s*100%[^}]*height:\s*auto", src):
        problems.append("missing CSS rule 'figure.fig img {max-width:100%; height:auto}'")
    # no fixed pixel width / height attributes on any img
    fixed = re.findall(r"<img[^>]*\b(width|height)=", src)
    if fixed:
        problems.append(f"img tags with fixed width/height attrs: {len(fixed)}")

    # 2. figures & figcaptions
    n_fig = len(re.findall(r'<figure class="fig"', src))
    n_cap = len(re.findall(r"<figcaption>", src))
    if n_fig != n_cap:
        problems.append(f"figures={n_fig} but figcaptions={n_cap}")

    # 2b. orphan zoom-hint: the "click any image" hint promises an interactive figure
    # in its own section. A section that carries the hint but no <figure> is what a
    # real page shipped with — the prose walked through Figure 1 in detail, the hint
    # was there, and the figure itself had drifted into a later section, so readers
    # were told to click an image that was not on the page. Precise rule, no false
    # positives: every legitimate page puts the hint next to a figure.
    for m in re.finditer(r'<section[^>]*\bid="([^"]+)"[^>]*>(.*?)</section>', src, re.S):
        sec_id, sec = m.group(1), m.group(2)
        if "zoom-hint" in sec and '<figure class="fig"' not in sec:
            problems.append(
                f"section #{sec_id} carries a zoom-hint but contains no <figure> — the hint "
                f"tells readers to click an image that is not in this section; move that "
                f"section's figure back here or move the hint next to the figure")

    # 2c. near-duplicate adjacent paragraphs: a long "read Figure N" paragraph plus a
    # rewritten shorter copy of it is a classic editing leftover — the page then states
    # the same thing twice in a row. Threshold 0.60 on len>=40 paragraphs flagged
    # exactly the two real instances (zh + en of the same page) across the collection.
    paras = re.findall(r"<p(?:\s[^>]*)?>(.*?)</p>", re.sub(r"<script\b.*?</script>", " ", src, flags=re.S), re.S)
    def _plain(t):
        t = re.sub(r"<[^>]+>", "", t)
        t = re.sub(r"&[a-zA-Z#0-9]+;", " ", t)
        return re.sub(r"\s+", "", t)
    prev_txt, prev_i = None, 0
    for i, para in enumerate(paras):
        cur = _plain(para)
        if len(cur) < 40:
            prev_txt = None
            continue
        if prev_txt is not None:
            import difflib as _dl
            ratio = _dl.SequenceMatcher(None, prev_txt, cur).ratio()
            if ratio >= 0.60:
                warns.append(
                    f"paragraphs #{prev_i} and #{i} are {ratio:.0%} identical "
                    f"({len(prev_txt)}/{len(cur)} chars) — likely an editing leftover that "
                    f"states the same thing twice; keep one")
        prev_txt, prev_i = cur, i

    # 3. data tables (real <table> with a "Table N" caption) numbered 1..N complete
    caps = sorted(int(m.group(1)) for m in re.finditer(r"<caption>Table\s*(\d+)", src))
    if caps != list(range(1, len(caps) + 1)):
        problems.append(f"table captions not 1..N complete: {caps}")

    # 3b. exhibit labels inside figcaptions (<b>Figure N:</b> / <b>Table N:</b>) must also
    # run 1..N with no gaps or duplicates: these are the paper's own exhibits, and a
    # missing or duplicated number means an exhibit was dropped or mislabelled.
    exhibit_sets = {}
    for kind in ("Figure", "Table", "Algorithm"):
        labels = sorted(int(m.group(1)) for m in re.finditer(rf"<b>{kind}\s*(\d+):", src))
        exhibit_sets[kind] = labels
        if labels != list(range(1, len(labels) + 1)):
            problems.append(f"{kind} labels not 1..N complete: {labels}")

    # 3c. self-drawn charts (data-selfchart): must announce themselves as the editor's
    # work, and must NOT consume a Figure/Table number — otherwise the 1..N checks above
    # break and readers mistake an editor's chart for one from the paper.
    # Contract: references/lieflat-charts.md
    selfcharts = re.findall(r'<figure class="fig"[^>]*data-selfchart[^>]*>.*?</figure>', src, re.S)
    for i, blk in enumerate(selfcharts, 1):
        cap = re.search(r"<figcaption>.*?</figcaption>", blk, re.S)
        cap_txt = cap.group(0) if cap else ""
        if not re.search(r"本页自绘|Self-drawn", cap_txt):
            problems.append(f"self-drawn chart #{i} is missing the '本页自绘 / Self-drawn' "
                            f"label in its figcaption (readers must be able to tell it apart "
                            f"from the paper's own exhibits)")
        numbered = re.search(r"<b>(Figure|Table)\s*(\d+):", cap_txt)
        if numbered:
            problems.append(f"self-drawn chart #{i} carries a paper exhibit number "
                            f"({numbered.group(1)} {numbered.group(2)}) — self-drawn charts "
                            f"must not consume the 1..N numbering; use a descriptive title")

    # 4. anchors
    ids = set(re.findall(r'id="([^"]+)"', src))
    hrefs = set(re.findall(r'href="#([^"]+)"', src))
    missing_anchors = sorted(hrefs - ids)
    if missing_anchors:
        problems.append(f"missing anchors: {missing_anchors}")

    # 5. tag balance
    for tag in ["section", "table", "figure", "div", "ul", "ol"]:
        o = len(re.findall(rf"<{tag}[ >]", src))
        c = len(re.findall(rf"</{tag}>", src))
        if o != c:
            problems.append(f"<{tag}> open={o} close={c}")

    # 5b. no "empty caption shells": a table that has a <caption> but no content
    # cells (<thead>/<tbody>/<td>/<tr>) is a caption-only shell — it shrinks to
    # min-content width and renders the title as a long narrow column, and it
    # invites scripts to accidentally delete nested <figure> images. Real data
    # tables (e.g. the glossary) carry cells and are unaffected.
    empty_shells = 0
    for m in re.finditer(r'<table\b[^>]*class="data"[^>]*>.*?</table>', src, re.S):
        body = m.group(0)
        if not re.search(r"<(thead|tbody|td|tr|th)\b", body):
            empty_shells += 1
    if empty_shells:
        problems.append(f"empty caption-shell tables found: {empty_shells} — "
                        f"tables must be real data tables (with cells) or be rendered as "
                        f"<figure class='fig'><img src='figs/tableN.png'>… plus figcaption; "
                        f"never nest a caption-only <table> around a table-image figure")

    # 5c. crops.json coverage (only when the file is present next to the page)
    warns += check_crops_coverage(path, src)

    # 6. key-numbers spot check (options: pass via env or skip)
    spot = os.environ.get("SPOT_CHECKS", "")
    for v in [s for s in spot.split(",") if s]:
        if v not in src:
            problems.append(f"missing spot value: {v}")

    # 7. reader experience layer (v2 template features)
    feats = {
        "dark mode css": 'data-theme="dark"' in src,
        "theme toggle button": "theme-toggle" in src,
        "sticky topbar": 'class="topbar"' in src,
        "back-to-top": 'id="backTop"' in src,
        "lightbox": 'id="lightbox"' in src and 'id="lbClose"' in src,
        "image zoom wiring": "figure.fig img" in src and "cursor:zoom-in" in src,
        "glossary section": 'id="s9"' in src,
        "print styles": "@media print" in src,
        "og meta": "og:title" in src,
    }
    missing_feats = [k for k, ok in feats.items() if not ok]
    if missing_feats:
        problems.append(f"missing reader-experience features: {missing_feats}")

    # The v2.2 template makes the reading-comfort layer mandatory.
    reader22 = re.search(r"""<html\b[^>]*\sdata-reader\s*=\s*['"]2\.2['"]""",
                         _strip_noise(src), re.I)
    if reader22:
        problems += check_reader22(src)

    # 7c. v2.1 reading-comfort layer. Checked as WARN, not FAIL: pages produced by an
    # older template are still perfectly readable, and forcing a rebuild of every
    # archived page just to pick these up would churn the collection. A page that
    # *claims* the new features but wires them wrong is caught below instead.
    v21 = {
        "阅读进度条 (#readProgress)": 'id="readProgress"' in src,
        "窄屏章节条 (.linkbar)": 'class="linkbar"' in src,
        "图注层级 (分割线而非卡片)":
            "figure.fig figcaption" in src and "border-top:1px solid var(--border)" in src,
    }
    missing_v21 = [k for k, ok in v21.items() if not ok]
    if not reader22 and missing_v21:
        warns.append(f"v2.1 阅读体验件缺失(旧模板产物可忽略,新页面建议补全):{missing_v21}")

    # 7d. .linkbar must mirror .jump anchors: the phone navigator is a separate
    # element, so adding a section to one and forgetting the other leaves that
    # section unreachable on mobile — a silent, hard-to-notice defect.
    jump_hrefs = re.findall(r'<a class="jump" href="#([^"]+)"', src)
    bar_blk = re.search(r'<div class="linkbar".*?</div>', src, re.S)
    if not reader22 and jump_hrefs and bar_blk:
        bar_hrefs = re.findall(r'href="#([^"]+)"', bar_blk.group(0))
        if jump_hrefs != bar_hrefs:
            problems.append(
                f"topbar .jump anchors {jump_hrefs} != .linkbar anchors {bar_hrefs} — "
                f"the two chapter navigators must list the same sections in the same order, "
                f"otherwise some sections are unreachable on phones")

    # 7b. language switcher: a lang-toggle link must point at an existing local file
    # (a switcher whose href 404s is a broken bilingual edition; the portal's
    # <button class="lang-toggle"> is inline-i18n and has no href, so it's skipped)
    sibling_names = {os.path.basename(s) for s in siblings}
    for m in re.finditer(r'<a\b[^>]*\bclass="lang-toggle"[^>]*>', src):
        h = re.search(r'href="([^"]+)"', m.group(0))
        if not h:
            continue
        href = h.group(1)
        if href.startswith(("http", "#", "mailto:", "javascript:")):
            continue
        if os.path.exists(href) or os.path.basename(href) in sibling_names:
            continue
        problems.append(f"lang-toggle target missing: {href} "
                        f"(the language switcher must link to an existing edition file; if the "
                        f"bilingual edition is not produced yet, drop a skeleton file first or "
                        f"validate the pair: validate.py zh.html en.html)")

    # 8. abbr terms recommended (at least a few for tutorial value; 0 is suspicious)
    if src.count("<abbr title=") == 0:
        problems.append("no <abbr> terms found — add hover-glosses for abbreviations in the prose")

    # 9. formula rendering (KaTeX) + no unicode combo-char math
    # Accept either the CDN bundle or a locally vendored copy: pages promised to
    # work offline vendor assets/katex/, and that is a legitimate (often required)
    # choice, not a defect.
    has_katex_css = ("katex@0.16.22/dist/katex.min.css" in src
                     or re.search(r'href="[^"]*(?:^|/)katex(?:\.min)?\.css"', src))
    if not has_katex_css or "renderMathInElement" not in src:
        problems.append("missing KaTeX wiring (css/js/auto-render) — formulas won't render")
    for ch in ["\u0124", "\u0304", "\u2080"]:  # Ĥ, combining macron, subscript zero
        if ch in src.split("</style>")[-1]:
            problems.append(f"unicode math combo char U+{ord(ch):04X} still in body — replace with KaTeX")
    if re.search(r'class="cases"', src):
        problems.append("old HTML .cases formula blocks present — migrate to KaTeX display math")

    # 9c. `$..$` inline delimiter vs literal USD amounts (the silent italic-garbage bug)
    problems += check_dollar_math_conflict(src)

    # 9b. source page refs: all-or-none. A page that labels some exhibits with the
    # source page (span.pgref) but not others is half-traceable; 0 refs stays legal
    # for pages built before this convention.
    pg = src.count('class="pgref"')
    if 0 < pg < n_cap:
        problems.append(f"only {pg} of {n_cap} figcaptions carry a source page ref (span.pgref) — "
                        f"add them for every exhibit (scripts/add_pagerefs.py) or none")

    # 10. recommended practices — reported as WARN only, never fail the build
    body = src.split("</style>")[-1]
    if "读数约定" not in src and "Reading conventions" not in src:
        warns.append("reading-conventions note (读数约定 / Reading conventions) — recommended for every page")
    if "et al." not in body:
        warns.append('inline citations like "(Author et al., 2024)" — attribute upstream methods to their papers')
    if pg == 0:
        warns.append("source page refs in figcaptions (span.pgref) — run scripts/add_pagerefs.py")
    if not any(k in body for k in ("值得补测", "未披露", "worth testing", "Not disclosed")):
        warns.append('"not disclosed / worth testing" list in the commentary — recommended')
    # every exhibit should be traceable to a source: either a paper Figure/Table label,
    # or an explicit self-drawn label (see references/lieflat-charts.md)
    unlabelled = 0
    for m in re.finditer(r'<figure class="fig"[^>]*>(.*?)</figure>', src, re.S):
        blk = m.group(1)
        if re.search(r"<b>(Figure|Table|Algorithm)\s*\d+:", blk):
            continue
        if re.search(r"本页自绘|Self-drawn", blk):
            continue
        unlabelled += 1
    if unlabelled:
        warns.append(f"{unlabelled} figure(s) with no 'Figure N:' / 'Table N:' label and no "
                     f"'本页自绘 / Self-drawn' marker — label every exhibit so readers know "
                     f"whether it comes from the paper")

    stats = {
        "exhibits": n_fig,
        "figure_labels": exhibit_sets["Figure"],
        "table_labels": exhibit_sets["Table"],
        "algorithm_labels": exhibit_sets["Algorithm"],
        "data_tables": len(caps),
        "images": len(imgs),
        "selfcharts": len(selfcharts),
    }
    return problems, warns, stats


def _fmt_exhibits(s):
    parts = []
    for kind, key in (("Figure", "figure_labels"), ("Table", "table_labels"), ("Algorithm", "algorithm_labels")):
        labels = s[key]
        if labels:
            parts.append(f"{kind} 1..{labels[-1]}" if labels == list(range(1, len(labels) + 1))
                         else f"{kind} {labels}")
    return " + ".join(parts) if parts else "none"


def main():
    paths = sys.argv[1:] or ["res.html"]
    for p in paths:
        if not os.path.exists(p):
            print(f"FAIL\n - file not found: {p}\n"
                  f"        (run validate.py from the directory containing the HTML, so "
                  f"relative paths like figs/ resolve)", file=sys.stderr)
            sys.exit(2)

    total_problems, total_warns = 0, 0
    for path in paths:
        problems, warns, stats = validate_one(path, siblings=paths)
        label = f"[{path}] " if len(paths) > 1 else ""
        if problems:
            print(f"{label}FAIL")
            for p in problems:
                print(" -", p)
            total_problems += len(problems)
        else:
            print(f"{label}PASS: exhibits={stats['exhibits']} "
                  f"({_fmt_exhibits(stats)}), data-tables={stats['data_tables']}, "
                  f"images={stats['images']}, anchors ok")
            if stats["selfcharts"]:
                print(f"      self-drawn charts (data-selfchart)={stats['selfcharts']} — "
                      f"labelled, not consuming exhibit numbers")
        for w in warns:
            print(f"{label}WARN (recommended): {w}")
        total_warns += len(warns)

    if total_problems:
        sys.exit(1)


if __name__ == "__main__":
    main()
