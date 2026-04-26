import json
import re
import platform

import httpx
from playwright.async_api import Page

from core.config import settings
from models.schemas import ReviewFinding, ReviewResult
from services.json_utils import extract_json_object


async def _append_comment_section(page: Page, title: str, items: list[str]) -> None:
    if not items:
        return
    await page.keyboard.type(f"\n% {title}:\n")
    for idx, item in enumerate(items, 1):
        await page.keyboard.type(f"% {idx}. {item}\n")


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

    # Record current editor text so we can detect a file swap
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

            # Wait up to 2s for editor content to change
            for _ in range(10):
                await page.wait_for_timeout(200)
                new_text = await _get_editor_text(page)
                if new_text and new_text != prev_text:
                    return True
                # Also accept if active-file indicator confirms it
                active = await _get_active_file_name(page)
                if active and (target_file in active or active in target_file):
                    return True

            # Click was registered; optimistically assume it worked
            return True
        except Exception:
            continue

    # Fallback: Ctrl/Cmd+P file finder
    try:
        await page.keyboard.press("Meta+p" if platform.system() == "Darwin" else "Control+p")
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

    # CM6 uses virtual rendering — only the visible portion is in the DOM.
    # Use short word-based overlap instead of a fixed prefix snippet.
    expected_words = set(expected_text.split())
    editor_words = set(editor_text.split())
    overlap = expected_words & editor_words
    return len(overlap) >= 3


async def select_text_in_editor(page: Page, anchor_text: str, line_hint: int | None) -> bool:
    anchor_text = (anchor_text or "").strip()
    
    # Strategy 1: Native DOM text selection across CM6 text nodes
    if anchor_text:
        selected = await page.evaluate(
            """
            (anchorText) => {
                const editor = document.querySelector('.cm-content');
                if (!editor) return false;
                
                // Gather all text nodes in order
                const walker = document.createTreeWalker(editor, NodeFilter.SHOW_TEXT);
                const nodes = [];
                let n;
                while (n = walker.nextNode()) nodes.push(n);
                
                // Build full text and find anchor index
                let fullText = '';
                const offsets = [];
                for (const node of nodes) {
                    offsets.push(fullText.length);
                    fullText += node.textContent;
                }
                
                const idx = fullText.indexOf(anchorText);
                if (idx === -1) return false;
                
                // Map start/end back to text nodes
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
                
                // Scroll into view
                const rect = range.getBoundingClientRect();
                if (rect.top < 100 || rect.bottom > window.innerHeight - 100) {
                    const lineEl = startNode.parentElement?.closest('.cm-line');
                    if (lineEl) lineEl.scrollIntoView({block: 'center', behavior: 'smooth'});
                }
                
                // Focus editor so Overleaf detects the selection
                editor.focus();
                return true;
            }
            """,
            anchor_text
        )
        if selected:
            await page.wait_for_timeout(400)
            return True

    # Strategy 2: Line hint — select entire line by DOM
    if line_hint and line_hint > 0:
        clicked = await page.evaluate(
            """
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
                
                line.scrollIntoView({block: 'center'});
                document.querySelector('.cm-content')?.focus();
                return true;
            }
            """,
            line_hint
        )
        if clicked:
            await page.wait_for_timeout(400)
            return True

    return False


async def _verify_comment_posted(page: Page, expected_snippet: str) -> bool:
    try:
        body_text = await page.evaluate("() => document.body.innerText || ''")
        return expected_snippet in body_text
    except Exception:
        return False


