---
name: summarize-folder
description: Read every text document in a folder of the working directory and write a short summary of each, plus one overview
---

1. Ask which folder to summarize if the user did not say. Use list_dir on it to get the files.
2. Only handle text-like files (.md, .txt, .csv, .json, .docx, .pdf). Skip images and binaries, and say how many were skipped.
3. For each file, read_file with max_lines 200. If a file is longer, say the summary covers the beginning only.
4. Write 2–3 bullet points per file: what it is, the key facts or numbers, anything that looks unfinished.
5. End with a 3–5 line overview of the whole folder.
6. Ask whether to save the result. If yes, use write_file to create `summary.md` inside that folder (the user will be asked to approve).
