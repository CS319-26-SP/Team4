import platform

from playwright.async_api import Page

from models.schemas import ReviewFinding, ReviewResult


def _modifier_key() -> str:
    return "Meta" if platform.system() == "Darwin" else "Control"


def _shortcut(key: str) -> str:
    return f"{_modifier_key()}+{key}"


def _comment_text_for_finding(finding: ReviewFinding) -> str:
    suggestion = (finding.suggestion or "").strip()
    if not suggestion:
        suggestion = f"Revise this part to resolve: {finding.issue}"
    return f"[{finding.severity.upper()}] {finding.issue}\n\nSuggestion: {suggestion}"


async def _get_active_file_name(page: Page) -> str | None:
    try:
        active = await page.evaluate(
            """
            () => {
                const candidates = [
                    '.file-tree [aria-selected="true"]',
                    '[role="treeitem"][aria-selected="true"]',
                    '.editor-tabs .active',
                    '.ide-react-editor-tab--active',
                ];
                for (const selector of candidates) {
                    const el = document.querySelector(selector);
                    if (!el) continue;
                    const text = (el.getAttribute('data-path') || el.textContent || '').trim();
                    if (text) return text;
                }
                return null;
            }
            """
        )
        return active
    except Exception:
        return None


async def _open_file_tree(page: Page) -> None:
    toggles = [
        'button[aria-label*="file" i]',
        'button[title*="file" i]',
        'button:has-text("Files")',
        '[role="button"]:has-text("Files")',
    ]
    for selector in toggles:
        locator = page.locator(selector)
        try:
            if await locator.count() > 0 and await locator.first.is_visible():
                await locator.first.click()
                await page.wait_for_timeout(250)
                return
        except Exception:
            continue


async def _navigate_to_file(page: Page, target_file: str) -> bool:
    await _open_file_tree(page)
    await page.wait_for_timeout(300)

    prev_text = await _get_editor_text(page)

    selectors = [
        f'[data-path="{target_file}"]',
        f'[data-path$="{target_file}"]',
        f'[role="treeitem"]:has-text("{target_file}")',
        f'button:has-text("{target_file}")',
        f'[aria-label="{target_file}"]',
    ]

    for selector in selectors:
        locator = page.locator(selector)
        try:
            count = await locator.count()
            if count == 0:
                continue

            clicked = await page.evaluate(
                """
                (selector) => {
                    const el = document.querySelector(selector);
                    if (!el) return false;
                    el.scrollIntoView({block: 'center', behavior: 'instant'});
                    el.click();
                    return true;
                }
                """,
                selector,
            )
            if not clicked:
                continue

            for _ in range(10):
                await page.wait_for_timeout(200)
                new_text = await _get_editor_text(page)
                if new_text and new_text != prev_text:
                    return True
                active = await _get_active_file_name(page)
                if active and (target_file in active or active in target_file):
                    return True

            return True
        except Exception:
            continue

    # Fallback: Ctrl/Cmd+P file finder
    try:
        await page.keyboard.press(_shortcut("p"))
        await page.wait_for_timeout(300)
        await page.keyboard.type(target_file)
        await page.wait_for_timeout(300)
        await page.keyboard.press("Enter")
        await page.wait_for_timeout(500)
        return True
    except Exception:
        pass

    return False


async def _get_editor_text(page: Page) -> str:
    cm_content = page.locator(".cm-content")
    if await cm_content.count() > 0:
        try:
            return await cm_content.first.inner_text()
        except Exception:
            pass

    cm5 = page.locator(".CodeMirror-code")
    if await cm5.count() > 0:
        try:
            return await cm5.first.inner_text()
        except Exception:
            pass

    textarea = page.locator("textarea")
    if await textarea.count() > 0:
        try:
            return await textarea.first.input_value()
        except Exception:
            pass

    return ""


async def _verify_editor_contains(page: Page, expected_text: str | None) -> bool:
    if not expected_text:
        return True

    editor_text = await _get_editor_text(page)
    if not editor_text:
        return False

    # CM6 virtual rendering means only visible lines are in the DOM — use word overlap.
    expected_words = set(expected_text.split())
    editor_words = set(editor_text.split())
    return len(expected_words & editor_words) >= 3


