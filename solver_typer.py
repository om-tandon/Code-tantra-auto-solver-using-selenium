#!/usr/bin/env python3
"""AutoSolver Typer.

Reads a coding problem from the page open in Chrome (Selenium), asks Google
Gemini for a solution, and types the answer into the code editor (pynput).

Usage:
    python solver_typer.py [START_URL] [options]

Press HOME to solve and type, END to stop, F10 to quit.
See README.md for setup instructions.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import threading
import time
from dataclasses import dataclass

from google import genai
from google.genai import types
from pynput import keyboard
from selenium import webdriver
from selenium.common.exceptions import WebDriverException
from selenium.webdriver.common.by import By

__version__ = "1.0.0"

# --------------------------------------------------------------------------
# Hotkeys
# --------------------------------------------------------------------------
START_KEY = keyboard.Key.home  # read the page, solve, type
STOP_KEY = keyboard.Key.end    # stop typing
QUIT_KEY = keyboard.Key.f10    # quit the program

# --------------------------------------------------------------------------
# Constants
# --------------------------------------------------------------------------
API_KEY_ENV = "GEMINI_API_KEY"
MAX_FRAME_DEPTH = 3  # how many levels of nested iframes to read

SYSTEM_PROMPT = """You are an expert programmer. The user message contains the text of a web page that shows a coding problem. Find the problem and write a complete, correct, efficient solution.

Rules:
- Write the solution in {language}.
- If the page shows starter code or a required function or class signature, keep it exactly and fill it in. Otherwise read input from stdin and print to stdout in the format the problem specifies.
- Output ONLY the code. No explanations and no markdown fences.
- Do not write comments or docstrings.
- Use 4-space indentation.
- Keep every statement on a single line. Never split brackets, parentheses or strings across several lines, because the code is typed into an editor that auto-closes brackets.
- If the page does not contain a coding problem, reply with exactly: NO_PROBLEM_FOUND"""

NO_PROBLEM = "NO_PROBLEM_FOUND"

# Tried in order when looking for the code editor on the page
EDITOR_SELECTORS = (
    ".monaco-editor textarea",  # Monaco (LeetCode, VS Code for the web, ...)
    ".cm-content",              # CodeMirror 6
    ".CodeMirror textarea",     # CodeMirror 5
    ".ace_text-input",          # Ace (HackerRank, Codeforces, ...)
    "textarea",                 # last resort
)


@dataclass
class Config:
    """Runtime settings. Most of these can be changed from the command line."""

    model: str = "gemini-3.5-flash-lite"
    language: str = "Python 3"
    problem_selector: str = ""    # CSS selector for the problem text (blank = whole page)
    editor_selector: str = ""     # CSS selector for the code editor (blank = try common ones)
    clear_editor_first: bool = True    # Ctrl+A, Delete before typing
    require_browser_focus: bool = True  # only type if Chrome is the active window
    esc_before_enter: bool = True       # closes autocomplete popups so Enter isn't swallowed
    click_delay: float = 2.0     # seconds to wait before typing (time to click the editor)
    type_delay: float = 0.0      # seconds between characters (0 = as fast as possible)
    newline_delay: float = 0.02  # pause after each Enter so the editor can auto-indent
    tab_size: int = 4            # width of a tab character, used to measure indentation
    max_page_chars: int = 30_000  # how much page text is sent to the model
    profile_dir: str = os.path.join(os.path.expanduser("~"), "autotyper_chrome_profile")


# --------------------------------------------------------------------------
# Pure helpers (no browser or keyboard involved)
# --------------------------------------------------------------------------
def clean_code(raw: str) -> str:
    """Strip markdown fences in case the model added them anyway."""
    code = raw.strip()
    code = re.sub(r"^```[^\n]*\n", "", code)
    code = re.sub(r"\n?```\s*$", "", code)
    return code.strip("\n").rstrip()


def indent_width(line: str, tab_size: int) -> int:
    """Width of a line's leading whitespace, in columns."""
    body = line.lstrip(" \t")
    return len(line[: len(line) - len(body)].expandtabs(tab_size))


def detect_indent_unit(lines: list[str], tab_size: int) -> int:
    """Guess how many columns make up one indent level."""
    unit = None
    prev = None
    for line in lines:
        if not line.strip():
            continue
        if prev is not None and prev.rstrip().endswith(":"):
            step = indent_width(line, tab_size) - indent_width(prev, tab_size)
            if step > 0:
                unit = step if unit is None else min(unit, step)
        prev = line
    return unit or tab_size


