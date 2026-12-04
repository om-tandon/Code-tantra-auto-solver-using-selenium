
"""
Auto solver + typer (Selenium + Gemini + pynput).

How it works:
  1. The script opens Chrome. Log in and open the coding problem yourself.
  2. Paste text into this terminal at the prompt, then type END on its own line.
  3. Click the target and press Enter to type the pasted text.
  4. Press Backspace to stop typing.
  5. Press Right Ctrl to read the web page, ask Gemini for a solution, and type it.
  6. Press F10 to quit.

Setup:
  pip install selenium pynput
  Get a free API key in Google AI Studio (aistudio.google.com), then in PowerShell:
    $env:GEMINI_API_KEY="your-key" 
Run:
  python solver_typer.py
"""

import os
import re
import threading
import time
import json
import urllib.request
import urllib.error

from pynput import keyboard
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.common.exceptions import WebDriverException

# ---------------- Settings ----------------
START_KEY = keyboard.Key.enter  # type pasted text
STOP_KEY = keyboard.Key.backspace
SOLVE_KEY = keyboard.Key.ctrl_r # read the page, solve, type
QUIT_KEY = keyboard.Key.f10

MODELS = [
    "gemini-3.8-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite"
]

LANGUAGE = "Python 3"           # language the solution is written in

PROBLEM_SELECTOR = ""           # optional CSS selector for the problem text (blank = whole page)
EDITOR_SELECTOR = ""            # optional CSS selector for the code editor (blank = try common ones)
CLEAR_EDITOR_FIRST = True       # Ctrl+A, Delete before typing (replaces any starter code)
REQUIRE_BROWSER_FOCUS = True    # only type if Chrome is the active window

CLICK_DELAY = 2.0               # seconds to wait before typing (time to click the editor)
TYPE_DELAY = 0.005              # seconds between characters (0 = as fast as possible)
NEWLINE_DELAY = 0.02             # same pause used by autotyper.py
TAB_SIZE = 4                    # width of a tab character, used to measure indentation
MAX_PAGE_CHARS = 30000          # how much page text is sent to Gemini

PROFILE_DIR = os.path.join(os.path.expanduser("~"), "autotyper_chrome_profile")
# ------------------------------------------

SYSTEM_PROMPT = """You are an expert programmer. The user message contains the text of a web page that shows a coding problem. Find the problem and write a complete, correct, efficient solution.

Rules:
- Write the solution in python.
- If the page shows starter code or a required function or class signature, keep it exactly and fill it in. Otherwise read input from stdin and print to stdout in the format the problem specifies.
- Output ONLY the code. No explanations and no markdown fences.
- Do not write comments or docstrings.
- Use 4-space indentation.
- Keep every statement on a single line. Never split brackets, parentheses or strings across several lines, because the code is typed into an editor that auto-closes brackets.
- If the page does not contain a coding problem, reply with exactly: NO_PROBLEM_FOUND"""

EDITOR_SELECTORS = [
    ".monaco-editor textarea",   # Monaco (LeetCode, VS Code web, ...)
    ".cm-content",               # CodeMirror 6
    ".CodeMirror textarea",      # CodeMirror 5
    ".ace_text-input",           # Ace (HackerRank, Codeforces, ...)
    "textarea",                  # last resort
]

controller = keyboard.Controller()
stop_flag = threading.Event()
busy = threading.Event()
paste_ready = threading.Event()
paste_loading = threading.Event()
driver = None
pasted_text = ""


# --------------------------------------------------------------- interface --

def print_start_menu():
    """Show the keyboard controls and the current paste-text status."""
    width = 68

    print("\n" + "═" * width)
    print("                 CODE TANTRA AUTO SOLVER")
    print("                 Selenium + Gemini helper")
    print("═" * width)
    print("\n  GET STARTED")
    print("  1. Log in to Chrome and open the coding problem.")
    print("  2. Click the text field.")
    print("  3. Press Right Ctrl to start typing the solution.")
    print("\n  KEYBOARD CONTROLS")
    print("  Right Ctrl     Read the page, create a solution, and type it")
    print("  Enter          Type the pasted text")
    print("  Backspace      Stop typing immediately")
    print("  F10            Close Chrome and exit")
    print("\n" + "═" * width)


# ---------------------------------------------------------------- reading --

def read_frame_text(depth=0):
    """Visible text of the current document plus any iframes inside it."""
    if PROBLEM_SELECTOR:
        parts = [e.text for e in driver.find_elements(By.CSS_SELECTOR, PROBLEM_SELECTOR)]
    else:
        parts = [driver.find_element(By.TAG_NAME, "body").text]

    if depth < 3:
        for frame in driver.find_elements(By.CSS_SELECTOR, "iframe, frame"):
            try:
                driver.switch_to.frame(frame)
                parts.append(read_frame_text(depth + 1))
            except Exception:
                pass
            finally:
                try:
                    driver.switch_to.parent_frame()
                except Exception:
                    pass

    return "\n".join(p for p in parts if p and p.strip())