async def select_text_in_editor(page: Page, anchor_text: str, line_hint: int | None) -> bool:
    anchor_text = (anchor_text or "").strip()

    # Strategy 0: Use the editor search UI to force CM6 to render offscreen text.
    if anchor_text:
        try:
            await page.keyboard.press(_shortcut("f"))
            await page.wait_for_timeout(400)
            await page.keyboard.type(anchor_text[:40])
            await page.wait_for_timeout(700)
            await page.keyboard.press("Escape")
            await page.wait_for_timeout(300)
        except Exception:
            pass

    # Strategy 1: Native DOM text selection across CM6 text nodes.
    if anchor_text:
        selected = await page.evaluate(
            """
            (anchorText) => {
                const editor = document.querySelector('.cm-content');
                if (!editor) return false;

                const walker = document.createTreeWalker(editor, NodeFilter.SHOW_TEXT);
                const nodes = [];
                let n;
                while (n = walker.nextNode()) nodes.push(n);

                let fullText = '';
                const offsets = [];
                for (const node of nodes) {
                    offsets.push(fullText.length);
                    fullText += node.textContent;
                }

                const idx = fullText.indexOf(anchorText);
                if (idx === -1) return false;

                let startNode = null, startOff = 0;
                let endNode = null, endOff = 0;

                for (let i = 0; i < nodes.length; i++) {
                    const nodeStart = offsets[i];
                    const nodeEnd = nodeStart + nodes[i].textContent.length;

                    if (!startNode && nodeStart <= idx && idx < nodeEnd) {
                        startNode = nodes[i];
                        startOff = idx - nodeStart;
                    }
                    if (!endNode && nodeStart < idx + anchorText.length && idx + anchorText.length <= nodeEnd) {
                        endNode = nodes[i];
                        endOff = (idx + anchorText.length) - nodeStart;
                        break;
                    }
                }

                if (!startNode || !endNode) return false;

                const range = document.createRange();
                range.setStart(startNode, startOff);
                range.setEnd(endNode, endOff);

                const sel = window.getSelection();
                sel.removeAllRanges();
                sel.addRange(range);

                const rect = range.getBoundingClientRect();
                if (rect.top < 100 || rect.bottom > window.innerHeight - 100) {
                    const lineEl = startNode.parentElement?.closest('.cm-line');
                    if (lineEl) lineEl.scrollIntoView({ block: 'center', behavior: 'smooth' });
                }

                editor.focus();
                return true;
            }
            """,
            anchor_text,
        )
        if selected:
            await page.wait_for_timeout(400)
            return True

        print(f"[editor] select_text: anchor not found in DOM after search scroll: {anchor_text[:40]!r}")

    # Strategy 2: line_hint fallback — select the nth rendered CM6 line.
    if line_hint and line_hint > 0:
        clicked = await page.evaluate("""
            (lineHint) => {
                const lines = document.querySelectorAll('.cm-line');
                if (!lines.length) return false;
                const line = lines[Math.min(lineHint - 1, lines.length - 1)];
                if (!line) return false;
                const range = document.createRange();
                range.selectNodeContents(line);
                const sel = window.getSelection();
                sel.removeAllRanges();
                sel.addRange(range);
                line.scrollIntoView({ block: 'center' });
                document.querySelector('.cm-content')?.focus();
                return true;
            }
        """, line_hint)
        if clicked:
            await page.wait_for_timeout(300)
            return True

    return False


async def post_comment_with_verification(page: Page, finding: ReviewFinding, max_retries: int = 3) -> bool:
    comment_text = _comment_text_for_finding(finding)

    for attempt in range(max_retries):
        selected = await select_text_in_editor(page, finding.anchor_text, finding.line_hint)
        print(f"[editor]   attempt {attempt+1}: select_text={selected}")
        if not selected:
            await page.wait_for_timeout(250)
            continue

        # Wait for Overleaf's "Add comment" tooltip to appear after selection
        try:
            await page.wait_for_selector(
                ".review-tooltip-add-comment-button, [class*='review-tooltip'] button",
                state="visible",
                timeout=2_000,
            )
        except Exception:
            pass

        composer_open = await _open_overleaf_comment_composer(page)
        print(f"[editor]   attempt {attempt+1}: composer_open={composer_open}")

        if not composer_open:
            try:
                cm = page.locator(".cm-content")
                if await cm.count() > 0:
                    await cm.first.click(button="right")
                    await page.wait_for_timeout(500)
                    if not await _is_comment_composer_open(page):
                        menu_item = page.locator("text=Add comment, [role='menuitem']:has-text('comment')")
                        if await menu_item.count() > 0 and await menu_item.first.is_visible():
                            await menu_item.first.click()
                            await page.wait_for_timeout(500)
            except Exception:
                pass

        posted = await _open_and_submit_overleaf_comment(page, comment_text)
        print(f"[editor]   attempt {attempt+1}: posted={posted}")
        if posted:
            return True

        try:
            await page.keyboard.press("Escape")
        except Exception:
            pass
        await page.wait_for_timeout(300)

    return False


