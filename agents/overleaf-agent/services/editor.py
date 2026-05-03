import platform
import re

from playwright.async_api import Page
from rapidfuzz import fuzz

from models.schemas import ReviewFinding, ReviewResult


_FUZZY_LINE_MATCH_THRESHOLD = 78


def _modifier_key() -> str:
    return "Meta" if platform.system() == "Darwin" else "Control"


def _shortcut(key: str) -> str:
    return f"{_modifier_key()}+{key}"


def _comment_text_for_finding(finding: ReviewFinding) -> str:
    tag = finding.comment_type.upper()
    body = (finding.comment_body or "").strip()
    suggestion = (finding.suggestion or "").strip()
    if suggestion:
        return f"[{tag}] {body}\n\n[SUGGESTION] {suggestion}"
    return f"[{tag}] {body}"


def _normalize_for_fuzzy(text: str) -> str:
    return " ".join((text or "").split()).strip().lower()


def _candidate_anchor_terms(finding: ReviewFinding) -> list[str]:
    candidates: list[str] = []

    def add(value: str | None) -> None:
        cleaned = " ".join((value or "").split()).strip()
        if cleaned and cleaned not in candidates:
            candidates.append(cleaned)

    add(finding.target_text)

    body_tokens = [
        token
        for token in re.findall(r"[A-Za-z][A-Za-z0-9_-]+", finding.comment_body or "")
        if len(token) > 3
    ]
    if body_tokens:
        add(" ".join(body_tokens[:8]))
        add(" ".join(body_tokens[:5]))

    suggestion_tokens = [
        token
        for token in re.findall(r"[A-Za-z][A-Za-z0-9_-]+", finding.suggestion or "")
        if len(token) > 3
    ]
    if suggestion_tokens:
        add(" ".join(suggestion_tokens[:6]))

    return candidates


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
    if not anchor_text:
        return False

    selected = await page.evaluate(
        """
        (anchorText) => {
            function getEditorHandle() {
                const roots = Array.from(document.querySelectorAll('.cm-editor, .cm-content, .CodeMirror'));
                for (const root of roots) {
                    let node = root;
                    while (node) {
                        if (node.cmView && node.cmView.rootView && node.cmView.rootView.view) {
                            return { type: 'cm6', view: node.cmView.rootView.view };
                        }
                        if (node.CodeMirror) {
                            return { type: 'cm5', view: node.CodeMirror };
                        }
                        node = node.parentElement;
                    }
                }
                return null;
            }

            const editor = getEditorHandle();
            if (!editor) return false;

            if (editor.type === 'cm6') {
                const docText = editor.view.state.doc.toString();
                const idx = docText.indexOf(anchorText);
                if (idx === -1) return false;
                editor.view.dispatch({
                    selection: { anchor: idx, head: idx + anchorText.length },
                    scrollIntoView: true,
                });
                editor.view.focus();
                // Also set the browser DOM selection so Overleaf's tooltip fires.
                // CM6 dispatch only updates internal state; Overleaf watches selectionchange.
                try {
                    const from = editor.view.domAtPos(idx);
                    const to = editor.view.domAtPos(idx + anchorText.length);
                    const sel = window.getSelection();
                    const range = document.createRange();
                    range.setStart(from.node, from.offset);
                    range.setEnd(to.node, to.offset);
                    sel.removeAllRanges();
                    sel.addRange(range);
                } catch(e) {}
                return true;
            }

            // CM5
            const doc = editor.view.getDoc();
            const text = doc.getValue();
            const idx = text.indexOf(anchorText);
            if (idx === -1) return false;
            const before = text.substring(0, idx);
            const beforeLines = before.split('\\n');
            const startLine = beforeLines.length - 1;
            const startCh = beforeLines[beforeLines.length - 1].length;
            const afterEnd = text.substring(0, idx + anchorText.length);
            const afterLines = afterEnd.split('\\n');
            const endLine = afterLines.length - 1;
            const endCh = afterLines[afterLines.length - 1].length;
            doc.setSelection({ line: startLine, ch: startCh }, { line: endLine, ch: endCh });
            editor.view.focus();
            editor.view.scrollIntoView({ line: startLine, ch: startCh }, 120);
            return true;
        }
        """,
        anchor_text,
    )
    if selected:
        await page.wait_for_timeout(500)
    return bool(selected)


