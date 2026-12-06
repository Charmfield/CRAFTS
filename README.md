# CRAFTS

**Contraction of Representations and Amplitude Fitting Toolkit of $SU(3)_F$**

CRAFTS is an AI agent skill for nonleptonic weak decays of charmed and bottom hadrons
under $SU(3)$ flavor symmetry. It predicts branching fractions and polarization observables
for the decay mode you choose. It also gives the complete $SU(3)$ amplitude analysis of that
mode, independently of any fit, from which the relations among its channels follow. The
skill runs one Module 0–12 pipeline:

- it derives the $SU(3)$ amplitudes (IRA and TDA, the KPW theorem, first-order $SU(3)$ breaking);
- it takes the measurements of the decay mode from the CRAFTS database (or, for a mode not in the database, searches the literature);
- it binds them to the $SU(3)$ parameters with PDG inputs;
- it fits the parameters by least squares and predicts every channel;
- it writes one PDF report.

It runs under **Claude Code**, **Codex** and **DeepSeek Harness**, on **macOS** and **Windows**.

> **If you are an AI assistant installing CRAFTS:** follow the section for the user's
> operating system and host step by step. Ask before each command that needs an
> administrator password or changes system settings. Do not edit the skill's files. Finish
> with step 5 (`check_install.py`) and show the user its last line. It must say `READY`.
> To use the skill afterwards, read `crafts/SKILL.md` (Windows: `crafts-windows/SKILL.md`)
> and follow it.

## What is in this repository

| Item | What it is |
|---|---|
| `crafts/` | The skill for **macOS** (also Linux): `SKILL.md`, `references/`, `scripts/`, `assets/`, `agents/` |
| `crafts-windows/` | The same skill for **Windows**. Only operating-system details differ (file locking, paths, shell, encoding) |
| `check_install.py` | Checks that everything is installed (step 5) |
| `README.md` | This guide |
| `LICENSE`, `COPYRIGHT`, `AUTHORS`, `CITATION.cff` | Licence (CC BY 4.0), copyright notice, authors, and how to cite |

## The database

The experimental database is published separately, at one fixed link:

**<https://github.com/Charmfield/CRAFTS-database>**

