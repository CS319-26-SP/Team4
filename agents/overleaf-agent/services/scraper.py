import os
import re
import httpx
from playwright.async_api import async_playwright, Page, BrowserContext
from core.config import settings
from services.session_store import (
    delete_overleaf_session,
    load_overleaf_session,
    load_overleaf_session_record,
    save_overleaf_session,
    session_age_seconds,
    touch_overleaf_session,
)

_SESSION_MAX_AGE = 3 * 86400  # 3 days


async def _ensure_session_fresh(session_file: str | None = None) -> None:
    """Validate the DB-backed session periodically; delete it if expired so scraping re-logs in."""
    record = await load_overleaf_session_record()
    if not record:
        return
    age = session_age_seconds(record["updated_at"])
    if age < _SESSION_MAX_AGE:
        return
    print(f"[scraper] session is {age/3600:.1f}h old — validating...", flush=True)
    try:
        state = record["value"]
        cookies = {c["name"]: c["value"] for c in state.get("cookies", [])}
        async with httpx.AsyncClient(cookies=cookies, follow_redirects=False, timeout=10) as client:
            resp = await client.get("https://www.overleaf.com/project")
        location = resp.headers.get("location", "")
        if resp.status_code == 200 or (resp.status_code in (301, 302) and "login" not in location):
            await touch_overleaf_session()
            print("[scraper] session still valid, clock reset", flush=True)
        else:
            print("[scraper] session expired — will re-login", flush=True)
            await delete_overleaf_session()
    except Exception as e:
        print(f"[scraper] session check error ({e}) — will re-login", flush=True)
        await delete_overleaf_session()

# Persistent data directory: /app/data in Docker, <agent-root>/data locally
_DATA_DIR = os.environ.get(
    "AGENT_DATA_DIR",
    os.path.join(os.path.dirname(__file__), "..", "data"),
)
os.makedirs(_DATA_DIR, exist_ok=True)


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

        # Try multiple CSRF extraction patterns (Overleaf changes their HTML sometimes)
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
            # Last resort: check cookies for _csrf
            csrf_token = client.cookies.get("_csrf", "")

        if not csrf_token:
            raise ValueError("Could not extract CSRF token from Overleaf login page")
        print(f"DEBUG: Got CSRF token: {csrf_token[:10]}...")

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
        print(f"DEBUG: HTTP login status={login_resp.status_code} url={login_resp.url}")
        if login_resp.status_code >= 400:
            # Extract error from response body
            err_match = re.search(r'"message"\s*:\s*"([^"]+)"', login_resp.text)
            err_msg = err_match.group(1) if err_match else login_resp.text[:200]
            raise ValueError(f"HTTP login returned {login_resp.status_code}: {err_msg}")

        if "login" in str(login_resp.url).lower():
            raise ValueError("HTTP login failed — redirected back to login page. Check credentials or CAPTCHA.")

        # Convert httpx cookies to Playwright format
        playwright_cookies = []
        for cookie in client.cookies.jar:
            playwright_cookies.append({
                "name": cookie.name,
                "value": cookie.value,
                "domain": cookie.domain or ".overleaf.com",
                "path": cookie.path or "/",
                "httpOnly": False,
                "secure": True,
                "sameSite": "Lax",
            })
        print(f"DEBUG: Captured {len(playwright_cookies)} cookies from HTTP login")
        return playwright_cookies