async def _select_text_via_find(page: Page, anchor_text: str) -> bool:
    anchor_text = (anchor_text or "").strip()
    if not anchor_text:
        return False

    try:
        await page.keyboard.press(_shortcut("f"))
        await page.wait_for_timeout(200)
        await page.keyboard.type(anchor_text)
        await page.wait_for_timeout(200)
        await page.keyboard.press("Enter")
        await page.wait_for_timeout(200)
        await page.keyboard.press("Escape")
        return True
    except Exception:
        return False


async def _select_text_with_fuzzy_match(page: Page, candidates: list[str]) -> bool:
    normalized_candidates = [_normalize_for_fuzzy(candidate) for candidate in candidates if candidate]
    normalized_candidates = [candidate for candidate in normalized_candidates if candidate]
    if not normalized_candidates:
        return False

    line_texts = []
    try:
        line_texts = await page.evaluate(
            """
            () => [...document.querySelectorAll('.cm-line')].map(line => line.textContent || '')
            """
        )
    except Exception:
        return False

    best_index = -1
    best_score = 0

    for index, line_text in enumerate(line_texts or []):
        normalized_line = _normalize_for_fuzzy(line_text)
        if not normalized_line:
            continue
        score = max(fuzz.partial_ratio(candidate, normalized_line) for candidate in normalized_candidates)
        if score > best_score:
            best_score = score
            best_index = index

    if best_index < 0 or best_score < _FUZZY_LINE_MATCH_THRESHOLD:
        return False

    selected = await page.evaluate(
        """
        (index) => {
            const lines = document.querySelectorAll('.cm-line');
            const line = lines[index];
            if (!line) return false;
            line.scrollIntoView({ block: 'center' });
            const range = document.createRange();
            range.selectNodeContents(line);
            const selection = window.getSelection();
            if (!selection) return false;
            selection.removeAllRanges();
            selection.addRange(range);
            document.querySelector('.cm-content')?.focus();
            return true;
        }
        """,
        best_index,
    )
    if selected:
        await page.wait_for_timeout(400)
    return bool(selected)


async def post_comment_with_verification(page: Page, finding: ReviewFinding, max_retries: int = 3) -> bool:
    comment_text = _comment_text_for_finding(finding)
    fuzzy_candidates = _candidate_anchor_terms(finding)

    for attempt in range(max_retries):
        selected = await select_text_in_editor(page, finding.target_text, None)
        if not selected:
            selected = await _select_text_via_find(page, finding.target_text)
        if not selected:
            selected = await _select_text_with_fuzzy_match(page, fuzzy_candidates)
        print(f"[editor]   attempt {attempt+1}: select_text={selected}")
        if not selected:
            await page.wait_for_timeout(250)
            continue

        # Wait for Overleaf's "Add comment" tooltip (triggered by selectionchange)
        try:
            await page.wait_for_selector(
                ".review-tooltip-add-comment-button, [class*='review-tooltip'] button",
                state="visible",
                timeout=3_000,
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
    if file_map:
        from services.finding_routing import best_file_for_finding

        target_file = best_file_for_finding(
            file_name_hint=getattr(finding, "file_name", None),
            target_text=finding.target_text,
            file_map=file_map,
        )
        if target_file:
            try:
                await _navigate_to_file(page, target_file)
                await page.wait_for_timeout(350)
            except Exception:
                pass

    result = await post_comment_with_verification(page, finding)
    print(f"[editor] post_comment result: {result}")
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

    if finding.target_text and _literal_contains(line, finding.target_text):
        score += 16

    body_tokens = [
        token.lower()
        for token in re.findall(r"[A-Za-z][A-Za-z0-9_-]+", finding.comment_body)
        if len(token) > 3
    ]
    for token in body_tokens[:6]:
        if token in line_folded:
            score += 1

    return score


def _resolve_best_source_line(latex_text: str, finding: ReviewFinding) -> str | None:
    chunks = _split_latex_into_chunks(latex_text)
    if not chunks:
        return None

    best_line = None
    best_score = -1

    for chunk_label, lines in chunks:
        chunk_text = "\n".join(lines)
        chunk_text_folded = _fold_spaces(chunk_text)
        chunk_score = 0

        if finding.target_text:
            if _literal_contains(chunk_text, finding.target_text):
                chunk_score += 12

        body_tokens = [
            token.lower()
            for token in re.findall(r"[A-Za-z][A-Za-z0-9_-]+", finding.comment_body)
            if len(token) > 3
        ]
        for token in body_tokens[:4]:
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

    add_candidate(finding.target_text)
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
        ".review-panel [contenteditable='true'][role='textbox']:not(.cm-content):not(.cm-line)",
        "div[role='dialog'] [contenteditable='true'][role='textbox']:not(.cm-content):not(.cm-line)",
        "[data-testid*='comment' i] [contenteditable='true'][role='textbox']:not(.cm-content):not(.cm-line)",
    ]

    for selector in composer_selectors:
        locator = page.locator(selector)
        try:
            if await locator.count() > 0 and await locator.first.is_visible():
                return True
        except Exception:
            continue

    return False


