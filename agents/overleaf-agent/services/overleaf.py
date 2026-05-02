"""
Overleaf browser automation: auth + file listing + content reading + comment injection.

The AUTH SECTION below is preserved verbatim from the previous scraper.py — do not modify
the login flow, session-state handling, or anti-detection script. Auth is out of scope for
this rebuild.
"""

from __future__ import annotations

import json
import os
import platform
import re
from dataclasses import dataclass

import httpx
from playwright.async_api import (
    BrowserContext,
    Page,
    async_playwright,
)
from rapidfuzz import fuzz

from core.config import settings


_DATA_DIR = os.environ.get(
    "AGENT_DATA_DIR",
    os.path.join(os.path.dirname(__file__), "..", "data"),
)
os.makedirs(_DATA_DIR, exist_ok=True)


async def _wait_for_editor_ready(page: Page, timeout_ms: int = 30000) -> None:
    try:
        await page.wait_for_function(
            """
            () => {
                const roots = Array.from(document.querySelectorAll('.cm-editor, .cm-content, .CodeMirror, textarea'));
                if (!roots.length) return false;
                for (const root of roots) {
                    let node = root;
                    while (node) {
                        if (node.cmView && node.cmView.rootView && node.cmView.rootView.view) return true;
                        if (node.CodeMirror) return true;
                        node = node.parentElement;
                    }
                }
                return true;
            }
            """,
            timeout=timeout_ms,
        )
    except Exception:
        pass


# ============================================================
# AUTH SECTION — PRESERVED VERBATIM, DO NOT MODIFY
# ============================================================


async def _http_login_to_overleaf() -> list[dict]:
    """Login via httpx (no browser) to avoid CAPTCHA. Returns cookies for Playwright."""
    headers = {
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.5",
    }
    async with httpx.AsyncClient(follow_redirects=True, headers=headers, timeout=30) as client:
        resp = await client.get("https://www.overleaf.com/login")
        resp.raise_for_status()

        csrf_token = None
        for pattern in [
            r'<input[^>]+name="_csrf"[^>]+value="([^"]+)"',
            r'<input[^>]+value="([^"]+)"[^>]+name="_csrf"',
            r'"ol-csrfToken"[^>]+content="([^"]+)"',
            r'content="([^"]+)"[^>]*name="ol-csrfToken"',
            r'"csrfToken"\s*:\s*"([^"]+)"',
        ]:
            m = re.search(pattern, resp.text)
            if m:
                csrf_token = m.group(1)
                break

        if not csrf_token:
            csrf_token = client.cookies.get("_csrf", "")

        if not csrf_token:
            raise ValueError("Could not extract CSRF token from Overleaf login page")

        login_resp = await client.post(
            "https://www.overleaf.com/login",
            data={
                "_csrf": csrf_token,
                "email": settings.overleaf_email,
                "password": settings.overleaf_password,
            },
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Referer": "https://www.overleaf.com/login",
                "Origin": "https://www.overleaf.com",
            },
        )
        if login_resp.status_code >= 400:
            err_match = re.search(r'"message"\s*:\s*"([^"]+)"', login_resp.text)
            err_msg = err_match.group(1) if err_match else login_resp.text[:200]
            raise ValueError(f"HTTP login returned {login_resp.status_code}: {err_msg}")

        if "login" in str(login_resp.url).lower():
            raise ValueError(
                "HTTP login failed — redirected back to login page. Check credentials or CAPTCHA."
            )

        playwright_cookies = []
        for cookie in client.cookies.jar:
            playwright_cookies.append(
                {
                    "name": cookie.name,
                    "value": cookie.value,
                    "domain": cookie.domain or ".overleaf.com",
                    "path": cookie.path or "/",
                    "httpOnly": False,
                    "secure": True,
                    "sameSite": "Lax",
                }
            )
        return playwright_cookies


# ============================================================
# AUTH SECTION END
# ============================================================


@dataclass
class BrowserSession:
    playwright: object
    browser: object
    context: BrowserContext
    page: Page

    async def close(self) -> None:
        for closer in (self.page.close, self.context.close, self.browser.close, self.playwright.stop):
            try:
                result = closer()
                if hasattr(result, "__await__"):
                    await result
            except Exception:
                pass