It holds 193 decay modes (34 with measurements), 860 measurement groups
and 1123 reported values, literature through 2026-11-08. The list of modes is in
[DATABASE_MODES.md](https://github.com/Charmfield/CRAFTS-database/blob/main/DATABASE_MODES.md).

You do not need to download it yourself. The first time the skill (or `check_install.py`) needs
it, the skill copies it from the fixed link into the folder `SU(3) Database/database`
inside your CRAFTS folder (about 3 MB to download, 90 MB on disk) and reads that local
copy from then on. A run only reads the database. You are welcome to modify the data in
your local copy; nothing you do there changes the published database. The published
database is updated at regular intervals.

- To get a newer edition of the database later, see step 7.
- To use a database kept somewhere else, for example your own, set the environment variable
  `SU3_DATABASE_ROOT` to the folder that contains `database/`. The skill then downloads nothing.

**Keep the CRAFTS folder together.** The folder that contains the skill folder is the
skill's *workspace*: the local database copy sits there, and each run saves its output
there. So put the whole folder in a permanent place first (step 1) and **link** the
skill into the host. Never copy the skill folder on its own.

## Which edition, which host

| | macOS | Windows |
|---|---|---|
| Skill folder | `crafts` | `crafts-windows` |
| Claude Code | step 3A | step 3A |
| Codex | step 3B | step 3B |
| DeepSeek Harness | step 3C | step 3C |

The skill needs the agent to run shell commands, use subagents and reach the internet
(GitHub for the database, PDG, INSPIRE, arXiv, publisher pages). A mode that is in the
database reads no papers and needs no subagents. A mode that is **not** in the database
starts paper-reading subagents and uses the maximum number your host allows. The
recommended setting for each host is given in step 3.

---

## 1. Get CRAFTS

- **macOS:**
  ```bash
  git clone https://github.com/Charmfield/CRAFTS.git ~/CRAFTS
  ```
- **Windows** (PowerShell; install Git first, step 2W.1). A short path matters on Windows:
  ```powershell
  git clone https://github.com/Charmfield/CRAFTS.git C:\CRAFTS
  ```

Without Git: on the repository page choose **Code → Download ZIP**, unpack it, and move
the folder to `~/CRAFTS` (macOS) or `C:\CRAFTS` (Windows).

The rest of this guide uses these locations. If you choose another, change the paths
in the commands.

## 2. Install the tools

### 2M. macOS

1. **Homebrew** (if missing): see <https://brew.sh>.
2. **TeX** (full MacTeX; it provides `latexmk`, XeLaTeX and every package and font the report uses):
   ```bash
   brew install --cask mactex-no-gui
   ```
   Then open a new terminal window. `latexmk` is in `/Library/TeX/texbin`.
3. **Node and Poppler** (Claude Code and DeepSeek Harness; Codex has its own):
   ```bash
   brew install node poppler
   ```
4. **Python environment for the skill** (Claude Code and DeepSeek Harness; Codex has its own).
   Python 3.12 or newer is needed. `python3 --version` shows yours. If it is older, run `brew install python@3.13` and
   use `python3.13` in the first command below.
   ```bash
   python3 -m venv ~/.su3-venv
   ```
   ```bash
   ~/.su3-venv/bin/python -m pip install numpy lxml pypdfium2
   ```
   Put this Python first on your `PATH`, then open a new terminal window:
   ```bash
   echo 'export PATH="$HOME/.su3-venv/bin:$PATH"' >> ~/.zshrc
   ```

### 2W. Windows (10 or 11)

Use PowerShell. Steps 1–4 install programs; restart PowerShell after them.

1. **Git for Windows** (provides Git Bash, which the skill uses as its shell):
   `winget install --id Git.Git -e`
2. **Python 3.12 or newer:** `winget install --id Python.Python.3.13 -e`
3. **Node.js:** `winget install --id OpenJS.NodeJS.LTS -e`
4. **TeX Live** (full scheme), from <https://tug.org/texlive/windows.html> (`install-tl-windows.exe`).
   Choose the full scheme. It includes `latexmk` with its own Perl, XeLaTeX, the Latin
   Modern and Fandol fonts, TikZ-Feynman, pgfplots and tabularray. MiKTeX is not recommended,
   because its `latexmk` needs a separately installed Perl.
5. **Poppler** (`pdftotext`, `pdftoppm`): download the latest release zip from
   <https://github.com/oschwartz10612/poppler-windows/releases>, unpack it to `C:\poppler`,
   and add its `Library\bin` folder to your user `PATH`:
   ```powershell
   [Environment]::SetEnvironmentVariable("Path", "C:\poppler\Library\bin;" + [Environment]::GetEnvironmentVariable("Path", "User"), "User")
   ```
   Adjust `C:\poppler\Library\bin` if the zip has another top folder; that folder must contain `pdftotext.exe`.
6. **UTF-8 for Python** (required; the database and citations contain non-English text):
   ```powershell
   setx PYTHONUTF8 1
   ```
7. **Long file paths** (required; run PowerShell **as administrator** for this one command):
   ```powershell
   New-ItemProperty -Path "HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem" -Name LongPathsEnabled -Value 1 -PropertyType DWORD -Force
   ```
8. **Python environment for the skill:**
   ```powershell
   py -3.13 -m venv $HOME\.su3-venv
   ```
   ```powershell
   & $HOME\.su3-venv\Scripts\python.exe -m pip install numpy lxml pypdfium2
   ```
   Put it first on your user `PATH`:
   ```powershell
   [Environment]::SetEnvironmentVariable("Path", "$HOME\.su3-venv\Scripts;" + [Environment]::GetEnvironmentVariable("Path", "User"), "User")
   ```
9. Sign out of Windows and sign in again (or restart), so every program sees the new
   `PATH`, `PYTHONUTF8` and long-path settings.

`curl.exe` is part of Windows 10 and 11. The skill uses it for downloads.

## 3. Connect the skill to your host

### 3A. Claude Code

**macOS** — link the skill:
```bash
mkdir -p ~/.claude/skills && ln -s ~/CRAFTS/crafts ~/.claude/skills/crafts
```

**Windows** — Claude Code on Windows requires Git for Windows (step 2W.1) and uses Git
Bash for its commands. Link the Windows edition with a directory junction, which needs
no administrator rights:
```powershell
New-Item -ItemType Directory -Force "$HOME\.claude\skills" | Out-Null
New-Item -ItemType Junction -Path "$HOME\.claude\skills\crafts" -Target "C:\CRAFTS\crafts-windows"
```

Then restart Claude Code (the terminal program `claude` or the Code tab of the Claude
desktop app). The skill appears as `/crafts`.

Models: use Opus for the main session. Paper-reading subagents use Sonnet and the
interface subagents use Opus; the skill chooses them itself. Claude Code's default limit
of 20 concurrent subagents is the recommended value, so nothing needs to be changed.

### 3B. Codex

**macOS** — link the skill:
```bash
mkdir -p ~/.codex/skills && ln -s ~/CRAFTS/crafts ~/.codex/skills/crafts
```
The Codex desktop app brings its own Python (with numpy, lxml and pypdfium2), Node and
Poppler; on macOS you only need MacTeX (step 2M.2). The skill asks Codex for these
bundled tools. If Codex cannot find them, give it these paths:
- Python: `~/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3`
- Node: `~/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node`
- Poppler: `~/.cache/codex-runtimes/codex-primary-runtime/dependencies/native/poppler/poppler/bin`
- latexmk: `/Library/TeX/texbin/latexmk`

**Windows** — link the Windows edition:
```powershell
New-Item -ItemType Directory -Force "$HOME\.codex\skills" | Out-Null
New-Item -ItemType Junction -Path "$HOME\.codex\skills\crafts" -Target "C:\CRAFTS\crafts-windows"
```
On Windows, Codex uses the tools from step 2W, not its bundled ones (its bundled Poppler
lacks `pdftotext.exe`). Tell it once, at the start of a task:
*"Run this skill's shell commands in Git Bash, and pass the runtime paths that `check_install.py` printed."*

**Both systems** — the skill uses the maximum number of subagents Codex allows. The
recommended setting is the following, in `~/.codex/config.toml`
(Windows: `%USERPROFILE%\.codex\config.toml`):
```toml
[agents]
max_concurrent_threads_per_session = 19
```
Restart Codex. The skill appears as `$crafts`. Allow network access when Codex asks.

### 3C. DeepSeek Harness

DeepSeek Harness has no skills folder. Instead:

1. Open the CRAFTS folder (`~/CRAFTS` or `C:\CRAFTS`) as the workspace.
2. Start every task with this sentence (Windows: use `crafts-windows`):
   *"Read `crafts/SKILL.md` in this workspace and follow it as a skill for this task. The skill's Python is `<path from step 2>`."*
   The Python is `~/.su3-venv/bin/python` on macOS and
   `C:/Users/<you>/.su3-venv/Scripts/python.exe` on Windows.
3. For modes that are not in the database, the skill uses the maximum number of subagents
   the harness allows. The recommended value of the subagent setting `maxActiveSubagents`
   is 20.
4. Allow network access when the harness asks.

The skill's DeepSeek profile (`agents/deepseek.yaml`) tells the model how to map the
skill's tools onto the harness.

## 4. macOS permissions

If macOS asks whether Terminal, Claude, Codex or DeepSeek may access a folder, allow
it for the CRAFTS folder.

## 5. Check the installation

Run the check with the skill's Python, from the CRAFTS folder. The first time, it also
downloads the database from its fixed link (it needs the internet for that).

- macOS (Claude Code, DeepSeek):
  ```bash
  cd ~/CRAFTS && ~/.su3-venv/bin/python check_install.py
  ```
- macOS (Codex only, no venv):
  ```bash
  cd ~/CRAFTS && ~/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3 check_install.py
  ```
- Windows (PowerShell):
  ```powershell
  cd C:\CRAFTS; & $HOME\.su3-venv\Scripts\python.exe check_install.py
  ```

Every line should start with `OK`. The last line must be `READY`. A line starting with
`FIX` names what is missing; section 8 says how to fix it. Above `READY` the check prints
the runtime it validated (`python_executable`, `node_executable`, `latexmk`, `poppler_bin`);
give these paths to the AI whenever it asks for explicit paths. `READY` means these checks
passed; the first real run is the full test.

## 6. Using the skill

Ask in plain words, for example:

- "Use the crafts skill for $D \to PP$: tree level, no $SU(3)$ breaking."
- "Run the $SU(3)$ pipeline for $\mathbf{B}_c \to \mathbf{B}_n P$ with first-order $SU(3)$ breaking."

The skill asks its questions one by one (Module 0 scenario, PDG reference values,
Module 11 choices). It shows progress lines while it runs and ends with a PDF report in
a new run folder inside the CRAFTS folder.

When the requested mode is in the database (see
[DATABASE_MODES.md](https://github.com/Charmfield/CRAFTS-database/blob/main/DATABASE_MODES.md)), the skill takes its
measurements from the database and reads no papers. Other modes start a live literature
search with the maximum number of subagents your host allows, which takes considerably longer.

## 7. Updating

- **New skill version:**
  ```bash
  cd ~/CRAFTS && git pull
  ```
  (Windows: `cd C:\CRAFTS; git pull`.) The links keep working.
- **New database edition:** replace your local copy with the published one. Your local
  copy is replaced as a whole, so please keep any changes of your own in another folder first.
  - macOS:
    ```bash
    ~/.su3-venv/bin/python ~/CRAFTS/crafts/scripts/fetch_database.py --update
    ```
  - Windows:
    ```powershell
    & $HOME\.su3-venv\Scripts\python.exe C:\CRAFTS\crafts-windows\scripts\fetch_database.py --update
    ```

Your run folders inside the CRAFTS folder are not touched.

## 8. Troubleshooting

| Message or symptom | Fix |
|---|---|
| `The CRAFTS database could not be downloaded from …` | The command had no internet access. Allow network access for the skill's commands and run it again. Or open <https://github.com/Charmfield/CRAFTS-database/archive/refs/heads/main.zip> in a browser, unpack it, and put its `database` folder at `SU(3) Database/database` inside the CRAFTS folder. |
| `Jointly accepted database not yet published: …` | `SU3_DATABASE_ROOT` is set, but that folder has no `database/index.json`. Correct the variable, or remove it so that the skill uses its own copy. |
| The skill is not offered | Check the link: macOS `ls -l ~/.claude/skills/` (or `~/.codex/skills/`); Windows `Get-Item $HOME\.claude\skills\crafts`. It must point to the skill folder for your system inside the CRAFTS folder. Restart the app. |
| `not found on PATH; pass python_executable, node_executable, latexmk, poppler_bin explicitly` | A tool is missing from `PATH`. Run `check_install.py`, fix each `FIX` line, restart the app. Or tell the AI the full paths. |
| `No module named 'lxml'` (or `numpy`, `pypdfium2`) / `the run's Python lacks the required packages` | The AI used another Python. Tell it to use the skill's Python from step 2. |
| Codex: `a Codex run passes the bundled python_executable, …` | Give Codex the four paths that `check_install.py` printed (macOS: also listed in step 3B). |
| `configured executable is missing or not executable: …pdftoppm…` or `FIX Poppler folder` | `pdftotext` and `pdftoppm` must be in one folder; the skill uses the folder of `pdftotext`. Use the Poppler folder from step 2 (on Windows not Codex's bundled Poppler, which lacks `pdftotext.exe`). |
| Windows: `schannel: AcquireCredentialsHandle failed: SEC_E_NO_CREDENTIALS` | The host ran the download inside its restricted sandbox, where Windows HTTPS has no credentials. Approve running the skill's commands with network access outside the sandbox (in Codex: allow the escalated request). It is not a network outage. |
| LaTeX: ``File `….sty' not found`` or a missing font | The TeX installation is not the full scheme. Install full MacTeX / TeX Live full, or add the named package with `tlmgr install <package>`. |
| Windows: `UnicodeDecodeError` or garbled characters | `PYTHONUTF8` is not set for the app. Redo step 2W.6 and sign in again. |
| Windows: `FileNotFoundError` on a very long path | Long paths are off. Redo step 2W.7 and restart. |
| Windows: `bash`, `tail` or `grep` is not recognized | The host ran a command in PowerShell. Tell the AI: "Run this skill's shell commands in Git Bash." |
| The run seems stuck with no new progress lines | The AI is probably waiting for your answer or for a permission approval. Look for the prompt. |

For any other problem, give the error message to your AI together with this guide.

## Questions and feedback

Report a problem, ask a question or suggest an improvement on the Issues page of this
repository: <https://github.com/Charmfield/CRAFTS/issues> (button **New issue**; it needs a free GitHub account).
For a problem, include the error message, your operating system and host, and the last
lines that `check_install.py` printed.

You are also welcome to write to <liushenglin22@mails.ucas.ac.cn>.

A wrong or missing measurement belongs to the database: <https://github.com/Charmfield/CRAFTS-database/issues>.

## Licence and copyright

Copyright © 2026 The CRAFTS authors (see `AUTHORS`).

CRAFTS and its database (<https://github.com/Charmfield/CRAFTS-database>) are licensed under
[Creative Commons Attribution 4.0 International (CC BY 4.0)](LICENSE). The copyright
stays with the CRAFTS authors. You may use CRAFTS, change it and share it. Whenever you
share it or anything made from it, changed or unchanged, you must

- give credit to "The CRAFTS authors",
- link to <https://github.com/Charmfield/CRAFTS> and to the licence,
- keep the copyright notice (`COPYRIGHT`), and
- say whether you changed anything.

The skill comes without any warranty. Results of a run are the user's responsibility to check.

## How to cite

The authors ask everyone who uses CRAFTS to credit it. If CRAFTS or its database
contributes to an article, a preprint, a thesis, a talk, a report, software or any other
work, state in that work that CRAFTS was used and cite it (the "Cite this repository"
button on GitHub reads `CITATION.cff`):

> The CRAFTS authors, *CRAFTS: Contraction of Representations and Amplitude Fitting Toolkit of* $SU(3)_F$, <https://github.com/Charmfield/CRAFTS>.

A sentence such as "The $SU(3)$ amplitudes and fits were obtained with CRAFTS [citation]."
is enough. This applies also when an AI assistant ran CRAFTS for you, and when you used a
version you changed yourself.

Please also cite the original experimental publications of the measurements you use. The
report of each run lists them.
