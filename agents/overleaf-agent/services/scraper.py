import json
import os
import re
from playwright.async_api import async_playwright, Page, BrowserContext
from core.config import settings

# Persistent data directory: /app/data in Docker, <agent-root>/data locally
_DATA_DIR = os.environ.get(
    "AGENT_DATA_DIR",
    os.path.join(os.path.dirname(__file__), "..", "data"),
)
os.makedirs(_DATA_DIR, exist_ok=True)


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

    # Check if login was successful by looking for common logged-in elements
    # or checking if we're not still on the login page
    await page.wait_for_timeout(5000)  # Give more time for any redirects
    print(f"DEBUG: Final login URL after wait: {page.url}")

    # Check for login success indicators
    if "login" in page.url.lower():
        # Still on login page - check for CAPTCHA or error messages
        print("DEBUG: Still on login page, checking for CAPTCHA or errors...")

        # Check for CAPTCHA first
        captcha_selectors = [
            '[class*="captcha"]', '[id*="captcha"]',
            'iframe[src*="captcha"]', 'iframe[src*="recaptcha"]',
            '.g-recaptcha', '[data-sitekey]'
        ]

        for selector in captcha_selectors:
            captcha_element = await page.query_selector(selector)
            if captcha_element:
                print("🤖 CAPTCHA detected!")
                raise ValueError("CAPTCHA challenge detected. Manual intervention required. Please login manually and save session.")

        # Take a screenshot for debugging
        await page.screenshot(path=os.path.join(_DATA_DIR, "debug_login_failed.png"))
        print("DEBUG: Screenshot saved as debug_login_failed.png")

        # Check for various error message selectors
        error_selectors = [
            '.alert-danger', '.error-message', '.invalid-feedback',
            '.text-danger', '.error', '[class*="error"]'
        ]

        for selector in error_selectors:
            error_elements = await page.locator(selector).count()
            if error_elements > 0:
                try:
                    error_text = await page.locator(selector).first.inner_text()
                    if error_text.strip():
                        print(f"DEBUG: Found error with selector {selector}: {error_text}")
                        raise ValueError(f"Login failed with error: {error_text}")
                except Exception:
                    continue

        # Check if there are any visible input validation messages
        page_content = await page.content()
        if "incorrect" in page_content.lower() or "invalid" in page_content.lower():
            print("DEBUG: Page content suggests authentication failed")
            raise ValueError("Login failed - page content suggests invalid credentials")

        raise ValueError("Login failed - still on login page but no specific error found")


def parse_file_order(root_text: str) -> list[str]:
    pattern = re.compile(r"\\(?:input|include)\{([^}]+)\}")
    ordered: list[str] = []
    for match in pattern.finditer(root_text or ""):
        raw = match.group(1).strip()
        if not raw:
            continue
        file_name = raw if raw.endswith(".tex") else f"{raw}.tex"
        if file_name not in ordered:
            ordered.append(file_name)
    return ordered


async def _ensure_file_tree_open(page: Page) -> None:
    tree_markers = [
        '[role="tree"]',
        '.file-tree',
        '[data-testid*="file-tree"]',
    ]

    for selector in tree_markers:
        locator = page.locator(selector)
        try:
            if await locator.count() > 0 and await locator.first.is_visible():
                return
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
                await page.wait_for_timeout(300)
                break
        except Exception:
            continue


async def _wait_for_editor_swap(page: Page, previous_text: str | None = None) -> str:
    selector = ".cm-content, .CodeMirror-code, textarea"
    await page.wait_for_selector(selector, timeout=30000)

    stable_text = ""
    stable_rounds = 0
    for _ in range(12):
        cm_locator = page.locator(".cm-content")
        if await cm_locator.count() > 0:
            current_text = await cm_locator.first.inner_text()
        else:
            cm5_locator = page.locator(".CodeMirror-code")
            if await cm5_locator.count() > 0:
                current_text = await cm5_locator.first.inner_text()
            else:
                textarea_locator = page.locator("textarea")
                current_text = await textarea_locator.first.input_value() if await textarea_locator.count() > 0 else ""

        if current_text and current_text == stable_text and current_text != (previous_text or ""):
            stable_rounds += 1
            if stable_rounds >= 2:
                return current_text
        else:
            stable_rounds = 0
            stable_text = current_text

        await page.wait_for_timeout(250)

    return stable_text