async def launch_authenticated_session(url: str) -> BrowserSession:
    """Open Chromium, restore saved session if any, navigate to `url`, login on demand."""
    pw = await async_playwright().start()
    browser = await pw.chromium.launch(
        headless=True,
        args=[
            "--disable-blink-features=AutomationControlled",
            "--disable-dev-shm-usage",
            "--no-sandbox",
        ],
    )

    session_file = os.path.join(_DATA_DIR, "overleaf_session.json")
    try:
        with open(session_file) as f:
            session_state = json.load(f)
        context = await browser.new_context(storage_state=session_state)
    except FileNotFoundError:
        context = await browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
        )

    page = await context.new_page()
    await page.add_init_script(
        "Object.defineProperty(navigator, 'webdriver', { get: () => undefined });"
    )

    await page.goto(url, wait_until="domcontentloaded", timeout=60_000)
    await page.wait_for_timeout(1000)

    if "login" in page.url.lower() or "restricted" in page.url.lower():
        if not (settings.overleaf_email and settings.overleaf_password):
            raise ValueError("Authentication required but no OVERLEAF credentials in env")

        if os.path.exists(session_file):
            os.remove(session_file)

        cookies = await _http_login_to_overleaf()
        await context.add_cookies(cookies)

        try:
            state = await context.storage_state()
            with open(session_file, "w") as f:
                json.dump(state, f, indent=2)
        except Exception:
            pass

        await page.goto(url, wait_until="domcontentloaded", timeout=60_000)
        await page.wait_for_timeout(1000)

        if "login" in page.url.lower() or "restricted" in page.url.lower():
            raise ValueError(f"Authentication failed — still on {page.url}")

    await _wait_for_editor_ready(page, timeout_ms=30_000)
    return BrowserSession(playwright=pw, browser=browser, context=context, page=page)


# ============================================================
# File listing + content extraction
# ============================================================


_FILE_TREE_JS = """
() => {
    const exts = ['.tex', '.bib'];
    const seen = new Set();
    const out = [];
    const add = (label) => {
        const v = (label || '').trim();
        if (!v) return;
        const lower = v.toLowerCase();
        if (!exts.some(e => lower.endsWith(e))) return;
        if (v.includes('__latexindent_temp') || v.endsWith('~') || lower.includes('backup')) return;
        if (!seen.has(v)) { seen.add(v); out.push(v); }
    };
    for (const el of document.querySelectorAll('[data-path]')) add(el.getAttribute('data-path'));
    for (const el of document.querySelectorAll('[role="treeitem"]')) {
        add(el.getAttribute('data-path') || el.getAttribute('aria-label') || '');
        const t = (el.textContent || '').trim();
        if (t && !t.includes(' ')) add(t);
    }
    for (const c of document.querySelectorAll('.file-tree, [data-testid*="file-tree"], [class*="file-tree"]')) {
        for (const el of c.querySelectorAll('button, span, a, li, [class*="entity"], [class*="doc-name"], [class*="file-name"]')) {
            add((el.textContent || '').trim());
        }
    }
    return out;
}
"""


async def _expand_all_folders(page: Page) -> None:
    """Expand every collapsed folder using Playwright-native clicks (fires React events)."""
    for _ in range(4):
        collapsed = page.locator(
            '[role="tree"] [aria-expanded="false"], '
            '.file-tree [aria-expanded="false"], '
            '[data-testid*="file-tree"] [aria-expanded="false"]'
        )
        count = await collapsed.count()
        if count == 0:
            break
        for i in range(count):
            try:
                await collapsed.nth(i).click(timeout=500)
                await page.wait_for_timeout(150)
            except Exception:
                pass
        await page.wait_for_timeout(300)


async def list_project_files(page: Page) -> list[str]:
    """Return all .tex and .bib filenames from the left-hand file tree."""
    await _ensure_file_tree_open(page)
    await _expand_all_folders(page)
    files = await page.evaluate(_FILE_TREE_JS)
    return list(files or [])