async def post_comment(page: Page, finding: ReviewFinding, file_map: dict[str, str] | None = None) -> bool:
    active_file = await _get_active_file_name(page)
    target_file = (finding.target_file or "").strip() or active_file
    print(f"[editor] active={active_file!r} target={target_file!r}")

    if target_file and active_file and target_file != active_file:
        moved = await _navigate_to_file(page, target_file)
        print(f"[editor] navigate to {target_file!r}: moved={moved}")
        if not moved:
            return False

    expected_text = None
    if file_map and target_file:
        expected_text = file_map.get(target_file)

    if expected_text is not None:
        verified = await _verify_editor_contains(page, expected_text)
        print(f"[editor] verify editor contains expected text: {verified}")
        if not verified:
            return False

    result = await post_comment_with_verification(page, finding)
    print(f"[editor] post_comment result: {result}")
    return result


async def _click_first_visible(page: Page, selectors: list[str], timeout_ms: int = 1200) -> bool:
    for selector in selectors:
        locator = page.locator(selector)
        try:
            count = await locator.count()
        except Exception:
            continue

        for index in range(count):
            candidate = locator.nth(index)
            try:
                if await candidate.is_visible():
                    await candidate.click(timeout=timeout_ms)
                    return True
            except Exception:
                continue

    return False


async def _is_comment_composer_open(page: Page) -> bool:
    composer_selectors = [
        "textarea.review-panel-add-comment-textarea",
        "textarea[placeholder*='comment' i]",
        "textarea[placeholder*='type a comment' i]",
        "textarea[aria-label*='comment' i]",
        "div[role='dialog'] textarea",
        "[data-testid*='comment' i] textarea",
        "[aria-label*='comment editor' i]",
        "div[role='dialog'] [contenteditable='true']",
        "[contenteditable='true'][aria-label*='comment' i]",
    ]

    for selector in composer_selectors:
        locator = page.locator(selector)
        try:
            if await locator.count() > 0 and await locator.first.is_visible():
                return True
        except Exception:
            continue

    return False


async def _ensure_reviewing_mode(page: Page) -> bool:
    reviewing_markers = [
        "[aria-label*='reviewing' i]",
        "button[aria-pressed='true'][aria-label*='review' i]",
        "[data-testid*='review' i][aria-pressed='true']",
    ]

    for selector in reviewing_markers:
        locator = page.locator(selector)
        try:
            if await locator.count() > 0 and await locator.first.is_visible():
                return True
        except Exception:
            continue

    switch_selectors = [
        "button[aria-label*='review' i]",
        "[role='button'][aria-label*='review' i]",
        "button:has-text('Review')",
        "[role='button']:has-text('Review')",
        "[data-testid*='review' i]",
        "button[title*='review' i]",
    ]

    switched = await _click_first_visible(page, switch_selectors)
    if switched:
        await page.wait_for_timeout(400)
    return switched


async def _open_overleaf_comment_composer(page: Page) -> bool:
    if await _is_comment_composer_open(page):
        return True

    await _ensure_reviewing_mode(page)
    await page.wait_for_timeout(300)

    # Overleaf often shows a floating tooltip before the comment box itself.
    tooltip_selectors = [
        ".review-tooltip-add-comment-button",
        "[class*='review-tooltip'] button",
        "button[class*='add-comment']",
        "[data-testid*='add-comment-tooltip']",
        "[class*='tooltip'] [role='button']",
    ]

    for selector in tooltip_selectors:
        locator = page.locator(selector)
        try:
            if await locator.count() > 0 and await locator.first.is_visible():
                await locator.first.click()
                await page.wait_for_timeout(500)
                if await _is_comment_composer_open(page):
                    return True
        except Exception:
            continue

    # Fallback: find button via JS (React may portal it)
    try:
        clicked = await page.evaluate(
            """
            () => {
                const btn = document.querySelector('.review-tooltip-add-comment-button');
                if (btn) { btn.click(); return true; }
                const allBtns = Array.from(document.querySelectorAll('button, [role="button"]'));
                const commentBtn = allBtns.find(b => {
                    const text = (b.textContent || '').toLowerCase();
                    const label = (b.getAttribute('aria-label') || '').toLowerCase();
                    const title = (b.getAttribute('title') || '').toLowerCase();
                    return text.includes('add comment') || label.includes('add comment') ||
                        label.includes('comment') || title.includes('add comment') ||
                        (text.includes('comment') && b.closest('[class*="tooltip"], [class*="review"]'));
                });
                if (commentBtn) { commentBtn.click(); return true; }
                return false;
            }
            """
        )
        if clicked:
            await page.wait_for_timeout(500)
            if await _is_comment_composer_open(page):
                return True
    except Exception:
        pass

    # Last resort: keyboard shortcuts
    for shortcut in ["Meta+Shift+A", "Control+Shift+A", "Meta+Shift+M", "Control+Shift+M"]:
        try:
            await page.keyboard.press(shortcut)
            await page.wait_for_timeout(500)
            if await _is_comment_composer_open(page):
                return True
        except Exception:
            continue

    return False