def read_page():
    # Use the most recently opened tab (problems often open in a new one)
    driver.switch_to.window(driver.window_handles[-1])
    driver.switch_to.default_content()
    page = read_frame_text()
    driver.switch_to.default_content()
    return page[:MAX_PAGE_CHARS]


# ---------------------------------------------------------------- solving --

def clean_code(raw):
    """Strip markdown fences in case the model added them anyway."""
    code = raw.strip()
    code = re.sub(r"^```[^\n]*\n", "", code)
    code = re.sub(r"\n?```\s*$", "", code)
    return code.strip("\n").rstrip()


def solve(page):
    """Try multiple Gemini models until one successfully generates code."""

    api_key = os.environ.get("GEMINI_API_KEY")

    if not api_key:
        raise RuntimeError(
            'GEMINI_API_KEY is not set. In PowerShell run: '
            '$env:GEMINI_API_KEY="your-key"'
        )

    payload = {
        "systemInstruction": {
            "parts": [
                {"text": SYSTEM_PROMPT.format(language=LANGUAGE)}
            ]
        },
        "contents": [
            {
                "role": "user",
                "parts": [{"text": f"Page text:\n\n{page}"}],
            }
        ],
    }

    failures = []

    for model in MODELS:

        print(f"\nTrying model: {model}...")

        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent"
        )

        request = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": api_key,
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                result = json.loads(response.read().decode("utf-8"))

        except urllib.error.HTTPError as error:
            details = error.read().decode("utf-8", errors="replace")

            # Authentication or request errors won't be fixed by changing models.
            if error.code in (400, 401, 403):
                raise RuntimeError(
                    f"Gemini API error {error.code}: {details}"
                ) from error

            print(f"Model {model} failed with HTTP {error.code}.")
            failures.append(f"{model}: HTTP {error.code}")
            continue

        except urllib.error.URLError as error:
            raise RuntimeError(
                f"Could not connect to Gemini API: {error}"
            ) from error

        candidates = result.get("candidates", [])

        if not candidates:
            print(f"Model {model} returned no candidate.")
            failures.append(f"{model}: No candidate returned")
            continue

        parts = candidates[0].get("content", {}).get("parts", [])
        generated_text = "".join(
            part.get("text", "") for part in parts
        )

        code = clean_code(generated_text)

        if code:
            print(f"\nSUCCESS! Generated solution using: {model}")
            return code

        print(f"Model {model} returned empty text.")
        failures.append(f"{model}: Empty response")

    raise RuntimeError(
        "ALL GEMINI MODELS FAILED.\n" +
        "\n".join(failures)
    )


# ----------------------------------------------------------------- typing --

def pause():
    if TYPE_DELAY > 0:
        time.sleep(TYPE_DELAY)


def interrupted():
    if stop_flag.is_set():
        print("Stopped.")
        return True
    return False


def indent_width(line):
    """Width of a line's leading whitespace, in columns."""
    body = line.lstrip(" \t")
    return len(line[: len(line) - len(body)].expandtabs(TAB_SIZE))


def detect_indent_unit(lines):
    """Guess how many columns make up one indent level."""
    unit = None
    prev = None
    for line in lines:
        if not line.strip():
            continue
        if prev is not None and prev.rstrip().endswith(":"):
            step = indent_width(line) - indent_width(prev)
            if step > 0:
                unit = step if unit is None else min(unit, step)
        prev = line
    return unit or TAB_SIZE


def new_line():
    """Use autotyper.py's newline behavior without sending Escape."""
    controller.tap(keyboard.Key.enter)
    time.sleep(NEWLINE_DELAY)  # let the editor finish auto-indenting
    with controller.pressed(keyboard.Key.shift):
        controller.tap(keyboard.Key.home)


def indent(levels):
    """Same auto-indent handling as autotyper.py: clear auto-indent, then press Tab."""
    controller.tap(keyboard.Key.delete)       # delete the selected auto-indent
    for _ in range(levels):
        controller.tap(keyboard.Key.tab)
        pause()


def type_text(code):
    lines = code.split("\n")
    unit = detect_indent_unit(lines)

    if CLEAR_EDITOR_FIRST:
        with controller.pressed(keyboard.Key.ctrl):
            controller.tap("a")
        controller.tap(keyboard.Key.delete)

    for i, line in enumerate(lines):
        body = line.lstrip(" \t")

        if i > 0:
            if interrupted():
                return
            new_line()
            levels = indent_width(line) // unit
            if body and levels:
                indent(levels)

        for char in body:
            if interrupted():
                return
            controller.type(char)
            pause()

    print("Done.")


def read_pasted_text():
    """Read multiple terminal lines until END is entered on its own line."""
    print("\n┌────────────────────────────────────────────────────────────┐")
    print("│ PASTE TEXT                                                 │")
    print("├────────────────────────────────────────────────────────────┤")
    print("│ Paste your text below.                                     │")
    print("│ Type END on its own line, then press Enter to finish.      │")
    print("└────────────────────────────────────────────────────────────┘")
    print()
    if pasted_text:
        print("Previous text is ready. Type END now to use it again.\n")
    lines = []
    while True:
        try:
            line = input()
        except EOFError:
            break
        if line.strip() == "END":
            break
        lines.append(line)
    return "\n".join(lines).rstrip().lstrip("\n")