async def _ensure_file_tree_open(page: Page) -> None:
    for selector in ('[role="tree"]', ".file-tree", '[data-testid*="file-tree"]'):
        try:
            loc = page.locator(selector)
            if await loc.count() > 0 and await loc.first.is_visible():
                return
        except Exception:
            pass

    for selector in (
        'button[aria-label*="file" i]',
        'button[title*="file" i]',
        'button:has-text("Files")',
    ):
        try:
            loc = page.locator(selector)
            if await loc.count() > 0 and await loc.first.is_visible():
                await loc.first.click()
                await page.wait_for_timeout(300)
                return
        except Exception:
            pass


async def open_file(page: Page, file_name: str) -> str:
    """Click a file in the tree, wait for editor swap, return the full text."""
    prev_text = await _read_editor_text(page)

    # For subdirectory paths (e.g. sections/intro.tex), expand the parent folder
    # first and also try the bare filename as a fallback selector.
    bare_name = file_name.rsplit("/", 1)[-1] if "/" in file_name else file_name
    if "/" in file_name:
        folder = file_name.rsplit("/", 1)[0]
        folder_name = folder.rsplit("/", 1)[-1]
        for sel in (
            f'[data-path="{folder}"]',
            f'[aria-label="{folder_name}"]',
            f'[role="treeitem"]:has-text("{folder_name}")',
        ):
            try:
                loc = page.locator(sel)
                if await loc.count() > 0:
                    await loc.first.click()
                    await page.wait_for_timeout(300)
                    break
            except Exception:
                continue

    clicked = False
    candidates = (file_name, bare_name) if bare_name != file_name else (file_name,)
    for name in candidates:
        for selector in (
            f'[data-path="{name}"]',
            f'[data-path$="/{name}"]',
            f'[data-path$="{name}"]',
            f'[role="treeitem"]:has-text("{name}")',
            f'text={name}',
        ):
            try:
                loc = page.locator(selector)
                if await loc.count() > 0:
                    await loc.first.click()
                    clicked = True
                    break
            except Exception:
                continue
        if clicked:
            break

    if not clicked:
        raise ValueError(f"Could not click file {file_name!r} in tree")

    for _ in range(40):
        await page.wait_for_timeout(250)
        text = await _read_full_editor_text(page)
        if text and text != prev_text:
            return text

    return await _read_full_editor_text(page)


async def _read_editor_text(page: Page) -> str:
    """Cheap visible-only read of the CodeMirror viewport (used to detect file swaps)."""
    for selector in (".cm-content", ".CodeMirror-code"):
        loc = page.locator(selector)
        try:
            if await loc.count() > 0:
                return await loc.first.inner_text()
        except Exception:
            continue

    loc = page.locator("textarea")
    try:
        if await loc.count() > 0:
            return await loc.first.input_value()
    except Exception:
        pass
    return ""


async def _read_full_editor_text(page: Page) -> str:
    """
    Force CM6 to render the full document by scrolling, then read all .cm-line nodes.
    CM6 virtualizes — only visible lines are in the DOM at any one time.
    """
    return await page.evaluate(
        """
        async () => {
            const scroller = document.querySelector('.cm-scroller');
            if (!scroller) {
                const ta = document.querySelector('textarea');
                if (ta) return ta.value;
                const cm5 = document.querySelector('.CodeMirror-code');
                return cm5 ? cm5.innerText : '';
            }
            const sleep = (ms) => new Promise(r => setTimeout(r, ms));
            const allLines = new Map();
            const captureVisible = () => {
                for (const line of document.querySelectorAll('.cm-line')) {
                    const lineEl = line.parentElement?.closest('.cm-content') ? line : null;
                    if (!lineEl) continue;
                    const top = line.getBoundingClientRect().top + scroller.scrollTop - scroller.getBoundingClientRect().top;
                    allLines.set(Math.round(top), line.textContent || '');
                }
            };
            scroller.scrollTop = 0;
            await sleep(80);
            captureVisible();
            const step = scroller.clientHeight * 0.85;
            while (scroller.scrollTop + scroller.clientHeight < scroller.scrollHeight - 2) {
                scroller.scrollTop += step;
                await sleep(80);
                captureVisible();
            }
            scroller.scrollTop = scroller.scrollHeight;
            await sleep(80);
            captureVisible();
            const ordered = [...allLines.entries()].sort((a, b) => a[0] - b[0]).map(e => e[1]);
            return ordered.join('\\n');
        }
        """
    )