async def _login_to_overleaf(page: Page) -> None:
    """Login to Overleaf using credentials from settings."""
    if not settings.overleaf_email or not settings.overleaf_password:
        raise ValueError("OVERLEAF_EMAIL and OVERLEAF_PASSWORD must be set in .env file")

    print(f"DEBUG: Attempting to login with email: {settings.overleaf_email}")

    # Navigate to login page
    await page.goto("https://www.overleaf.com/login", wait_until="domcontentloaded", timeout=30000)

    # Fill in email - use more specific selector to avoid contact form
    email_input = page.locator('#email, input[name="email"]:not([id*="contact"])')
    await email_input.wait_for(timeout=10000)
    await email_input.first.fill(settings.overleaf_email)
    print("DEBUG: Email filled")

    # Fill in password - use more specific selector
    password_input = page.locator('#password, input[name="password"]:not([id*="contact"])')
    await password_input.first.fill(settings.overleaf_password)
    print("DEBUG: Password filled")

    # Click login button - look for the actual login form button
    login_button = page.locator('form button[type="submit"], button:has-text("Login"):not([id*="contact"])')
    await login_button.first.click()
    print("DEBUG: Login button clicked")

    # Wait for navigation to complete (either to dashboard or original URL)
    await page.wait_for_load_state("domcontentloaded", timeout=30000)
    print(f"DEBUG: After login navigation, URL is: {page.url}")

    # Give more time for redirects; non-headless (Xvfb) needs a bit longer
    await page.wait_for_timeout(8000)
    print(f"DEBUG: Final login URL after wait: {page.url}")

    if "login" in page.url.lower():
        print("DEBUG: Still on login page, checking for errors...")

        # Only check for CAPTCHA when running headless — with Xvfb non-headless it won't appear
        is_headless = not bool(os.environ.get("DISPLAY"))
        if is_headless:
            captcha_selectors = [
                '[class*="captcha"]', '[id*="captcha"]',
                'iframe[src*="captcha"]', 'iframe[src*="recaptcha"]',
                '.g-recaptcha', '[data-sitekey]'
            ]
            for selector in captcha_selectors:
                captcha_element = await page.query_selector(selector)
                if captcha_element:
                    print("🤖 CAPTCHA detected!")
                    raise ValueError("CAPTCHA detected. Run with Xvfb (DISPLAY=:99) to bypass.")

        await page.screenshot(path=os.path.join(_DATA_DIR, "debug_login_failed.png"))
        print("DEBUG: Screenshot saved as debug_login_failed.png")

        for selector in ['.alert-danger', '.error-message', '.invalid-feedback', '.text-danger', '[class*="error"]']:
            error_elements = await page.locator(selector).count()
            if error_elements > 0:
                try:
                    error_text = await page.locator(selector).first.inner_text()
                    if error_text.strip():
                        raise ValueError(f"Login failed: {error_text}")
                except ValueError:
                    raise
                except Exception:
                    continue

        page_content = await page.content()
        if "incorrect" in page_content.lower() or "invalid" in page_content.lower():
            raise ValueError("Login failed — invalid credentials")

        raise ValueError("Login failed — still on login page, no specific error found")


def parse_file_order(root_text: str) -> list[str]:
    ordered: list[str] = []
    for m in re.finditer(r"\\(?:input|include)\{([^}]+)\}", root_text or ""):
        raw = m.group(1).strip()
        if raw:
            f = raw if raw.endswith(".tex") else f"{raw}.tex"
            if f not in ordered:
                ordered.append(f)
    for m in re.finditer(r"\\(?:sub)?import\{([^}]*)\}\{([^}]+)\}", root_text or ""):
        folder = m.group(1).strip().rstrip("/")
        file = m.group(2).strip()
        if not file.endswith(".tex"):
            file += ".tex"
        path = f"{folder}/{file}" if folder else file
        if path not in ordered:
            ordered.append(path)
    return ordered


async def _ensure_file_tree_open(page: Page) -> bool:
    tree_markers = [
        '[data-testid="file-tree-list"]',
        '[data-entity-id]',
        '[role="tree"]',
        '.file-tree',
        '[data-testid*="file-tree"]',
    ]

    for selector in tree_markers:
        locator = page.locator(selector)
        try:
            if await locator.count() > 0 and await locator.first.is_visible():
                # Container found — wait for React to populate tree items
                try:
                    await page.wait_for_selector(
                        '[role="treeitem"], [data-entity-id]',
                        state="visible", timeout=8000,
                    )
                except Exception:
                    pass  # single-file project has no treeitem elements
                return True
        except Exception:
            continue

    toggle_selectors = [
        'button[aria-label*="file" i]',
        'button[title*="file" i]',
        '[data-testid*="file-tree-toggle" i]',
        'button:has-text("Files")',
        '[role="button"]:has-text("Files")',
    ]

    for selector in toggle_selectors:
        locator = page.locator(selector)
        try:
            if await locator.count() > 0 and await locator.first.is_visible():
                await locator.first.click()
                await page.wait_for_timeout(500)
                try:
                    await page.wait_for_selector(
                        '[role="treeitem"], [data-entity-id]',
                        state="visible", timeout=6000,
                    )
                except Exception:
                    pass
                return True
        except Exception:
            continue

    return False