async def post_comment_with_verification(page: Page, finding: ReviewFinding, max_retries: int = 3) -> bool:
    comment_text = _comment_text_for_finding(finding)
    verify_snippet = ((finding.suggestion or "").strip() or comment_text)[:80]

    for attempt in range(max_retries):
        selected = await select_text_in_editor(page, finding.anchor_text, finding.line_hint)
        print(f"[editor]   attempt {attempt+1}: select_text={selected}")
        if not selected:
            await page.wait_for_timeout(250)
            continue

        # Give Overleaf time to show its "Add comment" tooltip after selection
        await page.wait_for_timeout(800)

        composer_open = await _open_overleaf_comment_composer(page)
        print(f"[editor]   attempt {attempt+1}: composer_open={composer_open}")

        if not composer_open:
            # Try right-clicking to get context menu as another way to open composer
            try:
                cm = page.locator(".cm-content")
                if await cm.count() > 0:
                    await cm.first.click(button="right")
                    await page.wait_for_timeout(500)
                    right_click_opened = await _is_comment_composer_open(page)
                    if not right_click_opened:
                        # Look for "Add comment" in any context menu
                        menu_item = page.locator("text=Add comment, [role='menuitem']:has-text('comment')")
                        if await menu_item.count() > 0 and await menu_item.first.is_visible():
                            await menu_item.first.click()
                            await page.wait_for_timeout(500)
                            composer_open = await _is_comment_composer_open(page)
            except Exception:
                pass

        posted = await _open_and_submit_overleaf_comment(page, comment_text)
        print(f"[editor]   attempt {attempt+1}: posted={posted}")
        await page.wait_for_timeout(350)
        if posted:
            return True

        try:
            await page.keyboard.press("Escape")
        except Exception:
            pass
        await page.reload(wait_until="domcontentloaded")
        await page.wait_for_timeout(2000)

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
    print(f"[editor] post_comment_with_verification result: {result}")
    return result


def _search_shortcut() -> str:
    import platform

    return "Meta+f" if platform.system() == "Darwin" else "Control+f"


def _normalize_text(text: str) -> str:
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?(?:\{[^{}]*\})?", " ", text)
    return text.strip().lower()


def _fold_spaces(text: str) -> str:
    return " ".join((text or "").split()).strip().lower()


def _literal_contains(haystack: str, needle: str) -> bool:
    if not haystack or not needle:
        return False

    if needle in haystack:
        return True

    return _fold_spaces(needle) in _fold_spaces(haystack)


def _is_generated_review_line(line: str) -> bool:
    stripped = line.strip()
    return stripped.startswith("% FINDING") or stripped.startswith("% Suggestion:")


def _split_latex_into_chunks(latex_text: str) -> list[tuple[str, list[str]]]:
    section_pattern = re.compile(r"(?=\\(?:section|subsection|subsubsection)\*?\{)")
    parts = section_pattern.split(latex_text)
    parts = [part for part in parts if part.strip()]

    if not parts:
        return [("Document", [line for line in latex_text.splitlines() if line.strip() and not _is_generated_review_line(line)])]

    chunks: list[tuple[str, list[str]]] = []
    current_label = "Document"
    current_lines: list[str] = []
    current_text = ""

    for part in parts:
        stripped = part.strip()
        heading_match = re.match(r"\\(?:section|subsection|subsubsection)\*?\{([^}]*)\}", stripped)
        if heading_match:
            current_label = heading_match.group(1).strip() or "Document"

        part_lines = [line for line in part.splitlines() if line.strip() and not _is_generated_review_line(line)]
        if current_text and len(current_text) + len(part) > 4500:
            chunks.append((current_label, current_lines))
            current_lines = []
            current_text = ""

        current_lines.extend(part_lines)
        current_text += part

        if len(current_text) >= 4500:
            chunks.append((current_label, current_lines))
            current_lines = []
            current_text = ""

    if current_lines:
        chunks.append((current_label, current_lines))

    return chunks or [("Document", [line for line in latex_text.splitlines() if line.strip() and not _is_generated_review_line(line)])]


def _extract_line_candidates(latex_text: str) -> list[str]:
    return [line for line in latex_text.splitlines() if line.strip() and not _is_generated_review_line(line)]


def _score_line_for_finding(line: str, finding: ReviewFinding, line_number: int | None = None) -> int:
    score = 0
    line_folded = _fold_spaces(line)

    if finding.anchor_text and _literal_contains(line, finding.anchor_text):
        score += 16

    if finding.section_name and _literal_contains(line, finding.section_name):
        score += 6

    issue_tokens = [
        token.lower()
        for token in re.findall(r"[A-Za-z][A-Za-z0-9_-]+", finding.issue)
        if len(token) > 3
    ]
    for token in issue_tokens:
        if token in line_folded:
            score += 1

    suggestion_tokens = [
        token.lower()
        for token in re.findall(r"[A-Za-z][A-Za-z0-9_-]+", finding.suggestion)
        if len(token) > 3
    ]
    for token in suggestion_tokens[:4]:
        if token in line_folded:
            score += 1

    if finding.line_hint and line_number:
        distance = abs(line_number - finding.line_hint)
        if distance == 0:
            score += 20
        elif distance == 1:
            score += 10
        elif distance == 2:
            score += 5

    return score


