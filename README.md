# Local Studio for Qwen4-35B-A3B

A desktop chat app for running a large language model on your own Windows PC. It talks to [llama.cpp](https://github.com/ggml-org/llama.cpp) on `127.0.0.1`, keeps your chats and memories in a local SQLite file, and makes no calls to cloud APIs.

It was built around **Qwen4-35B-A3B** (a mixture-of-experts model), which runs well on a single 12–16 GB NVIDIA card because only about 3B parameters are active per token. Any GGUF model that llama.cpp can serve should work.

The interface is in English and Vietnamese. Switch in **Settings → Language**.

This is an independent project. It is not made by or affiliated with Alibaba or the Qwen team; "Qwen" is used only to say which model the app was built for.

## What it does

- Chat with reasoning levels. Low, Medium, High and Ultra map to llama.cpp's `--reasoning-effort`.
- Long-term memory. Things you state directly ("remember that I…") are saved right away. Facts the app picks up on its own wait in a "considering" list until they come up again in another chat, and are dropped after 14 days if they don't. Memories are sorted into profile, projects and reminders, and a contradiction updates the old memory instead of adding a second one.
- Auto-compaction. When a chat passes 30 messages or half the context window, older messages are folded into a short summary in the background. A meter under the input box shows how much context is in use, and the **Summarize** button compacts on demand.
- Attachments. Drag and drop, paste, or pick files: PDF (text layer), Word `.docx`, Excel `.xlsx`, plain text and code, and images (sent to the vision projector if you configure one).
- File tools. The model can list, search, read and create files inside one working folder. Editing an existing file, or creating a file that can run (`.bat`, `.ps1`, `.exe`, `.js` and similar) or one inside a dot-folder such as `.vscode`, always asks you first. Deleting is not possible.
- Projects. Group chats under a project with its own instructions and subfolder.
- Search across all chats (accent-insensitive).
- Export any reply to Word or PDF.
- Skills. Save a repeatable procedure as a Markdown file and call it by name later. Two examples ship in `examples/skills/`.
- Back up and restore everything to one zip file. Restoring keeps a copy of the current database first.
- Remote access. Open the app from a laptop or phone in a browser, protected by a password. After 5 wrong passwords in a row, sign-in locks for 30 seconds, doubling each time up to 15 minutes. It works on your home network, or from anywhere over [Tailscale](https://tailscale.com/) without opening a port on your router.
- Auto-restart. If llama-server crashes (for example after running out of VRAM), the app starts it again, up to 3 times in 10 minutes.

## Requirements

- Windows 10 or 11
- Python 3.10 or newer ([python.org](https://www.python.org/downloads/), tick "Add python.exe to PATH")
- An NVIDIA GPU with recent drivers. 12 GB VRAM is the minimum tested for Qwen4-35B-A3B at Q4; 16 GB or more is more comfortable.
- 32 GB of system RAM for the 35B model (the experts that don't fit on the GPU live in RAM)
- A CUDA build of llama.cpp's `llama-server.exe`
- A GGUF model file

On the author's machine (RTX 4070 12 GB, 32 GB RAM, Qwen4-35B-A3B UD-Q4_K_M, 128k context) the in-app benchmark measured about 68 tokens/s for generation and 700 tokens/s for reading the prompt with nothing else running. Speed drops sharply when other programs eat the free RAM.

## Install

1. Download this repository (green **Code** button → **Download ZIP**) and unzip it, or `git clone` it.
2. Double-click **`install.bat`**. It creates a `.venv` folder, installs the Python packages and copies `config.example.json` to `config.json`.
3. Get llama.cpp: download a Windows CUDA release from [the llama.cpp releases page](https://github.com/ggml-org/llama.cpp/releases) and unzip it, e.g. to `C:\llama.cpp`.
4. Get a model. For Qwen4-35B-A3B, download a Q4 GGUF from Hugging Face. Split files (`-00001-of-00002.gguf`) are fine; point the config at the first part.
5. Open `config.json` in Notepad and set at least `llama_dir` and `model`. Then double-click **`run.bat`** and press **Start model** in the top bar.

## config.json

| Key | Meaning |
|---|---|
| `app_name` | Short app name in the sidebar |
| `window_title` | Window and browser tab title |
| `ten` | The assistant's name, used in its replies and in the interface (default `Qwen`) |
| `ten_nguoi_dung` | Your name, used in the greeting (optional) |
| `thu_muc_lam_viec` | The only folder the model may read and write. Empty means `Documents\Local Studio` |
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
| `avatar`, `tagline` | Avatar image inside `ui/` and the line under the app name (optional) |

## How much context can I use?

Qwen4-35B-A3B was trained for up to about 1M tokens, so the 128k default comes from how much memory the cache needs. Only one in four layers keeps a full attention cache, which keeps the KV cache small. Estimated from the model's metadata (not measured): about 2.5 GB at 128k, 5 GB at 256k and 20 GB at 1M. Also keep reading speed in mind: at 500–700 tokens/s, a full 1M-token prompt would take more than 25 minutes before the first word of the answer.

## Using it from another device

1. In **Settings → Open from a laptop or phone**, set a password (8 characters or more) and turn it on. Windows may ask to allow the app through the firewall.
2. The app lists the addresses to use. `192.168.x.x` works on the same Wi-Fi. Install Tailscale on both devices with the same account to get a `100.x.x.x` address that works from anywhere.
3. Open that address in a browser and log in. The PC must be on and the app open.

Remote sessions can chat, attach files and export, but cannot change remote settings, back up or restore.

## Where your data lives

Everything is under `data/` next to the app: the SQLite database (chats, memories, projects, summaries), `settings.json` and the llama-server log. Nothing leaves the machine unless you turn on remote access.

## License

MIT. The model you download has its own license; check it before using the model commercially.