# ============================================================
# Comment injection — DOM Range selection over .cm-content nodes,
# then trigger Overleaf's review tooltip "Add comment" button.
# ============================================================


def _modifier_key() -> str:
    return "Meta" if platform.system() == "Darwin" else "Control"


def _normalize(s: str) -> str:
    s = re.sub(r"\\[a-zA-Z]+\*?(\{[^}]*\})?", " ", s)
    s = re.sub(r"[%~^_{}\\]", " ", s)
    s = re.sub(r"\s+", " ", s).strip().lower()
    return s


async def _select_text_dom(page: Page, quote: str) -> bool:
    """Exact-string DOM Range selection across all .cm-line text nodes."""
    return await page.evaluate(
        """
        (q) => {
            const editor = document.querySelector('.cm-content');
            if (!editor || !q) return false;
            const walker = document.createTreeWalker(editor, NodeFilter.SHOW_TEXT);
            const nodes = [];
            let n; while ((n = walker.nextNode())) nodes.push(n);
            let full = '';
            const offsets = [];
            for (const node of nodes) {
                offsets.push(full.length);
                full += node.textContent;
            }
            const idx = full.indexOf(q);
            if (idx === -1) return false;
            let sn = null, so = 0, en = null, eo = 0;
            for (let i = 0; i < nodes.length; i++) {
                const ns = offsets[i], ne = ns + nodes[i].textContent.length;
                if (!sn && ns <= idx && idx < ne) { sn = nodes[i]; so = idx - ns; }
                if (!en && ns < idx + q.length && idx + q.length <= ne) {
                    en = nodes[i]; eo = (idx + q.length) - ns; break;
                }
            }
            if (!sn || !en) return false;
            const range = document.createRange();
            range.setStart(sn, so);
            range.setEnd(en, eo);
            const sel = window.getSelection();
            sel.removeAllRanges(); sel.addRange(range);
            const lineEl = sn.parentElement?.closest('.cm-line');
            if (lineEl) lineEl.scrollIntoView({ block: 'center' });
            editor.focus();
            return true;
        }
        """,
        quote,
    )


async def _select_section_heading(page: Page, section_title: str) -> bool:
    """Fallback: find the line containing \\section{section_title} and select it."""
    return await page.evaluate(
        """
        (title) => {
            const editor = document.querySelector('.cm-content');
            if (!editor) return false;
            const lines = [...document.querySelectorAll('.cm-line')];
            const target = lines.find(l => {
                const t = l.textContent || '';
                return /\\\\(?:sub)*section\\*?\\{/.test(t) && (!title || t.includes(title));
            }) || lines[0];
            if (!target) return false;
            target.scrollIntoView({ block: 'center' });
            const range = document.createRange();
            range.selectNodeContents(target);
            const sel = window.getSelection();
            sel.removeAllRanges(); sel.addRange(range);
            editor.focus();
            return true;
        }
        """,
        section_title,
    )