def _resolve_best_source_line(latex_text: str, finding: ReviewFinding) -> str | None:
    chunks = _split_latex_into_chunks(latex_text)
    if not chunks:
        return None

    best_line = None
    best_score = -1

    for chunk_label, lines in chunks:
        chunk_text = "\n".join(lines)
        chunk_label_folded = _fold_spaces(chunk_label)
        chunk_text_folded = _fold_spaces(chunk_text)
        chunk_score = 0

        if finding.section_name:
            section_folded = _fold_spaces(finding.section_name)
            if section_folded and section_folded in chunk_label_folded:
                chunk_score += 10
            elif section_folded and section_folded in chunk_text_folded:
                chunk_score += 6

        if finding.anchor_text:
            if _literal_contains(chunk_text, finding.anchor_text):
                chunk_score += 12

        issue_tokens = [
            token.lower()
            for token in re.findall(r"[A-Za-z][A-Za-z0-9_-]+", finding.issue)
            if len(token) > 3
        ]
        for token in issue_tokens[:4]:
            if token in chunk_text_folded:
                chunk_score += 1

        for line_number, line in enumerate(lines, start=1):
            score = chunk_score * 2 + _score_line_for_finding(line, finding, line_number)
            if score > best_score:
                best_score = score
                best_line = line

    if best_score <= 0:
        return None

    return best_line


def _build_search_candidates(line_text: str, finding: ReviewFinding) -> list[str]:
    candidates: list[str] = []

    def add_candidate(value: str | None) -> None:
        if not value:
            return
        cleaned = " ".join(value.split()).strip()
        if cleaned and cleaned not in candidates:
            candidates.append(cleaned)

    add_candidate(finding.anchor_text)
    add_candidate(finding.section_name or "")
    add_candidate(line_text)

    words = [w for w in re.findall(r"[A-Za-z][A-Za-z0-9_-]+", line_text) if len(w) > 3]
    if words:
        add_candidate(" ".join(words[:8]))
        add_candidate(" ".join(words[:5]))

    return candidates


def _score_editor_line(line_text: str, search_terms: list[str]) -> int:
    if _is_generated_review_line(line_text):
        return 0

    line_folded = _fold_spaces(line_text)
    if not line_folded:
        return 0

    score = 0
    for term in search_terms:
        raw_term = (term or "").strip()
        if raw_term and raw_term in line_text:
            score += 40

        folded_term = _fold_spaces(term)
        if not folded_term:
            continue

        if folded_term in line_folded:
            score += 20
            continue

        if line_folded in folded_term and len(line_folded) > 12:
            score += 10

    return score


