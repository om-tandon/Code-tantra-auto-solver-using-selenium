# AutoSolver Typer

Reads the problem from a CodeTantra page with Selenium, generates a solution through the Gemini API, and types it into the code editor with pynput. If a Gemini model fails, it automatically tries the next available model in the configured priority order. pynput sends keystrokes instead of pasting, which bypasses CodeTantra's copy/paste restriction. The editor's auto-indent is cleared and reapplied line by line, so the code doesn't end up double-indented.

![](docs/images/start-menu.png)

## Type pasted text

1. Paste the text at the terminal prompt.
2. Type `END` on a line by itself, then press Enter.
3. Click the target window.
4. Press `Enter` to start typing.
5. Press `Backspace` to stop typing.

Press `F10` to quit the program.

## Installation

You need Git, Google Chrome, and [Python 3.9 or newer](https://www.python.org/downloads/). Install Python first if it is not already installed.

**1. Clone the repository and enter the project folder**

Run these commands in your terminal:

```bash
git clone https://github.com/om-tandon/Code-tantra-auto-solver-using-selenium.git
cd Code-tantra-auto-solver-using-selenium
```

**2. Upgrade pip**

```bash
python -m pip install --upgrade pip
```

If `python` is not recognized on macOS or Linux, replace `python` with `python3` in the commands below.

**3. Install the project requirements**

<details>
<summary>Windows</summary>

```powershell
python -m pip install -r requirements.txt
```

</details>

<details>
<summary>macOS and Linux</summary>

```bash
python3 -m pip install -r requirements.txt
```

</details>

**4. Create a Gemini API key**

1. Go to [aistudio.google.com](https://aistudio.google.com) and sign in with Google.
2. Open **API keys**, select **Create API key**, and copy the key.
3. Save it for the program. On Windows PowerShell, run:

```powershell
setx GEMINI_API_KEY "paste-your-key-here"
```

Close and reopen the terminal, return to the project folder, and start the program:

```bash
python solver_typer.py
```


## Use it

1. Log in to CodeTantra and open a problem in Chrome.
2. Press Right Ctrl. The program reads the page, asks Gemini for a solution, and types it after a short pause. Click the editor during that pause if needed.

![](docs/images/solver-output.png)

## Troubleshooting

- **"GEMINI_API_KEY is not set"**: set the key again in a new terminal, then restart the program.
- **Gemini error 429**: the free-tier limit was reached. Wait before trying again.
- **Nothing typed**: click the target window before pressing `Enter`. For a Gemini solution, make sure Chrome is active and press Right Ctrl again.
- **Pasted text will not start**: paste the text, then put `END` on its own line before pressing `Enter` in the target window.
- **Typing stopped**: check that Backspace was not pressed accidentally.
- **Missing or wrong characters**: increase `TYPE_DELAY` near the top of `solver_typer.py`.
- **`python` is not recognized**: reinstall Python and enable **Add Python to PATH**, or use `py` on Windows / `python3` on macOS or Linux.

## Latest Commit

```text
Added Copy/Paste feature: paste text into the terminal, type END on its own line, then press Enter to type it. Backspace stops typing and Right Ctrl starts the CodeTantra solver.
```

## License

Licensed under the [MIT License](https://opensource.org).
