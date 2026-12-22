# Tiebreak

English | [한국어](README.ko.md)

A Windows app that puts Claude Code and Antigravity side by side in one window, so you and two models can work through research ideas together. It runs on your Claude Pro and Google AI Pro subscriptions. No API keys needed.

![Tiebreak window: an answer from Claude next to a review from Antigravity](docs/images/screenshot.png)

(The conversation shown is a written example.)

> **The app starts in Korean.** To switch to English, click **설정과 연결** (bottom left), choose **English** under **언어 / Language**, then click **저장** (Save). The models reply in the language you write in.

- **One question, two views**: Claude and Antigravity appear side by side under each question. Each model always knows what the other has said.
- **One answers**: the model you pick answers, including any literature search, and the other reviews the answer.
- **Both answer**: both models answer, and **Rebut** lets them respond to each other once more.
- **Fast replies**: both CLIs stay open between messages. They close after 30 minutes without use and start again when you click the input box.
- **Fewer tokens**: each turn sends only what the other model newly said. Your personal plugins, hooks and skills are left out, and short answers are on by default.

## Requirements
- Windows, Python 3.10 or later
- [Claude Code](https://claude.com/claude-code) CLI (`claude`), signed in
- Antigravity CLI (`agy`), signed in

## Install and run
```
git clone https://github.com/jiyou0908/tiebreak.git
cd tiebreak
python -m pip install -U pip
pip install -e .
tiebreak --folder <your research folder>
```
The app window opens. Both models can read files in that folder, but they cannot edit files or run commands. To use another folder, click **New chat**.

Options: `--browser` (use your browser instead of the app window), `--no-browser` (only print the address), `--port N`.

The app window needs Microsoft Edge WebView2. If the window cannot open, Tiebreak opens in your browser.

### Build the exe
```
pip install pyinstaller
pyinstaller --noconfirm packaging/tiebreak.spec
```
Run `dist/tiebreak/tiebreak.exe`. To move it, move the whole `dist/tiebreak` folder. The exe starts in the folder of your most recent conversation.

If a rebuild fails with "Access is denied" inside `dist`, delete the `dist/tiebreak` folder and run it again.

## Connectors (MCP)
Turn connectors on or off for each model in **Settings and connections**. Each one you turn on adds input tokens to every message.
On by default: `research-desk` paper search for Claude, `semantic-scholar` for Antigravity.
Tiebreak reads the global settings of `claude` and `agy` but never changes them.

## If the Antigravity CLI does not start
If `agy --version` ends with an error, an interrupted automatic update may have damaged the installed file. Reinstall the Antigravity CLI. To avoid this, Tiebreak runs agy with automatic updates turned off. Update it yourself with `agy update`.

## Where data is stored
`~/.tiebreak/` (change it with the `TIEBREAK_HOME` environment variable). If you have a `~/.duet` folder from when the app was called duet, it is renamed to this on first start.
- `conversations/<id>/transcript.jsonl`: conversation history, saved after each message
- `settings.json`: language, models, short answers, enabled connectors
- `window.json`: window size and position
- `agy-home/`: a separate home folder, so Antigravity runs without your personal settings

## Development
```
pip install pytest
pytest
python tests/serve_fake.py   # try the screen with fake models
```
The design documents in `docs/` are in Korean: designs in `docs/specs/`, implementation plans in `docs/superpowers/plans/`, and notes on CLI behavior in `docs/specs/cli-findings.md`.

## License
[MIT](LICENSE)

## Third-party code
- `tiebreak/static/PretendardVariable.woff2`: [Pretendard](https://github.com/orioncactus/pretendard), SIL OFL 1.1 (`LICENSE-Pretendard.txt`)
- `tiebreak/static/marked.umd.js`: [marked](https://github.com/markedjs/marked) 18.4.2, MIT License
- `tiebreak/static/purify.min.js`: [DOMPurify](https://github.com/cure53/DOMPurify) 3.5.1, Apache-2.0 / MPL-2.0