async def _expand_all_folders(page: Page) -> None:
    """Expand all collapsed folders to surface nested files in multi-file projects."""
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
                continue
        await page.wait_for_timeout(300)


async def _read_full_editor_text(page: Page) -> str:
    """Read the complete document from CM6/CM5 view state — not DOM, so all lines included."""
    text = await page.evaluate(
        """
        () => {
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
            if (editor && editor.type === 'cm6') return editor.view.state.doc.toString();
            if (editor && editor.type === 'cm5') return editor.view.getValue();
            return null;
        }
        """
    )
    if text:
        return text

    # Fallback: DOM inner_text (only visible lines — kept as last resort)
    cm_locator = page.locator(".cm-content")
    if await cm_locator.count() > 0:
        return await cm_locator.first.inner_text()
    cm5_locator = page.locator(".CodeMirror-code")
    if await cm5_locator.count() > 0:
        return await cm5_locator.first.inner_text()
    textarea_locator = page.locator("textarea")
    if await textarea_locator.count() > 0:
        return await textarea_locator.first.input_value()
    return ""


async def _wait_for_editor_swap(page: Page, previous_text: str | None = None) -> str:
    selector = ".cm-content, .CodeMirror-code, textarea"
    await page.wait_for_selector(selector, state="attached", timeout=30000)

    stable_text = ""
    stable_rounds = 0
    for _ in range(20):
        current_text = await _read_full_editor_text(page)

        if current_text and current_text == stable_text and current_text != (previous_text or ""):
            stable_rounds += 1
            if stable_rounds >= 2:
                return current_text
        else:
            stable_rounds = 0
            stable_text = current_text

        await page.wait_for_timeout(300)

    return stable_text


