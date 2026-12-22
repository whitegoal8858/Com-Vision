import subprocess
import time
from typing import Any, Dict, List, Optional
from config.settings import settings
from app.logging.logger import logger
from app.actions.desktop import desktop
from app.actions.keyboard import keyboard

# Attempt optional Playwright import
try:
    from playwright.sync_api import sync_playwright, Browser, Page
    HAS_PLAYWRIGHT = True
except ImportError:
    HAS_PLAYWRIGHT = False


class BrowserController:
    """Hybrid browser controller: uses Playwright when available, with visible desktop fallback."""

    def __init__(self):
        self.config = settings.browser
        self.playwright = None
        self.browser: Optional[Any] = None
        self.page: Optional[Any] = None
        self.is_active: bool = False

    def start_browser(self, headless: bool = False) -> bool:
        """Start or attach to a browser session."""
        if not HAS_PLAYWRIGHT:
            logger.info("Playwright not installed; using desktop browser integration.")
            desktop.open_application("chrome")
            self.is_active = True
            return True

        if self.page and not self.page.is_closed():
            return True

        try:
            self.playwright = sync_playwright().start()
            # Launch visible browser so the user can watch live
            self.browser = self.playwright.chromium.launch(
                headless=headless or self.config.headless,
                args=["--start-maximized"],
            )
            context = self.browser.new_context(no_viewport=True)
            self.page = context.new_page()
            self.is_active = True
            logger.log("BROWSER_STARTED", {"mode": "playwright", "headless": headless})
            return True
        except Exception as e:
            logger.warning(f"Failed to launch Playwright browser: {e}. Falling back to desktop Chrome.")
            desktop.open_application("chrome")
            self.is_active = True
            return True

    def navigate(self, url: str) -> bool:
        """Navigate to URL."""
        if not url.startswith("http://") and not url.startswith("https://"):
            url = "https://" + url

        if HAS_PLAYWRIGHT and self.page and not self.page.is_closed():
            try:
                self.page.goto(url, timeout=self.config.timeout_ms)
                logger.log("BROWSER_NAVIGATED", {"url": url})
                return True
            except Exception as e:
                logger.warning(f"Playwright navigation failed: {e}")

        # Check if Chrome multi-profile selection dialog is active
        desktop.handle_chrome_profile_picker(timeout=0.3)

        # 1. Check if active window is already a browser
        active_title = desktop.get_active_window_title().lower()
        is_active_browser = (
            any(b in active_title for b in ["chrome", "edge", "brave", "firefox"])
            or any(k in active_title for k in ["currency", "accounts", "shree shubh", "office accounts"])
        ) and "ai computer" not in active_title and "live control" not in active_title

        # 2. Search all open windows for existing browser or ERP portal
        windows = desktop.list_windows()
        eligible_browsers = [
            w for w in windows
            if (
                any(b in w.get("title", "").lower() for b in ["chrome", "edge", "brave", "firefox"])
                or any(k in w.get("title", "").lower() for k in ["currency", "accounts", "shree shubh", "office accounts"])
            )
            and "live control" not in w.get("title", "").lower()
            and "ai computer" not in w.get("title", "").lower()
        ]

        # Prioritize already active browser or window matching the target URL
        target_keyword = "currency" if "currency" in url.lower() else ("accounts" if "accounts" in url.lower() else "")
        matched_window = None
        if target_keyword:
            for w in eligible_browsers:
                if target_keyword in w.get("title", "").lower():
                    matched_window = w
                    break

        target_title = None
        if is_active_browser:
            target_title = desktop.get_active_window_title()
        elif matched_window:
            target_title = matched_window["title"]
        elif eligible_browsers:
            target_title = eligible_browsers[0]["title"]

        if not target_title:
            # No open browser window found anywhere; launch new Chrome
            profile = getattr(settings.browser, "profile_directory", "Default") or "Default"
            chrome_exe = desktop.find_chrome_executable()
            if chrome_exe:
                subprocess.Popen([chrome_exe, f"--profile-directory={profile}", "--start-maximized", "--new-window", url])
            else:
                subprocess.Popen(f'cmd /c start chrome --profile-directory="{profile}" --start-maximized --new-window "{url}"', shell=True)
            desktop.wait_for_window("Chrome", timeout=2.0, poll_interval=0.04)
            desktop.handle_chrome_profile_picker(timeout=0.5)
            desktop.maximize_window("Google Chrome")
            logger.log("BROWSER_NAVIGATED_NEW_WINDOW", {"url": url})
            return True

        # Existing browser found: reuse it instantly!
        desktop.focus_window(target_title)
        desktop.maximize_window(target_title)
        time.sleep(0.04)

        # If current window title already matches target page, avoid unnecessary reload
        if target_keyword and target_keyword in target_title.lower():
            logger.info(f"Target page '{target_keyword}' already visible in current browser window '{target_title}'; keeping active session.")
            return True

        # Navigate via address bar in current browser
        keyboard.hotkey("ctrl", "l")
        time.sleep(0.03)
        keyboard.type_text(url, human_like=False)
        keyboard.press_key("enter")
        logger.log("BROWSER_NAVIGATED_CURRENT_WINDOW", {"url": url, "window": target_title})
        time.sleep(0.15)
        return True

    def click_semantic(self, text: Optional[str] = None, role: Optional[str] = None, selector: Optional[str] = None) -> bool:
        """Click browser element using semantic role/text/selector."""
        if HAS_PLAYWRIGHT and self.page and not self.page.is_closed():
            try:
                if role and text:
                    self.page.get_by_role(role, name=text).click(timeout=3000)
                    return True
                elif text:
                    self.page.get_by_text(text).first.click(timeout=3000)
                    return True
                elif selector:
                    self.page.locator(selector).first.click(timeout=3000)
                    return True
            except Exception as e:
                logger.warning(f"Playwright semantic click failed: {e}")
        return False

    def type_semantic(self, selector_or_placeholder: str, text: str) -> bool:
        """Type into browser element by placeholder or selector."""
        if HAS_PLAYWRIGHT and self.page and not self.page.is_closed():
            try:
                self.page.get_by_placeholder(selector_or_placeholder).fill(text, timeout=3000)
                return True
            except Exception:
                try:
                    self.page.locator(selector_or_placeholder).fill(text, timeout=3000)
                    return True
                except Exception:
                    pass
        return False

    def get_accessibility_snapshot(self) -> Optional[Dict[str, Any]]:
        """Get accessibility tree from active page."""
        if HAS_PLAYWRIGHT and self.page and not self.page.is_closed():
            try:
                return self.page.accessibility.snapshot()
            except Exception as e:
                logger.warning(f"Accessibility snapshot error: {e}")
        return None

    def close(self):
        """Close browser instance."""
        try:
            if self.browser:
                self.browser.close()
            if self.playwright:
                self.playwright.stop()
        except Exception:
            pass
        self.is_active = False


# Global browser controller instance
browser = BrowserController()