async def _wait_for_composer_to_close(page: Page, timeout_ms: int = 3000) -> bool:
    elapsed = 0
    interval = 200
    while elapsed <= timeout_ms:
        if not await _is_comment_composer_open(page):
            return True
        await page.wait_for_timeout(interval)
        elapsed += interval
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

    # Nudge the page so selection-driven tooltips (which rely on selectionchange/mousemove)
    # have a chance to render in newer Overleaf UIs.
    try:
        await page.mouse.move(10, 10)
        await page.wait_for_timeout(80)
    except Exception:
        pass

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

    # Fallback: try any visible "comment" button (Overleaf UI variants).
    try:
        clicked = await page.evaluate(
            """
            () => {
                const candidates = Array.from(document.querySelectorAll('button, [role="button"]'));
                for (const el of candidates) {
                    const style = window.getComputedStyle(el);
                    if (style.visibility === 'hidden' || style.display === 'none') continue;
                    const rect = el.getBoundingClientRect();
                    if (!rect || rect.width < 10 || rect.height < 10) continue;

                    const label = ((el.getAttribute('aria-label') || '') + ' ' + (el.getAttribute('title') || '') + ' ' + (el.textContent || '')).toLowerCase();
                    if (!label.includes('comment')) continue;
                    // Prefer explicit "add comment" actions; skip "comments" sidebars if possible.
                    if (label.includes('add comment') || label.trim() === 'comment' || label.includes('new comment')) {
                        el.click();
                        return true;
                    }
                }
                // Second pass: click anything that looks like an add-comment action.
                for (const el of candidates) {
                    const style = window.getComputedStyle(el);
                    if (style.visibility === 'hidden' || style.display === 'none') continue;
                    const rect = el.getBoundingClientRect();
                    if (!rect || rect.width < 10 || rect.height < 10) continue;

                    const label = ((el.getAttribute('aria-label') || '') + ' ' + (el.getAttribute('title') || '') + ' ' + (el.textContent || '')).toLowerCase();
                    if (label.includes('add') && label.includes('comment')) {
                        el.click();
                        return true;
                    }
                }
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
    for shortcut in [
        "Meta+Shift+A",
        "Control+Shift+A",
        "Meta+Shift+M",
        "Control+Shift+M",
        "Meta+Alt+M",
        "Control+Alt+M",
        "Meta+Alt+C",
        "Control+Alt+C",
    ]:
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
        "div[role='dialog'] textarea",
        "[data-testid*='comment' i] textarea",
    ]
    contenteditable_selectors = [
        ".review-panel [contenteditable='true'][role='textbox']:not(.cm-content):not(.cm-line)",
        "div[role='dialog'] [contenteditable='true'][role='textbox']:not(.cm-content):not(.cm-line)",
        "[data-testid*='comment' i] [contenteditable='true'][role='textbox']:not(.cm-content):not(.cm-line)",
    ]

    filled = False
    selector_stats: list[str] = []
    for selector in text_input_selectors:
        locator = page.locator(selector)
        try:
            count = await locator.count()
        except Exception:
            continue

        visible_count = 0

        for index in range(count):
            target = locator.nth(index)
            try:
                if not await target.is_visible():
                    continue
                visible_count += 1
                flags = await target.evaluate(
                    """
                    el => {
                        const label = (el.getAttribute('aria-label') || '').toLowerCase();
                        const placeholder = (el.getAttribute('placeholder') || '').toLowerCase();
                        const cls = (el.className || '').toLowerCase();
                        const hasCommentHint = cls.includes('review-panel-add-comment-textarea')
                            || label.includes('comment')
                            || placeholder.includes('comment');
                        const inEditor = el.closest('.cm-editor') !== null || el.classList.contains('cm-content');
                        return { hasCommentHint, inEditor };
                    }
                    """
                )
                if flags.get("inEditor") and not flags.get("hasCommentHint"):
                    continue
                await target.click()
                await page.wait_for_timeout(100)
                await target.fill(comment_text)
                filled = True
                break
            except Exception:
                continue
        if filled:
            break
        if count:
            selector_stats.append(f"{selector} total={count} visible={visible_count}")

    if not filled:
        for selector in contenteditable_selectors:
            locator = page.locator(selector)
            try:
                count = await locator.count()
            except Exception:
                continue

            visible_count = 0

            for index in range(count):
                target = locator.nth(index)
                try:
                    if not await target.is_visible():
                        continue
                    visible_count += 1
                    is_safe = await target.evaluate(
                        """
                        el => {
                            const inEditor = el.closest('.cm-editor') !== null
                                || el.classList.contains('cm-content')
                                || el.classList.contains('cm-line');
                            const inCommentUi = el.closest('[role="dialog"], .review-panel, [data-testid*="comment"]') !== null;
                            return !inEditor && inCommentUi;
                        }
                        """
                    )
                    if not is_safe:
                        continue
                    await target.click()
                    await target.evaluate(
                        """
                        (el, value) => {
                            el.focus();
                            el.textContent = value;
                            el.dispatchEvent(new InputEvent('input', { bubbles: true, data: value, inputType: 'insertText' }));
                            el.dispatchEvent(new Event('change', { bubbles: true }));
                        }
                        """,
                        comment_text,
                    )
                    filled = True
                    break
                except Exception:
                    continue

            if filled:
                break
            if count:
                selector_stats.append(f"{selector} total={count} visible={visible_count}")

    if not filled:
        if selector_stats:
            print("[editor] comment textarea not found; selectors:")
            for stat in selector_stats:
                print(f"[editor]   {stat}")
        else:
            print("[editor] comment textarea not found; no selectors matched")
        return False

    submit_selectors = [
        "button[type='submit']",
        ".review-panel-add-comment-buttons button.btn-primary",
        ".review-panel button.btn-primary",
        "div[role='dialog'] button.btn-primary",
        "button:has-text('Comment'):visible",
        "button:has-text('Post'):visible",
        "button:has-text('Add comment'):visible",
        "[data-testid*='comment-submit']",
    ]

    if await _click_first_visible(page, submit_selectors):
        await page.wait_for_timeout(700)
        return await _wait_for_composer_to_close(page)

    for shortcut in ["Meta+Enter", "Control+Enter"]:
        try:
            await page.keyboard.press(shortcut)
            await page.wait_for_timeout(500)
            return await _wait_for_composer_to_close(page)
        except Exception:
            continue

    print("[editor] submit failed: no submit button and shortcuts did not close composer")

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
        for token in re.findall(r"[A-Za-z][A-Za-z0-9_-]+", finding.comment_body)
        if len(token) > 4
    ]
    if not tokens:
        return []
    return [" ".join(tokens[:6]), " ".join(tokens[:3])]


async def _wait_for_editor_ready(page: Page, timeout_ms: int = 30000) -> bool:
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
        return True
    except Exception:
        return False


async def _insert_finding_comment(page: Page, latex_text: str, finding: ReviewFinding) -> None:
    editor_ready = await _wait_for_editor_ready(page, timeout_ms=30_000)
    if not editor_ready:
        print("⚠️ Editor did not become ready in time; skipping comment insertion.")
        return

    editor = page.locator(".cm-content").first
    if await editor.count() == 0:
        editor = page.locator(".CodeMirror").first
    await editor.click()

    comment_text = _comment_text_for_finding(finding)
    resolved_line = _resolve_best_source_line(latex_text, finding)
    search_terms = _build_search_candidates(resolved_line or "", finding)

    print(f"   Type: {finding.comment_type}")
    print(f"   Target: {finding.target_text or '[none]'}")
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

    fallback_anchor = finding.target_text or resolved_line or finding.comment_body[:60]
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

    print(f"⚠️ Could not place source comment for: {finding.comment_body[:80]}")
    print(f"   Target: {finding.target_text or '[none]'}")
    print("   Tried targeted and broad fallbacks, but submission failed.")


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
    prefixes = ["[REFERENCE]", "[LOGIC]", "[GRAMMAR]", "[STRUCTURE]", "[CRITICAL]", "[MAJOR]", "[MINOR]", "[SUGGESTION]"]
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