async def _submit_overleaf_comment(page: Page, comment_text: str) -> bool:
    text_input_selectors = [
        "textarea.review-panel-add-comment-textarea",
        "textarea[placeholder*='comment' i]",
        "textarea[aria-label*='comment' i]",
        "[contenteditable='true'][aria-label*='comment' i]",
        "[contenteditable='true']",
    ]

    filled = False
    for selector in text_input_selectors:
        locator = page.locator(selector)
        try:
            count = await locator.count()
        except Exception:
            continue

        for index in range(count):
            target = locator.nth(index)
            try:
                if not await target.is_visible():
                    continue
                await target.click()
                await page.wait_for_timeout(100)
                tag_name = await target.evaluate("el => el.tagName.toLowerCase()")
                if tag_name == "textarea":
                    await target.fill(comment_text)
                else:
                    await target.fill("")
                    await page.keyboard.type(comment_text)
                filled = True
                break
            except Exception:
                continue
        if filled:
            break

    if not filled:
        return False

    submit_selectors = [
        "button[type='submit']",
        ".review-panel-add-comment-buttons button.btn-primary",
        "button:has-text('Comment'):visible",
        "button:has-text('Post'):visible",
        "[data-testid*='comment-submit']",
    ]

    if await _click_first_visible(page, submit_selectors):
        await page.wait_for_timeout(700)
        return not await _is_comment_composer_open(page)

    for shortcut in ["Meta+Enter", "Control+Enter"]:
        try:
            await page.keyboard.press(shortcut)
            await page.wait_for_timeout(500)
            if not await _is_comment_composer_open(page):
                return True
        except Exception:
            continue

    return False


async def _open_and_submit_overleaf_comment(page: Page, comment_text: str) -> bool:
    if not await _open_overleaf_comment_composer(page):
        return False

    posted = await _submit_overleaf_comment(page, comment_text)
    if posted:
        return True

    await page.wait_for_timeout(350)
    if await _is_comment_composer_open(page):
        try:
            await page.keyboard.press("Escape")
        except Exception:
            pass
    return False


def _has_structured_findings(review: ReviewResult) -> bool:
    return bool(review.findings)


async def add_inline_comments(page: Page, latex_text: str | dict[str, str], review: ReviewResult) -> dict[str, int]:
    file_map = latex_text if isinstance(latex_text, dict) else {"main.tex": latex_text}
    posted_count = 0
    failed_count = 0

    if _has_structured_findings(review):
        print("🤖 Adding comments from structured findings...")
        for finding in review.findings:
            posted = await post_comment(page, finding, file_map=file_map)
            if posted:
                posted_count += 1
            else:
                failed_count += 1
            await page.wait_for_timeout(300)

        await page.wait_for_timeout(1000)
        print(f"✅ Comments done. posted={posted_count} failed={failed_count} score={review.overall_score}/100")
        return {"comments_posted": posted_count, "comments_failed": failed_count}

    print("⚠️ No structured findings — no comments inserted.")
    return {"comments_posted": 0, "comments_failed": 0}


async def add_inline_comments_advanced(page: Page, latex_text: str, review: ReviewResult) -> None:
    await add_inline_comments(page, latex_text, review)


async def delete_ai_generated_comments(page: Page) -> int:
    prefixes = ["[CRITICAL]", "[MAJOR]", "[MINOR]", "[SUGGESTION]"]
    removed = 0

    await page.wait_for_timeout(400)

    for _ in range(12):
        hit = await page.evaluate(
            """
            ({ prefixes }) => {
                const nodes = Array.from(document.querySelectorAll('body *'));
                const target = nodes.find((el) => {
                    const text = (el.textContent || '').trim();
                    if (!text) return false;
                    return prefixes.some((prefix) => text.startsWith(prefix));
                });
                if (!target) return false;
                target.click();
                return true;
            }
            """,
            {"prefixes": prefixes},
        )

        if not hit:
            break

        await page.wait_for_timeout(250)
        delete_selectors = [
            "button:has-text('Delete')",
            "[role='menuitem']:has-text('Delete')",
            "button[aria-label*='delete' i]",
        ]
        deleted = await _click_first_visible(page, delete_selectors, timeout_ms=1000)
        if not deleted:
            break

        await page.wait_for_timeout(300)
        confirm_selectors = [
            "button:has-text('Confirm')",
            "button:has-text('Delete')",
            "button[aria-label*='confirm' i]",
        ]
        await _click_first_visible(page, confirm_selectors, timeout_ms=1000)
        await page.wait_for_timeout(300)
        removed += 1

    return removed