async def _insert_source_comment_at_line(page: Page, search_terms: list[str], comment_text: str) -> bool:
    if not search_terms:
        return False

    comment_anchor = search_terms[0] if search_terms else ""
    result = await page.evaluate(
        """
                ({ searchTerms, commentAnchor }) => {
          function getEditorHandle() {
            const roots = Array.from(document.querySelectorAll(".cm-editor, .cm-content, .CodeMirror"));
            for (const root of roots) {
              let node = root;
              while (node) {
                if (node.cmView && node.cmView.rootView && node.cmView.rootView.view) {
                  return { type: "cm6", view: node.cmView.rootView.view };
                }
                if (node.CodeMirror) {
                  return { type: "cm5", view: node.CodeMirror };
                }
                node = node.parentElement;
              }
            }
            return null;
          }

          function isGeneratedReviewLine(line) {
            const stripped = line.trim();
            return stripped.startsWith("% FINDING") || stripped.startsWith("% Suggestion:");
          }

          function normalizeText(text) {
                        return (text || "")
                            .trim()
                            .split(/\\s+/)
                            .join(" ")
                            .toLowerCase();
          }

          function scoreLine(lineText, terms) {
            if (isGeneratedReviewLine(lineText)) {
              return 0;
            }

            const normalizedLine = normalizeText(lineText);
            if (!normalizedLine) {
                            let rawOnlyScore = 0;
                            for (const term of terms) {
                                const raw = (term || "").trim();
                                if (raw && lineText.includes(raw)) {
                                    rawOnlyScore += 40;
                                }
                            }
                            if (rawOnlyScore <= 0) {
                                return 0;
                            }
                            return rawOnlyScore;
            }

            let score = 0;
            for (const term of terms) {
                            const rawTerm = (term || "").trim();
                            if (rawTerm && lineText.includes(rawTerm)) {
                                score += 40;
                            }

                            const foldedTerm = normalizeText(term || "");
                            if (!foldedTerm) {
                continue;
              }

                            if (normalizedLine.includes(foldedTerm)) {
                score += 20;
                continue;
              }

                            if (foldedTerm.includes(normalizedLine) && normalizedLine.length > 12) {
                score += 10;
              }
            }

            return score;
          }

          const editor = getEditorHandle();
          if (!editor) {
            return { ok: false, reason: "editor-not-found" };
          }

          const lines =
            editor.type === "cm6"
              ? editor.view.state.doc.toString().split("\\n")
              : editor.view.getValue().split("\\n");

          let bestIndex = -1;
          let bestScore = 0;
          for (let index = 0; index < lines.length; index += 1) {
            const score = scoreLine(lines[index], searchTerms);
            if (score > bestScore) {
              bestScore = score;
              bestIndex = index;
            }
          }

          if (bestIndex < 0 || bestScore <= 0) {
            return { ok: false, reason: "no-matching-line" };
          }

          if (editor.type === "cm6") {
            const line = editor.view.state.doc.line(bestIndex + 1);
            const lineText = lines[bestIndex] || "";
            let from = line.from;
            let to = line.to;

            const anchor = (commentAnchor || "").trim();
            if (anchor && lineText.includes(anchor)) {
              const start = lineText.indexOf(anchor);
              const end = start + anchor.length;
              from = line.from + start;
              to = line.from + end;
            } else if (lineText.trim()) {
              const trimmedStart = lineText.length - lineText.trimStart().length;
              const trimmedEnd = lineText.trimEnd().length;
              from = line.from + trimmedStart;
              to = line.from + Math.max(trimmedEnd, trimmedStart + 1);
            }

            editor.view.dispatch({
              selection: { anchor: from, head: to },
              scrollIntoView: true,
            });
            editor.view.focus();
          } else {
            const doc = editor.view.getDoc();
            const lineText = doc.getLine(bestIndex);
            let fromCh = 0;
            let toCh = Math.max(lineText.length, 1);

            const anchor = (commentAnchor || "").trim();
            if (anchor && lineText.includes(anchor)) {
              const start = lineText.indexOf(anchor);
              const end = start + anchor.length;
              fromCh = start;
              toCh = Math.max(end, start + 1);
            } else if (lineText.trim()) {
              const trimmedStart = lineText.length - lineText.trimStart().length;
              const trimmedEnd = lineText.trimEnd().length;
              fromCh = trimmedStart;
              toCh = Math.max(trimmedEnd, trimmedStart + 1);
            }

            doc.setSelection({ line: bestIndex, ch: fromCh }, { line: bestIndex, ch: toCh });
            editor.view.focus();
            editor.view.scrollIntoView({ line: bestIndex, ch: 0 }, 120);
          }

          return { ok: true, line: lines[bestIndex], score: bestScore, index: bestIndex + 1 };
        }
        """,
        {"searchTerms": search_terms, "commentAnchor": comment_anchor},
    )

    if result and result.get("ok"):
        return await _open_and_submit_overleaf_comment(page, comment_text)

    return False


async def post_comment_by_target_text(page: Page, target_text: str, comment_body: str) -> bool:
    normalized_target = " ".join((target_text or "").split()).strip()
    normalized_body = (comment_body or "").strip()

    if not normalized_target or not normalized_body:
        return False

    targeted = await _insert_source_comment_at_line(page, [normalized_target], normalized_body)
    if targeted:
        return True

    selected = await _select_any_source_text(page, normalized_target)
    if not selected:
        return False

    return await _open_and_submit_overleaf_comment(page, normalized_body)