def load_pasted_text():
    """Run terminal input in a thread so the key listener stays responsive."""
    global pasted_text
    try:
        text = read_pasted_text()
        if text:
            pasted_text = text
            paste_ready.set()
            print(f"\nText ready: {len(pasted_text):,} characters")
            print("Click the target, then press Enter to type it.")
        elif pasted_text:
            paste_ready.set()
            print("\nPrevious text is ready to use again.")
            print("Click the target, then press Enter to type it.")
        else:
            print("\nNo text was added. Press Enter to open paste mode again.")
    finally:
        paste_loading.clear()


# -------------------------------------------------------------- the browser --

def focus_editor():
    """Best effort: give the code editor keyboard focus (top-level page only)."""
    try:
        driver.switch_to.default_content()
        selectors = [EDITOR_SELECTOR] if EDITOR_SELECTOR else EDITOR_SELECTORS
        for selector in selectors:
            found = driver.find_elements(By.CSS_SELECTOR, selector)
            if found:
                driver.execute_script("arguments[0].focus()", found[0])
                return True
    except Exception:
        pass
    return False


def browser_has_focus():
    try:
        driver.switch_to.default_content()
        return bool(driver.execute_script("return document.hasFocus()"))
    except Exception:
        return False


# ------------------------------------------------------------------- main --

def run_solver():
    try:
        print("\nReading the page...")
        page = read_page()
        if len(page.strip()) < 20:
            print("The page has almost no text. Is the problem open in Chrome?")
            return

        print(f"Sending {len(page)} characters to Gemini...")
        print(f"Available models: {len(MODELS)}")

        code = solve(page)
        if not code:
            print("The model returned no text. Try again.")
            return
        if code.strip() == "NO_PROBLEM_FOUND":
            print("No coding problem found on this page.")
            return

        print("\n----- solution -----")
        print(code)
        print("--------------------\n")

        focused = focus_editor()
        note = "" if focused else " Click into the code editor now."
        print(f"Typing in {CLICK_DELAY} second(s).{note}")
        time.sleep(CLICK_DELAY)

        if interrupted():
            return
        if REQUIRE_BROWSER_FOCUS and not browser_has_focus():
            print("Chrome isn't the active window, so nothing was typed. "
                  "Click the editor and press HOME again.")
            return

        type_text(code)
    except Exception as error:
        print(f"Error: {error}")
        if "429" in str(error) or "RESOURCE_EXHAUSTED" in str(error):
            print("You hit the free-tier rate limit. Wait a minute (or until "
                  "tomorrow if it's the daily cap) and press HOME again.")
    finally:
        busy.clear()


def run_pasted_text():
    try:
        print(f"Typing pasted text in {CLICK_DELAY} second(s).")
        time.sleep(CLICK_DELAY)
        if interrupted():
            return
        type_text(pasted_text)
    finally:
        paste_ready.clear()
        busy.clear()
        start_paste_mode()


def start_pasted_text():
    if busy.is_set() or paste_loading.is_set() or not paste_ready.is_set():
        return
    busy.set()
    stop_flag.clear()
    threading.Thread(target=run_pasted_text, daemon=True).start()


def start_solver():
    if busy.is_set():
        return
    busy.set()
    stop_flag.clear()
    threading.Thread(target=run_solver, daemon=True).start()


def start_paste_mode():
    if paste_loading.is_set() or busy.is_set():
        return
    paste_loading.set()
    threading.Thread(target=load_pasted_text, daemon=True).start()


def on_press(key):
    if key == START_KEY:
        start_pasted_text()
    elif key == STOP_KEY:
        stop_flag.set()
    elif key == SOLVE_KEY:
        start_solver()
    elif key == QUIT_KEY:
        print("\nBye.")
        try:
            driver.quit()
        except Exception:
            pass
        os._exit(0)


if __name__ == "__main__":
    options = webdriver.ChromeOptions()
    options.add_argument(f"--user-data-dir={PROFILE_DIR}")  # keeps your logins between runs

    try:
        driver = webdriver.Chrome(options=options)
    except WebDriverException as error:
        print("\nCould not start Chrome.")
        print("Selenium was unable to configure ChromeDriver automatically.")
        print("Try updating Selenium: python -m pip install --upgrade selenium")
        print("\nIf Windows Security reports an Application Control block,")
        print("your Windows security policy is preventing Selenium Manager from running.")
        print("This needs to be reviewed in Windows Security or by your device administrator.")
        print(f"\nTechnical details: {error}")
        raise SystemExit(1)

    '''url = input("Start URL (press Enter to skip): ").strip()
    if url:
        driver.get(url if url.startswith("http") else "https://" + url)'''

    print_start_menu()

    listener = keyboard.Listener(on_press=on_press)
    listener.start()
    start_paste_mode()

    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            driver.quit()
        except Exception:
            pass