async def extract_project_files(page: Page) -> dict[str, str]:
    await _ensure_file_tree_open(page)

    file_nodes = await page.evaluate(
        """
        () => {
            const selectors = [
                '[role="treeitem"]',
                '.file-tree [data-path]',
                '.file-tree-item',
                '[data-testid*="file-tree"] [data-path]'
            ];
            const nodes = [];
            for (const selector of selectors) {
                for (const el of document.querySelectorAll(selector)) {
                    const label = (el.getAttribute('data-path') || el.textContent || '').trim();
                    if (!label) continue;
                    const lower = label.toLowerCase();
                    if (!lower.endsWith('.tex') && !lower.endsWith('.bib')) continue;
                    if (label.includes('__latexindent_temp.tex')) continue;
                    if (label.endsWith('~')) continue;
                    if (label.toLowerCase().includes('backup')) continue;
                    if (!nodes.includes(label)) nodes.push(label);
                }
            }
            return nodes;
        }
        """
    )

    file_map: dict[str, str] = {}
    previous_text: str | None = None

    for file_name in file_nodes or []:
        clicked = False
        candidate_selectors = [
            f'[data-path="{file_name}"]',
            f'[role="treeitem"]:has-text("{file_name}")',
            f'text={file_name}',
        ]

        for selector in candidate_selectors:
            locator = page.locator(selector)
            try:
                if await locator.count() > 0:
                    await locator.first.click()
                    clicked = True
                    await page.wait_for_timeout(250)
                    break
            except Exception:
                continue

        if not clicked:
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
    browser = await playwright.chromium.launch(
        headless=True,
        args=[
            '--disable-blink-features=AutomationControlled',
            '--disable-dev-shm-usage',
            '--no-sandbox',
        ]
    )

    # Try to use saved session if available
    session_file = os.path.join(_DATA_DIR, "overleaf_session.json")
    try:
        with open(session_file, 'r') as f:
            session_state = json.load(f)
        print("DEBUG: Using saved session state")
        context: BrowserContext = await browser.new_context(storage_state=session_state)
    except FileNotFoundError:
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

    # Check if we got redirected to login page
    current_url = page.url
    print(f"DEBUG: Current URL after navigation: {current_url}")

    if "login" in current_url.lower() or "restricted" in current_url.lower():
        print("DEBUG: Authentication required...")

        # If we have credentials, try to login
        if settings.overleaf_email and settings.overleaf_password:
            await _login_to_overleaf(page)

            # Save session state after successful login
            try:
                state = await context.storage_state()
                with open(session_file, 'w') as f:
                    json.dump(state, f, indent=2)
                print("DEBUG: Session state saved for future use")
            except Exception as e:
                print(f"DEBUG: Could not save session: {e}")

            await page.goto(url, wait_until="domcontentloaded", timeout=60000)
            print(f"DEBUG: Final URL after authentication: {page.url}")
        else:
            raise ValueError("Authentication required but no credentials provided")

        # Check if we're still on a login or restricted page
        if "login" in page.url.lower() or "restricted" in page.url.lower():
            print("DEBUG: Still on login/restricted page - authentication may have failed")
            raise ValueError(f"Authentication failed - still on login/restricted page: {page.url}")

    selector = ".cm-content, .CodeMirror-code, textarea"
    print(f"DEBUG: Looking for editor selectors: {selector}")
    await page.wait_for_selector(selector, timeout=30000)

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