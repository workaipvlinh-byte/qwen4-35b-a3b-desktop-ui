# Qwen4-35B-A3B Desktop UI (unofficial)

A desktop interface made for one model: **Qwen4-35B-A3B** running on your own Windows PC. The model does the thinking; this app is the window around it. It starts and drives [llama.cpp](https://github.com/ggml-org/llama.cpp)'s `llama-server` on `127.0.0.1`, adds long-term memory, file handling and a chat history, keeps everything in a local SQLite file, and makes no calls to cloud APIs.

![Qwen4-35B-A3B Desktop UI: a chat with a table answer, the sidebar with history, memory, skills and settings](docs/screenshot.png)

Defaults such as the 128k context, the mixture-of-experts offload settings and the reasoning levels are tuned for Qwen4-35B-A3B, which runs well on a single 12–16 GB NVIDIA card because only about 3B of its parameters are active per token. Other GGUF models that llama.cpp can serve should also work, but they are not tested. The sidebar shows the name "Your Local AI" and the assistant calls itself Qwen; both can be changed in `config.json`.

The interface comes in English and Vietnamese (**Settings → Language**).

This is an independent project. It is not made by or affiliated with Alibaba or the Qwen team; "Qwen" is used only to say which model the app was built for.

## Features

### First-run setup

![The setup screen checking the graphics card, RAM, driver and free disk space](docs/setup.png)

The first time you open the app, a five-step setup replaces the usual config editing:

1. **Language.** English or Vietnamese. The setup switches language as soon as you pick one.
2. **Your computer.** Reads the NVIDIA card, its memory, the driver version, RAM and free disk space, and says whether the model will fit.
3. **Download.** Fetches Qwen4-35B-A3B UD-Q4_K_M with its vision add-on from Hugging Face ([unsloth/Qwen4-35B-A3B-GGUF](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF), about 34 GB) and the newest Windows CUDA build of llama.cpp from GitHub. If the connection drops or you close the app, the download picks up where it stopped. Every file is checked against its SHA-256 checksum. If you already have the model or llama.cpp, point the app at them and only the rest is downloaded.
4. **Tune & test.** Picks the context size from your graphics memory (the bigger the card, the longer a chat can get; see the table below) and the CPU thread count, then looks for the fastest expert cache on the graphics card: it starts the model, measures the writing speed, and tries 1,000 MB more or less until the speed stops improving (at most 5 tries, a few minutes in all). If the model fails to start, the app lowers the settings and tries again. On the author's PC it settled on 4,000 MB, the same value found by hand.
5. **About you.** Your name for the greeting and the working folder.

Run it again any time from **Settings → Model and setup**. Your chats and memories are not touched.

### Chat

- Replies stream in as they are written. Markdown is rendered, including tables, lists and code blocks.
- Pick how hard the model thinks before answering: **Low**, **Medium**, **High** or **Ultra**. The levels map to llama.cpp's `reasoning_effort` (`low`, `medium`, `high`, `xhigh`). The model's reasoning is folded under "Thinking" above each answer, and you can open it.
- Under every answer: **Copy**, **Word** and **PDF** buttons, the writing speed in tokens per second, and how many memories were used.
- **Stop model** / **Start model** in the top bar frees or reloads the GPU memory. The app starts the model on launch.
- Two looks: the normal chat view and a terminal-style view. The button at the top right switches between them.
- The token counter in the sidebar adds up everything the model has read and written, in total and for today.

### Long-term memory

The **Memory** page keeps what the assistant knows about you between chats, even after a restart. Relevant memories are added to each message automatically.

- When you say something directly ("remember that I…", "from now on…"), it is saved at once.
- When the app picks up a fact on its own, the fact waits under **Considering**. It becomes a real memory if it comes up again in a different chat, and it is dropped after 14 days if it doesn't.
- Memories are sorted into **Profile** (who you are, your preferences), **Projects** (ongoing work) and **To-dos** (things with a due date). To-dos due within 7 days are passed to the model so it can remind you.
- Project memories unused for 90 days, and overdue to-dos, move to **Fading** instead of being deleted.
- If you contradict an old memory, the old one is updated rather than kept next to a new one.
- You can add memories by hand, confirm the ones under Considering, move them between groups, or delete them. File contents you attach are never stored as memories.

### Long chats and auto-compaction

- A meter under the input box shows how much of the context window the chat uses, for example `2.6k / 131k`. It turns amber at 60% and red at 85%.
- When a chat passes 30 messages, or its text grows past half the context window, older messages are folded into a short summary in the background after the reply finishes. The summary keeps goals, decisions, numbers, file names and open tasks, so the model still knows what was agreed.
- **Summarize** next to the meter compacts on demand and keeps only the last 4 messages in full.

### Attachments

- Click the paperclip, drag files onto the window, or paste an image with Ctrl+V. Up to 10 files per message, 60 MB each.
- Supported: PDF with a text layer, Word `.docx` (tables included), Excel `.xlsx` (up to 3,000 rows per sheet), plain text and code files (`.txt`, `.md`, `.csv`, `.json`, `.py`, `.js` and more), images, and `.zip` files (each file inside is read the same way; images, nested zips and password-protected zips are skipped).
- Images are scaled down to 1,600 px and sent to the model's vision projector (set `mmproj` in the config). They are used for that message only and are not stored in the chat history.
- Scanned PDFs have no text layer, and the app tells you to send screenshots of the pages instead. Old `.doc`, `.xls` and `.ppt` files are not supported.
- Text extracted from files is capped at about 200,000 characters per message.

### Working with files

The model can work inside one folder that you choose (`thu_muc_lam_viec`) and cannot see anything outside it.

- It can list folders, search file names and contents, read files, create folders and write files.
- A dialog asks for your approval before it edits or overwrites an existing file, and before it creates any file that is not plain text or data. Allowed without asking: `.md`, `.txt`, `.csv`, `.tsv`, `.json`, `.yaml`, `.yml`, `.xml`, `.log`, `.srt`, `.vtt`, `.css`. Scripts and programs such as `.bat`, `.ps1`, `.exe` or `.js`, and anything inside a dot-folder like `.vscode`, always need approval.
- It cannot delete anything. Files that look like secrets (`.env`, `*.key`, `*.pem`, names containing "secret" or "credential", databases) are off limits.

### Projects

Group chats under a project from the selector in the sidebar. Each project has a name, an optional subfolder of the working folder, and its own instructions that the model follows in every chat of that project ("always answer in formal English", "prices are in EUR"). Deleting a project keeps its chats.

### Search

The search box in the sidebar looks through chat titles and every message as you type. It ignores accents, so `cafe` finds `café`. Click a result to open that chat.

### Export

**Word** and **PDF** under any answer save it as a `.docx` or `.pdf`, keeping headings, lists, bold text, tables and code blocks. The PDF uses Arial, so accented and Vietnamese text render correctly.

### Skills

A skill is a Markdown file in `skills/` that describes a task step by step. The model sees the list of skills and opens one when a request matches. After it finishes a new kind of task well, it offers to save the steps as a skill, and you approve the file first. Skills also get better with use. If you correct the result of a task that followed a skill ("too long", "next time, no question at the start"), the model fixes the result and then asks whether to fold that correction into the skill. If you say yes, it rewrites the steps and the approval box shows the current skill next to the new version; nothing changes until you approve. You can also write skills by hand on the **Skills** page. The format:

```markdown
---
name: meeting-notes
description: Turn raw meeting notes into minutes with decisions and action items
---
1. ...
2. ...
```

### Speed test

The **Speed test** page runs a fixed prompt and shows the writing and reading speed, your GPU, the model file, VRAM and RAM use, and a history of past runs.

### Backup and restore

**Settings → Back up to file** saves all chats, memories, projects, summaries, skills and settings into one zip. **Restore from file** checks the zip first and saves a copy of your current database in `data/` before replacing anything. Remote-access settings on the current machine are kept.

### Remote access from a laptop or phone

1. In **Settings → Open from a laptop or phone**, set a password of at least 8 characters and turn it on. Windows may ask to let the app through the firewall.
2. The app lists the addresses to open. `192.168.x.x` works on the same Wi-Fi. For access from anywhere, install [Tailscale](https://tailscale.com/) on both devices with the same account and use the `100.x.x.x` address. You don't need to open a port on your router.
3. Open the address in a browser and sign in. The PC has to be on with the app open.

Remote sessions can chat, attach files and export. They cannot change remote settings, back up or restore. Passwords are stored hashed and sessions last 30 days. Each device gets one try per second, and after 5 wrong passwords in a row that device is locked out for 30 seconds, doubling each time up to 15 minutes. More than 20 wrong passwords in one minute across all devices pauses sign-in for everyone until that minute is over.

### Use with Pi or OpenCode

Coding agents that run in a terminal, such as [Pi](https://pi.dev) and [OpenCode](https://opencode.ai), can use the model this app runs. The app installs and tunes the model; the agent does the coding. Keep the model on, open **Settings → Use with Pi or OpenCode** and copy the settings for your agent. They already carry this PC's address and context size.

- **Pi:** paste into `%USERPROFILE%\.pi\agent\models.json`, then pick the model with `/model`.
- **OpenCode:** paste into `opencode.json` in your project (or `%USERPROFILE%\.config\opencode\opencode.json`), then pick it with `/models`.

If the file already has settings, merge in just the provider part. The app and the agent share one model, so while one is answering the other waits. The server only listens on this PC (`127.0.0.1`), so the agent has to run here too.

### Recovery

If `llama-server` crashes, for example after running out of VRAM, the app starts it again (up to 3 times in 10 minutes) and shows a notice.

## Requirements

- Windows 10 or 11
- An NVIDIA GPU with recent drivers. 12 GB of VRAM is the smallest tested for Qwen4-35B-A3B at Q4; 16 GB or more is more comfortable.
- 32 GB of system RAM for the 35B model, since the experts that don't fit on the GPU stay in RAM
- About 40 GB of free disk space and an internet connection for the first run

On the author's machine (RTX 4070 12 GB, 32 GB RAM, Qwen4-35B-A3B UD-Q4_K_M, 128k context) the speed test measured about 68 tokens/s for writing and 700 tokens/s for reading with nothing else running. Speed drops a lot when other programs take the free RAM.

## Install

1. Download the zip from [Releases](../../releases) and unzip it.
2. Double-click **`run.bat`**.

That's all. The first time, `run.bat` installs Microsoft WebView2 if the PC doesn't have it yet (it draws the app window; Windows 11 already has it, and the installer is checked for Microsoft's signature before it runs), puts a private copy of Python 3.12 in the `runtime` folder (nothing is installed system-wide), installs the tested package versions, adds a "Your Local AI" shortcut to your desktop and opens the setup screen, which downloads the model. Python, pip, llama.cpp and the model files are checked against their SHA-256 checksums. Later, open the app from the desktop shortcut or `run.bat`.

Windows may warn that `run.bat` came from the internet. If it asks whether to run it, choose to run it.

If you cloned the repository and prefer your own Python, create a `.venv` with `python -m venv .venv` and `.venv\Scripts\pip install -r requirements.txt`; `run.bat` uses it when it exists.

You can still set things up by hand: put the paths to `llama-server.exe`'s folder and the model in `config.json` (see below) and the setup screen won't appear.

## config.json

| Key | Meaning |
|---|---|
| `app_name` | Name in the sidebar (default `Your Local AI`) |
| `window_title` | Window and browser tab title |
| `ten` | The assistant's name, used in its replies and the interface (default `Qwen`) |
| `tagline` | Line under the name in the sidebar |
| `ten_nguoi_dung` | Your name, used in the greeting (optional) |
| `thu_muc_lam_viec` | The only folder the model may read and write. Empty means `Documents\Your Local AI` |
| `llama_dir` | Folder that contains `llama-server.exe` |
| `model` | Full path to the `.gguf` file |
| `mmproj` | Vision projector file, for image input (optional) |
| `port` | Port for llama-server (default 8080) |
| `ctx` | Context window in tokens. 131072 (128k) fits a 12 GB card with this model |
| `n_cpu_moe` | Number of layers whose experts stay in system RAM |
| `moe_cache_mib` | GPU cache for experts kept in RAM. Needs a build with `--moe-cache-mib`; set it to `0` if yours doesn't have it, and `n_cpu_moe` is used instead |
| `threads` | CPU threads for llama-server |
| `reasoning_effort_mac_dinh` | Default reasoning level: `low`, `medium` or `high` |
| `so_tin_nhan_gan_nhat` | How many recent messages to keep before compacting |
| `so_ky_uc_dua_vao` | How many memories to include with each message |
| `system_prompt` | Your own system prompt. Leave it out to use the built-in one for the current language |
| `avatar` | Avatar image file inside `ui/` |

## How much context can I use?

Qwen4-35B-A3B was trained for up to 1,048,576 tokens (about 1M). What limits you is graphics memory: on the author's RTX 4070, with no expert cache, llama-server used 4,389 MiB at a 32k context, 6,798 MiB at 128k and 10,224 MiB at 256k, so the context costs about 26 MiB per 1,000 tokens. The setup screen keeps at least 4,000 MiB for the expert cache (less was clearly slower) and gives the rest to the context:

| Graphics memory | Context | Expert cache |
|---|---|---|
| 8 GB | 64k | 1,500 MiB |
| 12 GB | 128k | 4,000 MiB |
| 16 GB | 256k | 5,000 MiB |
| 24 GB | 512k | 6,500 MiB |
| 80 GB | 1M | whole model on the card |

Only the 12 GB row was tested on real hardware; the others are calculated from it. A longer context also makes the first reply in a very long chat slower: at the 500–700 tokens/s reading speed measured on the author's PC, reading a full 1M-token chat would take over 25 minutes. You can change `ctx` in `config.json` at any time.

## Where your data lives

Everything is in `data/` next to the app: the SQLite database with chats, memories, projects and summaries, `settings.json`, and the llama-server log. Nothing leaves the machine unless you turn on remote access.

## License

MIT. The model you download has its own license; check it before using the model commercially.