async def extract_project_files(page: Page) -> dict[str, str]:
    tree_opened = await _ensure_file_tree_open(page)
    if tree_opened:
        await _expand_all_folders(page)
    else:
        print("[scraper] file tree not detected; attempting extraction anyway", flush=True)

    # Wait for tree items to be in the DOM before running JS
    try:
        await page.wait_for_selector(
            '[role="treeitem"], [data-entity-id]',
            state="attached", timeout=8000,
        )
    except Exception:
        pass

    file_nodes = await page.evaluate(
        """
        () => {
            const exts = ['.tex', '.bib'];
            const seen = new Set();
            const items = [];

            function addItem(name, entityId) {
                name = (name || '').trim();
                if (!name) return;
                const lower = name.toLowerCase();
                if (!exts.some(e => lower.endsWith(e))) return;
                if (name.includes('__latexindent_temp') || name.endsWith('~')) return;
                if (lower.includes('backup')) return;
                if (!seen.has(name)) { seen.add(name); items.push({ name, entityId: entityId || null }); }
            }

            // Strategy 0: Overleaf 2024+ — data-entity-id on treeitem, filename in child <button>
            for (const el of document.querySelectorAll('[role="treeitem"][data-entity-id]')) {
                const entityId = el.getAttribute('data-entity-id');
                const btn = el.querySelector('button');
                addItem(btn ? btn.textContent.trim() : el.textContent.trim(), entityId);
            }

            // Strategy 1: data-path attribute (classic Overleaf)
            for (const el of document.querySelectorAll('[data-path]'))
                addItem(el.getAttribute('data-path'), null);

            // Strategy 2: treeitem role — prefer aria-label or button text (no space filter)
            for (const el of document.querySelectorAll('[role="treeitem"]')) {
                const label = el.getAttribute('aria-label') || '';
                if (label) { addItem(label, null); continue; }
                const btn = el.querySelector('button');
                addItem(btn ? btn.textContent.trim() : el.textContent.trim(), null);
            }

            // Strategy 3: entity/doc/file-name class anywhere in page
            for (const el of document.querySelectorAll(
                '[class*="entity-name"], [class*="doc-name"], [class*="file-name"]'
            )) addItem(el.textContent.trim(), null);

            return items;
        }
        """
    )

    if not file_nodes:
        shot = os.path.join(_DATA_DIR, "debug_file_tree_empty.png")
        try:
            await page.screenshot(path=shot)
        except Exception:
            pass
        print(f"[scraper] no files detected in tree; screenshot saved to {shot}", flush=True)

    file_map: dict[str, str] = {}
    previous_text: str | None = None

    for node in file_nodes or []:
        file_name = node["name"] if isinstance(node, dict) else node
        entity_id = node.get("entityId") if isinstance(node, dict) else None

        clicked = False
        candidate_selectors: list[str] = []
        if entity_id:
            candidate_selectors.extend(
                [
                    f'[data-entity-id="{entity_id}"] button',
                    f'[data-entity-id="{entity_id}"]',
                ]
            )
        candidate_selectors += [
            f'[data-path="{file_name}"]',
            f'[role="treeitem"]:has-text("{file_name}") button',
            f'[role="treeitem"]:has-text("{file_name}")',
            f'.entity-name:text-is("{file_name}")',
            f'text="{file_name}"',
        ]

        for selector in candidate_selectors:
            locator = page.locator(selector)
            try:
                if await locator.count() > 0:
                    await locator.first.click()
                    clicked = True
                    await page.wait_for_timeout(300)
                    break
            except Exception:
                continue

        if not clicked:
            print(f"[scraper] could not click file: {file_name}", flush=True)
            continue

        text = await _wait_for_editor_swap(page, previous_text=previous_text)
        if text is not None:
            file_map[file_name] = text
            previous_text = text

    return file_map


def _pick_root_file(file_map: dict[str, str]) -> str:
    for candidate in file_map:
        if candidate.endswith("main.tex"):
            return candidate

    for file_name, text in file_map.items():
        if "\\documentclass" in text:
            return file_name

    return next(iter(file_map), "main.tex")


def order_project_files(file_map: dict[str, str]) -> list[tuple[str, str]]:
    if not file_map:
        return []

    # Deduplicate files with identical content (scraper sometimes picks up the same
    # file under different tree entries — e.g. "main.tex" and "main").
    seen_content: set[str] = set()
    deduped_map: dict[str, str] = {}
    for name, text in file_map.items():
        content_key = text.strip()
        if content_key not in seen_content:
            seen_content.add(content_key)
            deduped_map[name] = text
    file_map = deduped_map

    tex_files = {name: text for name, text in file_map.items() if name.lower().endswith(".tex")}
    non_tex_files = [name for name in file_map if not name.lower().endswith(".tex")]
    root_file = _pick_root_file(tex_files or file_map)
    root_text = (tex_files or file_map).get(root_file, "")
    referenced = parse_file_order(root_text)

    ordered_names: list[str] = [root_file]

    for ref in referenced:
        for candidate in tex_files:
            normalized = candidate.replace("./", "")
            normalized_no_ext = normalized[:-4] if normalized.endswith(".tex") else normalized
            if ref == normalized or ref == normalized_no_ext + ".tex" or ref.endswith("/" + normalized):
                if candidate not in ordered_names:
                    ordered_names.append(candidate)

    for file_name in tex_files:
        if file_name not in ordered_names:
            ordered_names.append(file_name)

    for file_name in non_tex_files:
        if file_name not in ordered_names:
            ordered_names.append(file_name)

    return [(name, file_map[name]) for name in ordered_names if name in file_map]


