# AutoSolver Typer

Reads the problem from a CodeTantra page with Selenium, generates a solution through the Gemini API, and types it into the code editor with pynput. If a Gemini model fails, it automatically tries the next available model in the configured priority order. pynput sends keystrokes instead of pasting, which bypasses CodeTantra's copy/paste restriction. The editor's auto-indent is cleared and reapplied line by line, so the code doesn't end up double-indented.

![](docs/images/terminal-output.png)

## Requirements

Python 3.9 or newer, and Google Chrome.

## Install (Windows)

**1. Download the project**

Click **Code → Download ZIP** on this page and extract it. Then right-click the extracted folder and choose **Open in Terminal**.

**2. Install the requirements**

```powershell
python -m pip install -r requirements.txt
```

**3. Get a free API key**
1. Go to [aistudio.google.com](https://aistudio.google.com) and sign in with Google.
2. Open the **API keys** page and click **Create API key**.
3. Copy the key.

**4. Add the key to PowerShell**

```powershell
setx GEMINI_API_KEY "paste-your-key-here"
```

Close PowerShell and open it again. If you use the VS Code terminal, restart VS Code too.

**5. Run it**

```powershell
python solver_typer.py
```


## Install (Linux)

**1. Download the project**

Clone the repository or download the ZIP from GitHub, then open a terminal in the project folder.

**2. Install Python dependencies**

Make sure Python 3 and Google Chrome (or a compatible Chromium browser) are installed, then run:

```bash
python3 -m pip install -r requirements.txt
```

**3. Get a free API key**

1. Go to [aistudio.google.com](https://aistudio.google.com) and sign in with Google.
2. Open the **API keys** page and click **Create API key**.
3. Copy the key.

**4. Add the key to your shell**

For Bash:

```bash
echo 'export GEMINI_API_KEY="paste-your-key-here"' >> ~/.bashrc
source ~/.bashrc
```

For Zsh:

```bash
echo 'export GEMINI_API_KEY="paste-your-key-here"' >> ~/.zshrc
source ~/.zshrc
```

**5. Run it**

```bash
python3 solver_typer.py
```

## Install (macOS)

**1. Download the project**

Clone the repository or download the ZIP from GitHub, then open Terminal in the project folder.

**2. Install Python dependencies**

Make sure Python 3 and Google Chrome are installed, then run:

```bash
python3 -m pip install -r requirements.txt
```

**3. Get a free API key**

1. Go to [aistudio.google.com](https://aistudio.google.com) and sign in with Google.
2. Open the **API keys** page and click **Create API key**.
3. Copy the key.

**4. Add the key to Zsh**

macOS uses Zsh by default:

```bash
echo 'export GEMINI_API_KEY="paste-your-key-here"' >> ~/.zshrc
source ~/.zshrc
```

**5. Run it**

```bash
python3 solver_typer.py
```


## Use it

1. Paste your CodeTantra link when asked (or press Enter), then log in in the Chrome window that opens.
2. Open a problem and click on the page.
3. Press `Home`. It reads the problem, prints the solution, and types it after 2 seconds. If it doesn't focus the editor itself, click the editor during that pause.

`Home` = solve and type · `End` = stop · `F10` = quit

## Troubleshooting

- **"GEMINI_API_KEY isn't set"**: redo step 4 and open a new PowerShell window.
- **Error 429**: you hit the free-tier limit. Wait a bit, or try another model: `python solver_typer.py --model gemini-3.6-flash`
- **Nothing typed**: click inside the Chrome page, then press `Home` again.
- **Missing or wrong characters**: slow it down: `python solver_typer.py --type-delay 0.005`
- **`python` not recognized**: try `py` instead, or reinstall Python with "Add python.exe to PATH" ticked.

Run `python solver_typer.py --help` for all options.

## Latest Commit

```text
Added fallback for models, If one fails it tries another model. Agents Priority order - gemini-3.8-flash, gemini-3.5-flash-lite, gemini-3.1-flash-lite, gemini-2.5-flash, gemini-2.5-flash-lite
```

## License

Licensed under the [MIT License](https://opensource.org).