async def _select_any_source_text(page: Page, preferred_text: str) -> bool:
    return await page.evaluate(
        """
        (anchorText) => {
                    function findTextNode(root, target) {
                        const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
                        let firstNonEmpty = null;

                        while (walker.nextNode()) {
                            const node = walker.currentNode;
                            const text = (node.textContent || "").trim();
                            if (!text) {
                                continue;
                            }

                            if (!firstNonEmpty) {
                                firstNonEmpty = node;
                            }

                            if (target && (node.textContent || "").includes(target)) {
                                return { node, targetFound: true };
                            }
                        }

                        if (firstNonEmpty) {
                            return { node: firstNonEmpty, targetFound: false };
                        }

                        return null;
                    }

                    const editor = document.querySelector(".cm-content") || document.querySelector(".CodeMirror-code");
                    if (!editor) {
                        return false;
                    }

                    const target = (anchorText || "").trim();

                    const found = findTextNode(editor, target);
                    if (!found || !found.node) {
                        return false;
                    }

                    const text = found.node.textContent || "";
                    const start = 0;
                    const end = Math.max(1, Math.min(text.length, 80));

                    const selection = window.getSelection();
                    if (!selection) {
                        return false;
                    }

                    const range = document.createRange();
                    range.setStart(found.node, start);
                    range.setEnd(found.node, end);
                    selection.removeAllRanges();
                    selection.addRange(range);

                    return true;
                }
                """,
        preferred_text,
    )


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

    # Ensure review mode is on
    await _ensure_reviewing_mode(page)
    await page.wait_for_timeout(300)

    # CRITICAL: After native text selection, Overleaf shows a tooltip.
    # Wait for it and click it.
    tooltip_selectors = [
        ".review-tooltip-add-comment-button",
        "[class*='review-tooltip'] button",
        "button[class*='add-comment']",
        "[data-testid*='add-comment-tooltip']",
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

    # Fallback: try to find the button via JS (sometimes React portals it elsewhere)
    try:
        clicked = await page.evaluate(
            """
            () => {
                const btn = document.querySelector('.review-tooltip-add-comment-button');
                if (btn) { btn.click(); return true; }
                // Search by text content in case class names changed
                const allBtns = Array.from(document.querySelectorAll('button, [role="button"]'));
                const commentBtn = allBtns.find(b => 
                    (b.textContent || '').toLowerCase().includes('add comment') ||
                    (b.getAttribute('aria-label') || '').toLowerCase().includes('add comment')
                );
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

    # Last resort: keyboard shortcuts (macOS vs Linux/Windows)
    shortcuts = ["Meta+Shift+A", "Control+Shift+A", "Meta+Shift+M", "Control+Shift+M"]
    for shortcut in shortcuts:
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
                
                await target.click()  # Ensure focus
                await page.wait_for_timeout(100)
                
                tag_name = await target.evaluate("el => el.tagName.toLowerCase()")
                if tag_name == "textarea":
                    await target.fill(comment_text)
                else:
                    await target.fill("")  # Clear
                    await page.keyboard.type(comment_text)
                
                filled = True
                break
            except Exception:
                continue
        if filled:
            break

    if not filled:
        return False

    # Submit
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

    # Fallback: Meta+Enter / Ctrl+Enter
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


def _issue_terms(finding: ReviewFinding) -> list[str]:
    tokens = [
        token
        for token in re.findall(r"[A-Za-z][A-Za-z0-9_-]+", finding.issue)
        if len(token) > 4
    ]
    if not tokens:
        return []
    return [" ".join(tokens[:6]), " ".join(tokens[:3])]


async def _insert_finding_comment(page: Page, latex_text: str, finding: ReviewFinding) -> None:
    editor_selector = ".cm-content, .CodeMirror"
    await page.wait_for_selector(editor_selector, timeout=30000)

    editor = page.locator(".cm-content").first
    if await editor.count() == 0:
        editor = page.locator(".CodeMirror").first
    await editor.click()

    comment_text = _comment_text_for_finding(finding)
    resolved_line = _resolve_best_source_line(latex_text, finding)
    search_terms = _build_search_candidates(resolved_line or "", finding)

    print(f"   Finding: {finding.issue}")
    print(f"   Anchor: {finding.anchor_text or '[none]'}")
    if finding.line_hint:
        print(f"   Line hint: {finding.line_hint}")
    print(f"   Search terms: {search_terms[:3]}")
    if resolved_line:
        print(f"   Resolved line: {resolved_line[:140]}")

    attempts: list[list[str]] = []
    if search_terms:
        attempts.append(search_terms)

    fallback_terms = _issue_terms(finding)
    if fallback_terms:
        attempts.append(fallback_terms)

    for terms in attempts:
        inserted = await _insert_source_comment_at_line(page, terms, comment_text)
        if inserted:
            print("   Overleaf native comment added")
            return
        await page.wait_for_timeout(200)

    fallback_anchor = finding.anchor_text or resolved_line or finding.issue
    fallback_selected = await _select_any_source_text(page, fallback_anchor)
    if fallback_selected:
        fallback_posted = await _open_and_submit_overleaf_comment(page, comment_text)
        if fallback_posted:
            print("   Overleaf native comment added (fallback anchor)")
            return

    broad_fallback_selected = await _select_any_source_text(page, "")
    if broad_fallback_selected:
        broad_fallback_posted = await _open_and_submit_overleaf_comment(page, comment_text)
        if broad_fallback_posted:
            print("   Overleaf native comment added (broad fallback)")
            return

    print(f"⚠️ Could not place source comment for: {finding.issue}")
    print(f"   Anchor: {finding.anchor_text or '[none]'}")
    print("   Tried targeted and broad fallbacks, but submission failed.")


def _has_structured_findings(review: ReviewResult) -> bool:
    return bool(review.findings)


async def generate_contextual_comments(latex_text: str, review: ReviewResult) -> dict:
    """
    Use AI to generate more contextual and specific comments based on the document content
    """

    # Prepare a prompt for the AI to generate better comments
    prompt = f"""You are an expert academic reviewer. Based on your analysis, create specific, actionable comments for this LaTeX document.

DOCUMENT ANALYSIS RESULTS:
- Overall Score: {review.overall_score}/100
- Major Issues Found: {review.major_issues}
- Typos Found: {review.typos}
- Document Metadata: {review.document_metadata.model_dump()}

DOCUMENT CONTENT (first 1000 chars):
{latex_text[:1000]}...

Generate specific, actionable comments organized in sections. Focus on:
1. Structure and organization
2. Content quality and clarity
3. Technical writing improvements
4. Specific suggestions for each issue found

Respond with JSON in this exact format:
{{
  "header_comment": "Brief overall assessment in one line",
  "structural_comments": ["comment1", "comment2", ...],
  "content_comments": ["comment1", "comment2", ...],
  "technical_comments": ["comment1", "comment2", ...],
  "specific_fixes": ["fix1", "fix2", ...]
}}

JSON response:"""

    try:
        if settings.ai_provider == "ollama":
            async with httpx.AsyncClient(timeout=120.0) as client:
                response = await client.post(
                    f"{settings.ollama_base_url}/api/generate",
                    json={
                        "model": settings.ollama_model,
                        "prompt": prompt,
                        "stream": False,
                    },
                )
                response.raise_for_status()
                result = response.json()
                ai_response = result.get("response", "")

        else:
            # Fallback for other providers
            return _generate_basic_comments(review)

        # Parse AI response
        try:
            return extract_json_object(ai_response)

        except (json.JSONDecodeError, ValueError):
            print("AI response parsing failed, using basic comments")
            return _generate_basic_comments(review)

    except Exception as e:
        print(f"AI comment generation failed: {e}")
        return _generate_basic_comments(review)


def _generate_basic_comments(review: ReviewResult) -> dict:
    """Generate basic structured comments as fallback"""
    return {
        "header_comment": f"Automated review completed - Score: {review.overall_score}/100",
        "structural_comments": review.major_issues[:3] if review.major_issues else ["Document structure appears well-organized"],
        "content_comments": ["Review content for clarity and academic tone"],
        "technical_comments": ["Check formatting consistency throughout"],
        "specific_fixes": review.typos[:5] if review.typos else ["No obvious typos detected"]
    }


async def add_inline_comments(page: Page, latex_text: str | dict[str, str], review: ReviewResult) -> dict[str, int]:
    """
    Enhanced AI-controlled comment insertion with contextual analysis
    """

    file_map = latex_text if isinstance(latex_text, dict) else {"main.tex": latex_text}
    posted_count = 0
    failed_count = 0

    if _has_structured_findings(review):
        print("🤖 Adding issue comments from structured findings...")
        for finding in review.findings:
            posted = await post_comment(page, finding, file_map=file_map)
            if posted:
                posted_count += 1
            else:
                failed_count += 1
            await page.wait_for_timeout(300)

        await page.wait_for_timeout(2000)
        print(f"✅ Structured comments added! Score: {review.overall_score}/100")
        return {"comments_posted": posted_count, "comments_failed": failed_count}

    print("⚠️ No structured findings were available, so no comments were inserted.")
    return {"comments_posted": 0, "comments_failed": 0}


async def add_inline_comments_advanced(page: Page, latex_text: str, review: ReviewResult) -> None:
    """
    Advanced version: Try to add inline comments next to specific issues.

    This version attempts to find specific text patterns and add contextual comments
    """

    # First add the standard comments at the location of each finding.
    await add_inline_comments(page, latex_text, review)
    print("✅ Advanced mode completed using native Overleaf comments only")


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