async def scrape_overleaf(url: str) -> tuple[list[tuple[str, str]], Page | None, BrowserContext | None]:
    """
    Scrape LaTeX content from Overleaf.

    Returns:
        tuple: (ordered_files, page, context) - Keep page and context alive for editing
    """
    playwright = await async_playwright().start()
    # Use non-headless when a virtual/real display is available (bypasses Overleaf CAPTCHA).
    # DISPLAY is set by Xvfb in Docker; unset in raw CI environments.
    use_headless = not bool(os.environ.get("DISPLAY"))
    print(f"DEBUG: launching Chromium headless={use_headless} (DISPLAY={os.environ.get('DISPLAY', 'unset')})")
    browser = await playwright.chromium.launch(
        headless=use_headless,
        args=[
            '--disable-blink-features=AutomationControlled',
            '--disable-dev-shm-usage',
            '--no-sandbox',
        ]
    )

    await _ensure_session_fresh()

    # Try to use saved session if available
    session_state = await load_overleaf_session()
    if session_state:
        print("DEBUG: Using saved session state")
        context: BrowserContext = await browser.new_context(storage_state=session_state)
    else:
        print("DEBUG: No saved session found, creating new context")
        context: BrowserContext = await browser.new_context(
            user_agent='Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        )

    page = await context.new_page()

    # Add anti-detection script
    await page.add_init_script("""
        Object.defineProperty(navigator, 'webdriver', {
            get: () => undefined,
        });
    """)

    print(f"DEBUG: Navigating to document: {url}")
    await page.goto(url, wait_until="domcontentloaded", timeout=60000)

    # Wait for any client-side/server-side redirects to settle before checking URL
    await page.wait_for_timeout(3000)
    current_url = page.url
    print(f"DEBUG: Current URL after navigation (+3s): {current_url}")

    if "login" in current_url.lower() or "restricted" in current_url.lower():
        if not (settings.overleaf_email and settings.overleaf_password):
            raise ValueError("Authentication required but no credentials provided in .env")

        print("DEBUG: Auth required — logging in via browser (Xvfb non-headless bypasses CAPTCHA)...")
        await delete_overleaf_session()

        await _login_to_overleaf(page)

        # Save session for subsequent requests
        try:
            state = await context.storage_state()
            await save_overleaf_session(state)
            print("DEBUG: Session saved after browser login")
        except Exception as e:
            print(f"DEBUG: Could not save session: {e}")

        await page.goto(url, wait_until="domcontentloaded", timeout=60000)
        await page.wait_for_timeout(3000)
        print(f"DEBUG: Final URL after browser login: {page.url}")

        if "login" in page.url.lower() or "restricted" in page.url.lower():
            raise ValueError(f"Authentication failed — still on login/restricted page: {page.url}")

    # Handle "OK, join project" confirmation page (first visit via share link)
    join_btn = page.locator('button:has-text("OK, join project"), a:has-text("OK, join project")')
    if await join_btn.count() > 0:
        print("DEBUG: clicking 'OK, join project'", flush=True)
        await join_btn.first.click()
        await page.wait_for_timeout(4000)
        print(f"DEBUG: URL after join: {page.url}", flush=True)

    selector = ".cm-content, .CodeMirror-code, textarea"
    print(f"DEBUG: URL before editor wait: {page.url}", flush=True)
    try:
        await page.wait_for_selector(selector, state="attached", timeout=30000)
    except Exception:
        shot = os.path.join(_DATA_DIR, "debug_editor_timeout.png")
        await page.screenshot(path=shot)
        raise ValueError(
            f"Editor did not load — page is at '{page.url}'. "
            f"Screenshot saved to {shot}. "
            "Session may be invalid — re-run setup-session-docker.sh."
        )

    file_map = await extract_project_files(page)
    if file_map:
        return order_project_files(file_map), page, context

    text = await _wait_for_editor_swap(page)
    if text is not None:
        return [("main.tex", text)], page, context

    raise ValueError("Could not extract LaTeX content from Overleaf page.")


async def cleanup_browser(page: Page | None, context: BrowserContext | None) -> None:
    """Clean up browser resources."""
    if page:
        await page.close()
    if context:
        await context.close()
