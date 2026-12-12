#!/usr/bin/env python3
"""Render-level assertions for a paper-reading page.

`validate.py` is a *source* checker: it parses HTML and regexes. That is blind to
failures that only exist after the browser runs — the page can be perfectly valid
HTML, pass every source check, and still render as garbage. The canonical example
is a KaTeX `$..$` inline delimiter colliding with literal USD amounts: every
second dollar sign opens a formula and the prose in between is typeset as italic
math. Nothing in the source looks wrong.

This script loads the page in headless Chromium and asserts what the reader
actually sees:

    1. every ``figure.fig`` image decodes (naturalWidth > 0)
    2. every dollar amount in the source still appears literally in the rendered
       text (catches delimiter collisions)
    3. the number of KaTeX nodes matches the number of math expressions in the
       source, and no ``.katex-error`` node exists
    4. no leftover ``\\(`` / ``\\)`` delimiters leak into visible text
    5. the page does not scroll horizontally
    6. no console errors / page errors
    7. pages marked data-reader="2.2" work at desktop and phone widths, including
       navigation, theme, image zoom, and optional trial and language controls

Exit codes:
    0 = PASS
    1 = FAIL (a rendered assertion failed, or a referenced local asset is absent)
    2 = environment/usage error (page missing, Playwright/Chromium not installed,
        KaTeX CDN unreachable so math assertions would be meaningless)

Usage:
    render_assert.py page.html [sibling.html ...]
    render_assert.py page.html --json

Relative references (figs/…, en.html) are resolved against the HTML file's own
directory — exactly what the browser does for a ``file://`` page — so the working
directory does not matter and cannot produce phantom "broken image" failures.
"""
import argparse
import json
import os
import pathlib
import re
import sys

EXIT_PASS, EXIT_FAIL, EXIT_ENV = 0, 1, 2

# Relative references a reading page may use.
_ASSET_RE = re.compile(r'(?:src|href)="((?:figs/|assets/)[^"]+|[^":/]+\.(?:html|css|js))"')


def _read(path):
    return pathlib.Path(path).read_text(encoding="utf-8", errors="ignore")


def strip_source_noise(src):
    """Remove script/style/comment blocks so their contents are not counted.

    Necessary because a maintainer note that *mentions* a delimiter (e.g. a
    comment showing an inline-math example) would otherwise be counted as a real
    math site and produce a false failure.
    """
    src = re.sub(r"<script\b.*?</script>", " ", src, flags=re.S | re.I)
    src = re.sub(r"<style\b.*?</style>", " ", src, flags=re.S | re.I)
    src = re.sub(r"<!--.*?-->", " ", src, flags=re.S)
    return src


def amounts_from_source(body, single_dollar_enabled=True):
    """Find distinct literal USD amounts in body text, including same-line prices.

    A numeric formula like $0.1$ ends with a closing delimiter. When two prices
    collide, *both* delimiters introduce a number ($7.23 and $0.583). Preserve
    those pairs so the rendered-text check can detect the swallowed signs.
    """
    body = re.sub(r"<head\b.*?</head>|<[^>]+>", " ", body, flags=re.S | re.I)
    body = re.sub(r"\$\$.*?\$\$|\\\(.*?\\\)", " ", body, flags=re.S)
    if single_dollar_enabled:
        def remove_math(m):
            if m[1][:1].isdigit() and body[m.end():m.end() + 1].isdigit():
                return m[0]
            return " "
        body = re.sub(r"\$([^$]+)\$", remove_math, body)
    return set(re.findall(r"\$\d+(?:,\d{3})*(?:\.\d+)?", body))