# --------------------------------------------------------------------------
# Gemini
# --------------------------------------------------------------------------
class Solver:
    """Turns the text of a problem page into solution code."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.client = genai.Client()  # reads GEMINI_API_KEY from the environment

    def solve(self, page_text: str) -> str:
        response = self.client.models.generate_content(
            model=self.config.model,
            contents=f"Page text:\n\n{page_text}",
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT.format(language=self.config.language),
            ),
        )
        return clean_code(response.text or "")


# --------------------------------------------------------------------------
# Chrome (Selenium)
# --------------------------------------------------------------------------
class Browser:
    """Thin wrapper around a Selenium-controlled Chrome window."""

    def __init__(self, config: Config) -> None:
        self.config = config
        options = webdriver.ChromeOptions()
        # A dedicated profile keeps your logins between runs
        options.add_argument(f"--user-data-dir={config.profile_dir}")
        self.driver = webdriver.Chrome(options=options)

    def open(self, url: str) -> None:
        self.driver.get(url if url.startswith("http") else "https://" + url)

    def read_page(self) -> str:
        """Visible text of the newest tab, iframes included."""
        driver = self.driver
        # Use the most recently opened tab (problems often open in a new one)
        driver.switch_to.window(driver.window_handles[-1])
        driver.switch_to.default_content()
        text = self._frame_text()
        driver.switch_to.default_content()
        return text[: self.config.max_page_chars]

    def _frame_text(self, depth: int = 0) -> str:
        driver = self.driver
        if self.config.problem_selector:
            found = driver.find_elements(By.CSS_SELECTOR, self.config.problem_selector)
            parts = [element.text for element in found]
        else:
            parts = [driver.find_element(By.TAG_NAME, "body").text]

        if depth < MAX_FRAME_DEPTH:
            for frame in driver.find_elements(By.CSS_SELECTOR, "iframe, frame"):
                try:
                    driver.switch_to.frame(frame)
                    parts.append(self._frame_text(depth + 1))
                except WebDriverException:
                    pass
                finally:
                    try:
                        driver.switch_to.parent_frame()
                    except WebDriverException:
                        pass

        return "\n".join(part for part in parts if part and part.strip())

    def focus_editor(self) -> bool:
        """Best effort: give the code editor keyboard focus (top-level page only)."""
        try:
            self.driver.switch_to.default_content()
            selectors = (
                [self.config.editor_selector]
                if self.config.editor_selector
                else EDITOR_SELECTORS
            )
            for selector in selectors:
                found = self.driver.find_elements(By.CSS_SELECTOR, selector)
                if found:
                    self.driver.execute_script("arguments[0].focus();", found[0])
                    return True
        except WebDriverException:
            pass
        return False

    def has_focus(self) -> bool:
        """True if Chrome is the active window."""
        try:
            self.driver.switch_to.default_content()
            return bool(self.driver.execute_script("return document.hasFocus();"))
        except WebDriverException:
            return False

    def quit(self) -> None:
        try:
            self.driver.quit()
        except WebDriverException:
            pass


# --------------------------------------------------------------------------
# Keyboard typing (pynput)
# --------------------------------------------------------------------------
class Typer:
    """Types code into whatever has keyboard focus, handling auto-indent."""

    def __init__(self, config: Config, stop_flag: threading.Event) -> None:
        self.config = config
        self.stop_flag = stop_flag
        self.keys = keyboard.Controller()

    def type_code(self, code: str) -> None:
        cfg = self.config
        lines = code.split("\n")
        unit = detect_indent_unit(lines, cfg.tab_size)

        if cfg.clear_editor_first:
            with self.keys.pressed(keyboard.Key.ctrl):
                self.keys.tap("a")
            self.keys.tap(keyboard.Key.delete)

        for i, line in enumerate(lines):
            body = line.lstrip(" \t")

            if i > 0:
                if self._stopped():
                    return
                self._new_line()
                levels = indent_width(line, cfg.tab_size) // unit
                if body and levels:
                    self._indent(levels)

            for char in body:
                if self._stopped():
                    return
                self.keys.type(char)
                self._pause()

        print("Done.")

    def _stopped(self) -> bool:
        if self.stop_flag.is_set():
            print("Stopped.")
            return True
        return False

    def _pause(self) -> None:
        if self.config.type_delay > 0:
            time.sleep(self.config.type_delay)

    def _new_line(self) -> None:
        """Press Enter, then select whatever indentation the editor auto-added."""
        if self.config.esc_before_enter:
            self.keys.tap(keyboard.Key.esc)
        self.keys.tap(keyboard.Key.enter)
        time.sleep(self.config.newline_delay)  # let the editor finish auto-indenting
        with self.keys.pressed(keyboard.Key.shift):
            self.keys.tap(keyboard.Key.home)

    def _indent(self, levels: int) -> None:
        """Wipe the selected auto-indent, then press Tab once per indent level.

        The editor inserts its own indentation (tabs or spaces, as configured).
        """
        self.keys.type(" ")                    # replaces the selected auto-indent
        self.keys.tap(keyboard.Key.backspace)  # remove that space again
        for _ in range(levels):
            self.keys.tap(keyboard.Key.tab)
            self._pause()


# --------------------------------------------------------------------------
# Application
# --------------------------------------------------------------------------
class App:
    """Wires the browser, the model and the typer to the hotkeys."""

    def __init__(self, config: Config, solver: Solver, browser: Browser) -> None:
        self.config = config
        self.solver = solver
        self.browser = browser
        self.stop_flag = threading.Event()
        self.busy = threading.Event()
        self.typer = Typer(config, self.stop_flag)

    def run_once(self) -> None:
        """Read the page, get a solution, type it. Runs in a worker thread."""
        try:
            print("\nReading the page...")
            page = self.browser.read_page()
            if len(page.strip()) < 20:
                print("The page has almost no text. Is the problem open in Chrome?")
                return

            print(f"Asking {self.config.model} ({len(page)} characters of page text)...")
            code = self.solver.solve(page)
            if not code:
                print("The model returned no text. Try again.")
                return
            if code.strip() == NO_PROBLEM:
                print("No coding problem found on this page.")
                return

            print("\n----- solution -----")
            print(code)
            print("--------------------\n")

            focused = self.browser.focus_editor()
            note = "" if focused else " Click into the code editor now."
            print(f"Typing in {self.config.click_delay} second(s).{note}")
            if self.stop_flag.wait(self.config.click_delay):  # END cancels the countdown
                print("Stopped.")
                return

            if self.config.require_browser_focus and not self.browser.has_focus():
                print("Chrome isn't the active window, so nothing was typed. "
                      f"Click the editor and press {START_KEY.name.upper()} again.")
                return

            self.typer.type_code(code)
        except Exception as error:  # keep the hotkey loop alive whatever goes wrong
            print(f"Error: {error}")
            if "429" in str(error) or "RESOURCE_EXHAUSTED" in str(error):
                print("You hit the free-tier rate limit. Wait a minute (or until "
                      "tomorrow if it's the daily cap), or try another model with "
                      "--model, then press HOME again.")
        finally:
            self.busy.clear()

    def start(self) -> None:
        if self.busy.is_set():
            return  # already running (this also ignores the Home key we send ourselves)
        self.busy.set()
        self.stop_flag.clear()
        # Run in a thread so the key listener stays responsive
        threading.Thread(target=self.run_once, daemon=True).start()

    def on_press(self, key) -> None:
        if key == START_KEY:
            self.start()
        elif key == STOP_KEY:
            self.stop_flag.set()
        elif key == QUIT_KEY:
            print("\nBye.")
            self.browser.quit()
            os._exit(0)  # also exits while the terminal is waiting for input

    def listen(self) -> None:
        """Block until the user quits (F10 or Ctrl+C)."""
        listener = keyboard.Listener(on_press=self.on_press)
        listener.start()
        try:
            while True:
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
        finally:
            self.browser.quit()


# --------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------
def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    defaults = Config()
    parser = argparse.ArgumentParser(
        description="Read a coding problem in Chrome, solve it with Gemini, and type the answer.",
        epilog=f"Hotkeys: {START_KEY.name.upper()} = solve and type, "
               f"{STOP_KEY.name.upper()} = stop, {QUIT_KEY.name.upper()} = quit.",
    )
    parser.add_argument("url", nargs="?", help="page to open at startup (optional)")
    parser.add_argument("--model", default=defaults.model,
                        help=f"Gemini model ID (default: {defaults.model})")
    parser.add_argument("--language", default=defaults.language,
                        help=f"language of the solution (default: {defaults.language})")
    parser.add_argument("--problem-selector", default="",
                        help="CSS selector for the problem text (default: whole page)")
    parser.add_argument("--editor-selector", default="",
                        help="CSS selector for the code editor (default: try common editors)")
    parser.add_argument("--type-delay", type=float, default=defaults.type_delay,
                        help="seconds between characters; raise it if characters get dropped "
                             f"(default: {defaults.type_delay})")
    parser.add_argument("--no-clear", action="store_true",
                        help="don't clear the editor (Ctrl+A, Delete) before typing")
    parser.add_argument("--no-focus-check", action="store_true",
                        help="type even if Chrome isn't the active window")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    if not os.environ.get(API_KEY_ENV):
        print(f"The {API_KEY_ENV} environment variable isn't set. In PowerShell:")
        print(f'  $env:{API_KEY_ENV}="your-key"')
        print("See the README for how to get a free key.")
        return 1

    config = Config(
        model=args.model,
        language=args.language,
        problem_selector=args.problem_selector,
        editor_selector=args.editor_selector,
        type_delay=args.type_delay,
        clear_editor_first=not args.no_clear,
        require_browser_focus=not args.no_focus_check,
    )

    solver = Solver(config)
    try:
        browser = Browser(config)
    except WebDriverException as error:
        print("Couldn't start Chrome:", str(error).splitlines()[0])
        print("Make sure Google Chrome is installed and up to date, and that no other")
        print("Chrome window is already using the profile folder:", config.profile_dir)
        return 1

    url = args.url or input("Start URL (press Enter to skip): ").strip()
    if url:
        browser.open(url)

    print(f"\nUsing model: {config.model}  |  language: {config.language}")
    print("Log in and open a problem in Chrome, then press HOME.")
    print("(END stops typing, F10 quits.)\n")

    App(config, solver, browser).listen()
    return 0


if __name__ == "__main__":
    sys.exit(main())