async def _select_with_fuzzy(page: Page, quote: str, section_title: str) -> bool:
    """Try exact → fuzzy → section heading."""
    quote = (quote or "").strip()
    if quote:
        await page.keyboard.press(f"{_modifier_key()}+f")
        await page.wait_for_timeout(300)
        await page.keyboard.type(quote[:60])
        await page.wait_for_timeout(500)
        await page.keyboard.press("Escape")
        await page.wait_for_timeout(200)

        if await _select_text_dom(page, quote):
            return True

        normalized = _normalize(quote)
        if normalized:
            line_text_pairs = await page.evaluate(
                "() => [...document.querySelectorAll('.cm-line')].map(l => l.textContent || '')"
            )
            best_idx, best_score = -1, 0
            for i, t in enumerate(line_text_pairs or []):
                score = fuzz.partial_ratio(normalized, _normalize(t))
                if score > best_score:
                    best_score, best_idx = score, i
            if best_idx >= 0 and best_score >= settings.fuzzy_match_threshold:
                ok = await page.evaluate(
                    """
                    (i) => {
                        const lines = document.querySelectorAll('.cm-line');
                        const line = lines[i];
                        if (!line) return false;
                        line.scrollIntoView({ block: 'center' });
                        const range = document.createRange();
                        range.selectNodeContents(line);
                        const sel = window.getSelection();
                        sel.removeAllRanges(); sel.addRange(range);
                        document.querySelector('.cm-content')?.focus();
                        return true;
                    }
                    """,
                    best_idx,
                )
                if ok:
                    return True

    return await _select_section_heading(page, section_title)


async def _open_comment_composer(page: Page) -> bool:
    """Click Overleaf's add-comment tooltip / shortcut to open the comment textarea."""
    for selector in (
        ".review-tooltip-add-comment-button",
        "[class*='review-tooltip'] button",
        "button[class*='add-comment']",
    ):
        try:
            loc = page.locator(selector)
            if await loc.count() > 0 and await loc.first.is_visible():
                await loc.first.click()
                await page.wait_for_timeout(400)
                if await _composer_open(page):
                    return True
        except Exception:
            continue

    for shortcut in (f"{_modifier_key()}+Shift+A", f"{_modifier_key()}+Shift+M"):
        try:
            await page.keyboard.press(shortcut)
            await page.wait_for_timeout(400)
            if await _composer_open(page):
                return True
        except Exception:
            continue
    return False


async def _composer_open(page: Page) -> bool:
    for selector in (
        "textarea.review-panel-add-comment-textarea",
        "textarea[placeholder*='comment' i]",
        "textarea[aria-label*='comment' i]",
        "div[role='dialog'] textarea",
    ):
        try:
            loc = page.locator(selector)
            if await loc.count() > 0 and await loc.first.is_visible():
                return True
        except Exception:
            continue
    return False


async def _submit_comment(page: Page, body: str) -> bool:
    for selector in (
        "textarea.review-panel-add-comment-textarea",
        "textarea[placeholder*='comment' i]",
        "textarea[aria-label*='comment' i]",
    ):
        loc = page.locator(selector)
        try:
            if await loc.count() > 0 and await loc.first.is_visible():
                await loc.first.fill(body)
                break
        except Exception:
            continue
    else:
        return False

    for selector in (
        "button[type='submit']",
        ".review-panel-add-comment-buttons button.btn-primary",
        "button:has-text('Comment'):visible",
        "button:has-text('Post'):visible",
    ):
        loc = page.locator(selector)
        try:
            if await loc.count() > 0 and await loc.first.is_visible():
                await loc.first.click()
                await page.wait_for_timeout(700)
                return not await _composer_open(page)
        except Exception:
            continue

    for shortcut in (f"{_modifier_key()}+Enter",):
        try:
            await page.keyboard.press(shortcut)
            await page.wait_for_timeout(500)
            if not await _composer_open(page):
                return True
        except Exception:
            continue
    return False


async def post_comment(page: Page, *, tag: str, message: str, suggestion: str, quote: str, section_title: str) -> bool:
    """Select the anchor (with fuzzy fallback to section heading), then post the comment."""
    body = f"[{tag}] {message}".strip()
    if suggestion:
        body += f"\n\n[SUGGESTION] {suggestion}"

    selected = await _select_with_fuzzy(page, quote, section_title)
    if not selected:
        return False

    try:
        await page.wait_for_selector(
            ".review-tooltip-add-comment-button, [class*='review-tooltip'] button",
            state="visible",
            timeout=2_000,
        )
    except Exception:
        pass

    if not await _open_comment_composer(page):
        try:
            await page.keyboard.press("Escape")
        except Exception:
            pass
        return False

    posted = await _submit_comment(page, body)
    if not posted:
        try:
            await page.keyboard.press("Escape")
        except Exception:
            pass
    return posted