def count_math_sites(body, single_dollar_enabled=True):
    """Number of math expressions the renderer should typeset.

    Three delimiter families exist: ``$$...$$`` (display), ``\\(...\\)`` (inline)
    and single-``$...$`` (inline on older pages). Which ones are live
    depends on the page's ``renderMathInElement`` config:

      * single dollar enabled     -> ``$$`` and ``$`` are math
      * single dollar disabled    -> the ``$`` entry is removed and inline math is
                                     written ``\\(...\\)``; a single ``$`` is then a
                                     *currency sign*, and pairing two of them as a
                                     formula is what produced the original bug this
                                     script exists to catch.

    Counting single-``$`` pairs on the second kind of page reported "expected 31"
    against 8 real KaTeX nodes. So the caller passes whether the page registers the
    ``$`` delimiter, and single-``$`` spans are counted only when it does.
    """
    display = len(re.findall(r"\$\$.+?\$\$", body, flags=re.S))
    inline_paren = len(re.findall(r"\\\(.+?\\\)", body, flags=re.S))
    if not single_dollar_enabled:
        return display + inline_paren
    no_display = re.sub(r"\$\$.+?\$\$", " ", body, flags=re.S)
    single = len(re.findall(r"(?<!\$)\$(?!\$)[^$\n]+?(?<!\$)\$(?!\$)", no_display))
    return display + inline_paren + single


def single_dollar_math(src):
    """True when the page's KaTeX auto-render config registers ``$`` as a delimiter."""
    m = re.search(r"delimiters\s*:\s*\[(.*?)\]\s*[,}]", src, flags=re.S)
    if not m:
        return False          # config removed/unreadable: treat $ as currency
    return bool(re.search(r"left\s*:\s*['\"]\$['\"]", m.group(1)))


def preflight(html_path, src):
    """Return (missing_local_assets, checked_count).

    Paths are resolved against the HTML file's own directory, not the current
    working directory. That is what a browser does for ``file://`` pages, so
    running this script from the wrong directory can no longer manufacture
    phantom "broken image" failures (a real defect found during development).
    A genuinely absent asset is therefore a page defect, not an environment one.
    """
    base = html_path.parent
    missing = []
    seen = set()
    for m in _ASSET_RE.finditer(src):
        ref = m.group(1)
        if ref in seen or ref.startswith(("http", "#", "mailto:", "javascript:", "data:")):
            continue
        seen.add(ref)
        if not (base / ref).exists():
            missing.append(ref)
    return missing, len(seen)


def check_reader(page, facts):
    """Exercise the versioned reader in a fresh browser context, following links last."""
    from playwright.sync_api import expect

    def require(ok, message):
        if not ok:
            raise AssertionError(message)

    def check_width():
        overflow = page.evaluate("document.documentElement.scrollWidth - innerWidth")
        facts["mobile_overflow_px"] = overflow
        require(overflow <= 2, f"phone viewport scrolls horizontally by {overflow}px")

    def jump(link, anchor):
        link.click()
        # Wait for smooth scrolling and the reader's next animation frame. A URL
        # hash alone does not imply the heading is visible below the sticky bar.
        page.wait_for_function("""hash => {
            const y = document.getElementById(hash.slice(1)).getBoundingClientRect().top;
            return location.hash === hash && y < innerHeight &&
                y >= document.querySelector('.topbar').getBoundingClientRect().bottom - 2 &&
                document.querySelector('.jump[aria-current]')?.hash === hash &&
                document.getElementById('readProgress').getBoundingClientRect().width > 0;
        }""", arg=anchor)

    page.set_default_timeout(5000)
    root = page.locator("html")
    desktop = page.locator(".topbar .jump")
    mobile = page.locator(".topbar .linkbar a")
    facts["step"] = "section navigation"
    hrefs = "links => links.map(a => a.getAttribute('href'))"
    anchors = desktop.evaluate_all(hrefs)
    require(anchors and anchors == mobile.evaluate_all(hrefs),
            "desktop and mobile chapter links differ or are empty")
    require(len(set(anchors)) == len(anchors) and page.evaluate("""ids =>
        ids.every(id => id?.startsWith('#') && document.getElementById(id.slice(1)))""", anchors),
        "duplicate or unresolved chapter link")
    require(desktop.first.is_visible() and not mobile.first.is_visible(),
            "desktop should show chapter links and hide the mobile strip")
    jump(desktop.first, anchors[0])

    facts["step"] = "theme"
    old_bg = page.evaluate("getComputedStyle(document.body).backgroundColor")
    theme = "light" if root.get_attribute("data-theme") == "dark" else "dark"
    page.locator(".theme-toggle").click()
    expect(root).to_have_attribute("data-theme", theme)
    require(page.evaluate("localStorage.getItem('pr-theme')") == theme, "theme preference lost")
    page.wait_for_function("old => getComputedStyle(document.body).backgroundColor !== old", arg=old_bg)

    facts["step"] = "mobile layout"
    page.set_viewport_size({"width": 390, "height": 844})
    require(mobile.first.is_visible() and not desktop.first.is_visible(),
            "phone should show the chapter strip and hide desktop chapter links")
    check_width()

    if facts["figures"]:
        facts["step"] = "image lightbox"
        image = page.locator("figure.fig img").first
        src = image.evaluate("img => img.currentSrc")
        image.click()
        zoom = page.locator("#lightbox.open #lbImg")
        expect(zoom).to_be_visible()
        require(zoom.evaluate("img => img.currentSrc") == src, "lightbox shows a different image")
        zoom.click()
        expect(page.locator("#lightbox.open.full")).to_be_visible()
        require(zoom.evaluate("""img => img.naturalWidth > 0 &&
            Math.abs(img.clientWidth - img.naturalWidth) <= 1 &&
            Math.abs(img.clientHeight - img.naturalHeight) <= 1"""),
            "lightbox does not expand to the original image size")
        page.keyboard.press("Escape")
        expect(page.locator("#lightbox")).to_be_hidden()
        expect(image).to_be_focused()

    trials = page.locator(".trial")
    facts["trials"] = trials.count()
    for n in range(facts["trials"]):
        facts["step"] = f"trial #{n + 1}"
        trial = trials.nth(n)
        buttons, results = trial.locator(".choices button"), trial.locator(".result")
        count = buttons.count()
        require(count >= 2 and count == results.count(), "expected a result for each of 2+ choices")
        # Check the initial state and click every choice, including the return to the first.
        for i in range(count + 1):
            k = i % count
            if i:
                buttons.nth(k).scroll_into_view_if_needed()
                buttons.nth(k).click()
            require(trial.locator('.choices button[aria-pressed="true"]').count() == 1 and
                    buttons.nth(k).get_attribute("aria-pressed") == "true" and
                    trial.locator(".result:visible").count() == 1 and results.nth(k).is_visible(),
                    f"choice {k + 1} should show only its own result")
            check_width()

    facts["step"] = "mobile navigation"
    index = 1 if len(anchors) > 1 else 0
    anchor = anchors[index]
    jump(mobile.nth(index), anchor)
    toggle = page.locator(".topbar .lang-toggle")
    facts["language_toggle"] = bool(toggle.count())
    if facts["language_toggle"]:
        facts["step"] = "language switch"
        lang = "zh" if (root.get_attribute("lang") or "").lower().startswith("en") else "en"
        dest = toggle.evaluate("a => a.href.split('#')[0]")
        require(dest.startswith("file://"), "language switch must target a local edition")
        # A digest can group several full sections under one translated heading.
        mapping = (toggle.get_attribute("data-sections") or "").split()
        if mapping:
            sections = page.locator("main section[id]").evaluate_all("els => els.map(s => s.id)")
            require(anchor[1:] in sections, f"cannot map chapter {anchor} to the other edition")
            pos = sections.index(anchor[1:])
            if pos < len(mapping):
                anchor = "#" + mapping[pos]
        toggle.click(timeout=30000)
        loaded_lang = (root.get_attribute("lang") or "").lower().split("-")[0]
        require(page.url.split("#")[0] == dest and loaded_lang == lang,
                f"language switch failed to load the {lang} edition")
        require(page.evaluate("localStorage.getItem('pr-lang')") == lang, "language preference lost")
        require(page.evaluate("ids => ids.every(id => document.getElementById(id))", mapping),
                "language mapping contains a missing target")
        if page.evaluate("id => !!document.getElementById(id)", anchor[1:]):
            require(page.evaluate("location.hash") == anchor, f"language switch lost {anchor}")
    facts["step"] = "complete"


def run_checks(html_path, src):
    """Open the page in Chromium and collect rendered facts + failures."""
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError:
        print("render_assert: Playwright is not installed.\n"
              "  pip install playwright && playwright install chromium\n"
              "Skipping is not equivalent to passing — without a browser this class "
              "of failure cannot be detected.", file=sys.stderr)
        sys.exit(EXIT_ENV)

    body = strip_source_noise(src)
    dollar_math = single_dollar_math(src)
    expect_amounts = amounts_from_source(body, dollar_math)
    expect_math = count_math_sites(body, dollar_math)

    fails, warns, facts = [], [], {}
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:  # browser binary missing
            print(f"render_assert: cannot launch Chromium ({exc}).\n"
                  f"  run: playwright install chromium", file=sys.stderr)
            sys.exit(EXIT_ENV)
        page = browser.new_page(viewport={"width": 1400, "height": 1000})
        console_errors, page_errors = [], []
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))
        try:
            page.goto(html_path.resolve().as_uri(), wait_until="networkidle", timeout=90_000)
            page.wait_for_timeout(1200)
        except Exception as exc:
            browser.close()
            print(f"render_assert: could not load {html_path} ({exc})", file=sys.stderr)
            sys.exit(EXIT_ENV)

        # (1) figures decode
        imgs = page.eval_on_selector_all(
            "figure.fig img",
            "els => els.map(e => ({src: e.getAttribute('src'), ok: !!e.complete && e.naturalWidth > 0}))")
        broken = [i["src"] for i in imgs if not i["ok"]]
        facts["figures"] = len(imgs)
        facts["broken_images"] = broken

        # (2)/(3)/(4) KaTeX state
        katex_nodes = page.eval_on_selector_all(".katex", "els => els.length")
        katex_errors = page.eval_on_selector_all(".katex-error", "els => els.length")
        facts["katex_nodes"] = katex_nodes
        facts["katex_errors"] = katex_errors
        facts["expected_math"] = expect_math

        # (5) visible text
        text = page.evaluate("() => document.body.innerText")
        # CDN unreachable: page expects math, none rendered, and the renderer is absent
        if expect_math and katex_nodes == 0:
            renderer_present = page.evaluate(
                "() => typeof window.renderMathInElement !== 'undefined'")
            if not renderer_present:
                page.close(); browser.close()
                print("render_assert: KaTeX did not load (CDN unreachable — is this machine "
                      "offline?). Math assertions would be meaningless, so aborting.\n"
                      "  vendor KaTeX under assets/katex/ for offline pages.", file=sys.stderr)
                sys.exit(EXIT_ENV)

        missing_amounts = sorted(a for a in expect_amounts if a not in text)
        facts["amounts"] = len(expect_amounts)
        facts["amounts_swallowed"] = missing_amounts
        facts["dollar_signs_rendered"] = text.count("$")

        leaked = bool(re.search(r"\\\(|\\\)", text))
        facts["delimiter_leak"] = leaked

        # (5) overflow
        overflow = page.evaluate(
            "() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
        facts["overflow_px"] = overflow

        if page.locator("html").get_attribute("data-reader") == "2.2":
            try:
                check_reader(page, facts)
            except (Error, AssertionError) as exc:
                fails.append(f"reader v2.2 {facts['step']}: {exc}")

        facts["console_errors"] = console_errors[:5]
        facts["page_errors"] = page_errors[:5]
        page.close()
        browser.close()

    # ---- verdicts -------------------------------------------------------
    if broken:
        fails.append(f"{len(broken)} figure image(s) failed to decode: {broken[:5]}")
    if missing_amounts:
        fails.append(
            f"{len(missing_amounts)} of {len(expect_amounts)} dollar amount(s) are not rendered "
            f"literally — the renderer consumed them as math delimiters "
            f"(e.g. {missing_amounts[:5]}). Remove the {{left:'$',right:'$'}} KaTeX "
            f"delimiter and write inline math as \\(...\\)")
    if katex_errors:
        fails.append(f"{katex_errors} KaTeX error node(s) — a formula failed to parse")
    if expect_math and katex_nodes != expect_math:
        fails.append(
            f"KaTeX nodes ({katex_nodes}) != math expressions in source ({expect_math}): "
            f"delimiters are mismatched — either a formula did not render or stray "
            f"delimiters created extra ones")
    if leaked:
        fails.append("literal \\( or \\) leaked into visible text — inline-math delimiters "
                     "were not consumed by the renderer")
    if overflow > 2:
        fails.append(f"page scrolls horizontally by {overflow}px (overflow) — a wide "
                     f"element is not constrained to max-width:100%")
    if console_errors or page_errors:
        fails.append(f"runtime errors: {len(console_errors)} console / {len(page_errors)} page "
                     f"error(s): {(console_errors + page_errors)[:3]}")
    if not expect_math:
        warns.append("no math expressions found in source — KaTeX assertions were vacuous")
    if not expect_amounts:
        warns.append("no dollar amounts found in source — delimiter-collision check was vacuous")
    return fails, warns, facts


def main():
    ap = argparse.ArgumentParser(description="Render-level assertions for a reading page")
    ap.add_argument("pages", nargs="*", default=["index.html"],
                    help="HTML files to check (default: index.html)")
    ap.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    args = ap.parse_args()

    exit_code = EXIT_PASS
    report = {}
    for name in args.pages:
        path = pathlib.Path(name)
        if not path.exists():
            print(f"render_assert: file not found: {name}", file=sys.stderr)
            sys.exit(EXIT_ENV)
        src = _read(path)

        missing_assets, checked = preflight(path, src)
        fails, warns, facts = run_checks(path, src)
        if missing_assets:
            fails.insert(0, f"{len(missing_assets)} referenced local asset(s) do not exist "
                            f"next to the page: {missing_assets[:8]}")
        report[name] = {"fail": fails, "warn": warns, "facts": facts}
        print(f"=== {name} ===")
        print(f"  图表      figures={facts['figures']} broken={len(facts['broken_images'])}")
        print(f"  金额      source={facts['amounts']} distinct  "
              f"被吞={len(facts['amounts_swallowed'])}  rendered-$={facts['dollar_signs_rendered']}")
        print(f"  KaTeX     期望={facts['expected_math']} 节点={facts['katex_nodes']} "
              f"错误={facts['katex_errors']} 残留分隔符={facts['delimiter_leak']}")
        print(f"  布局      横向溢出={facts['overflow_px']}px  "
              f"console/pageerror={len(facts['console_errors']) + len(facts['page_errors'])}")
        if "step" in facts:
            print(f"  交互      reader v2.2 {facts['step']}  "
                  f"mobile-overflow={facts.get('mobile_overflow_px', 'n/a')}  "
                  f"trials={facts.get('trials', 'n/a')}  lang={facts.get('language_toggle', 'n/a')}")
        for w in warns:
            print(f"  WARN (recommended): {w}")
        if fails:
            exit_code = EXIT_FAIL
            for f in fails:
                print(f"  FAIL: {f}")

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    if exit_code == EXIT_PASS:
        print("\nRENDER-ASSERT PASS: 图表可解码 / 金额字面存活 / KaTeX 无错误 / 无溢出 / 无运行期错误")
    else:
        print("\nRENDER-ASSERT FAIL")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
