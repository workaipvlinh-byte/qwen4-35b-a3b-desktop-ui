"""Skills: each skill is a .md file in the skills/ folder.

The file starts with a header:
---
name: meeting-notes
description: When to use this skill (one sentence)
---
Below it are the steps, written for the model to read.

The model sees the list of names + descriptions in the system prompt, calls use_skill to open
the full steps, and save_skill to propose a new skill (the user must approve).
"""
import json
import os
import re
import time

from i18n import L

SLUG_RE = re.compile(r"[^a-z0-9-]+")


def slugify(name):
    s = name.strip().lower()
    for a, b in (("đ", "d"),):
        s = s.replace(a, b)
    import unicodedata
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = SLUG_RE.sub("-", s).strip("-")
    return s[:60] or "skill"


def parse(text):
    meta, body = {}, text
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", text, re.S)
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip()
        body = m.group(2)
    return meta, body.strip()


def render(name, description, body):
    description = " ".join(description.split())
    return f"---\nname: {name}\ndescription: {description}\n---\n\n{body.strip()}\n"


class Skills:
    def __init__(self, root, state_file):
        self.root = root
        self.state_file = state_file
        os.makedirs(root, exist_ok=True)

    # ---- trạng thái bật/tắt và số lần dùng ----
    def _state(self):
        try:
            with open(self.state_file, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {"off": [], "used": {}}

    def _save_state(self, st):
        with open(self.state_file, "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False, indent=1)

    def _path(self, slug):
        return os.path.join(self.root, slugify(slug) + ".md")

    # ---- đọc ----
    def list(self):
        st = self._state()
        out = []
        for fn in sorted(os.listdir(self.root)):
            if not fn.endswith(".md"):
                continue
            slug = fn[:-3]
            with open(os.path.join(self.root, fn), encoding="utf-8") as f:
                meta, body = parse(f.read())
            out.append({
                "slug": slug, "name": meta.get("name", slug), "description": meta.get("description", ""),
                "enabled": slug not in st["off"], "used": st["used"].get(slug, 0),
                "steps": body, "updated": os.path.getmtime(os.path.join(self.root, fn)),
            })
        return out

    def get(self, slug):
        p = self._path(slug)
        if not os.path.isfile(p):
            return None
        with open(p, encoding="utf-8") as f:
            meta, body = parse(f.read())
        return {"slug": slugify(slug), "name": meta.get("name", slug), "description": meta.get("description", ""), "steps": body}

    def index_for_prompt(self):
        items = [s for s in self.list() if s["enabled"]]
        if not items:
            return ""
        lines = "\n".join(f"- {s['slug']}: {s['description']}" for s in items)
        return L(
            "\n\nBạn có các skill (công thức làm việc đã được duyệt). Khi việc người dùng giao khớp với một skill, "
            "gọi use_skill với tên skill TRƯỚC khi làm, rồi làm đúng theo các bước trong đó:\n" + lines +
            "\nKhi vừa làm xong một việc nhiều bước, làm ổn, và việc đó có vẻ sẽ lặp lại, hãy hỏi người dùng có muốn "
            "lưu thành skill không. Chỉ gọi save_skill khi họ đồng ý.",
            "\n\nYou have skills (approved work recipes). When the user's task matches a skill, "
            "call use_skill with the skill name BEFORE starting, then follow its steps exactly:\n" + lines +
            "\nWhen you have just finished a multi-step task, it went well, and it looks like something that will come up again, "
            "ask the user whether they want to save it as a skill. Only call save_skill if they agree."
        )

    # ---- dùng / ghi ----
    def use(self, slug):
        s = self.get(slug)
        if not s:
            names = ", ".join(x["slug"] for x in self.list() if x["enabled"]) or L("(chưa có)", "(none yet)")
            return {"ok": False, "result": L(f"Không có skill '{slug}'. Các skill đang có: {names}",
                                         f"No skill named '{slug}'. Available skills: {names}")}
        st = self._state()
        if s["slug"] in st["off"]:
            return {"ok": False, "result": L(f"Skill '{slug}' đang bị tắt.", f"Skill '{slug}' is turned off.")}
        st["used"][s["slug"]] = st["used"].get(s["slug"], 0) + 1
        self._save_state(st)
        return {"ok": True, "slug": s["slug"], "result": f"SKILL {s['slug']}: {s['description']}\n\n{s['steps']}"}

    # ---- learning from corrections ----
    def mark_used(self, conv_id, slug, at):
        """Remember that this conversation followed `slug` when it had `at` messages."""
        st = self._state()
        conv = st.setdefault("conv", {})
        conv.pop(str(conv_id), None)
        conv[str(conv_id)] = {"slug": slug, "at": at}
        if len(conv) > 200:  # keep the newest 200 conversations
            st["conv"] = dict(list(conv.items())[-200:])
        self._save_state(st)

    def update_hint(self, conv_id, n_messages):
        """Extra system text while a skill used in this chat is still recent (12 messages): if the user
        corrects the result, the model offers to fold the correction into the skill."""
        st = self._state()
        rec = st.get("conv", {}).get(str(conv_id))
        if not rec or n_messages - rec["at"] > 12:
            return ""
        s = self.get(rec["slug"])
        if not s or s["slug"] in st.get("off", []):
            return ""
        cur = render(s["slug"], s["description"], s["steps"])[:4000]
        slug = s["slug"]
        return L(
            f"\n\nTrong cuộc trò chuyện này bạn đã làm theo skill '{slug}'. Nếu tin nhắn mới nhất của người dùng "
            "sửa, chê hoặc dặn thêm về kết quả của việc đó (ví dụ: ngắn hơn, sai chỗ này, lần sau nhớ...), hãy sửa kết quả "
            f"trước, rồi cuối câu trả lời hỏi đúng một câu: có muốn cập nhật skill '{slug}' với điều vừa sửa không. "
            f"Khi họ đồng ý, gọi save_skill với name '{slug}', giữ các bước cũ còn đúng, sửa hoặc thêm bước theo điều vừa học, "
            "không tự bịa thêm yêu cầu. Nếu tin nhắn không liên quan tới việc đó thì bỏ qua đoạn này. "
            f"Nội dung skill hiện tại:\n{cur}",
            f"\n\nIn this conversation you followed the skill '{slug}'. If the user's latest message corrects, criticises "
            "or adds a requirement to the result of that task (for example: shorter, this part is wrong, next time remember...), "
            f"fix the result first, then end your reply with exactly one question: whether to update the skill '{slug}' "
            f"with what was just corrected. When they agree, call save_skill with name '{slug}', keeping the steps that "
            "are still right and changing or adding steps for what you learned; do not invent new requirements. If the message "
            f"has nothing to do with that task, ignore this note. Current skill:\n{cur}")

    def plan_save(self, name, description, steps):
        slug = slugify(name)
        old = self.get(slug)
        new = render(slug, description, steps)
        return {"path": f"skills/{slug}.md", "exists": bool(old),
                "old": render(old["slug"], old["description"], old["steps"]) if old else "", "new": new}

    def save(self, name, description, steps):
        if not (name or "").strip() or not (steps or "").strip():
            return {"ok": False, "result": L("Skill cần có tên và các bước.", "A skill needs a name and steps.")}
        slug = slugify(name)
        with open(self._path(slug), "w", encoding="utf-8") as f:
            f.write(render(slug, description or "", steps))
        return {"ok": True, "result": L(f"Đã lưu skill '{slug}'.", f"Saved skill '{slug}'."), "slug": slug}

    def toggle(self, slug, enabled):
        st = self._state()
        slug = slugify(slug)
        st["off"] = [x for x in st["off"] if x != slug] + ([] if enabled else [slug])
        self._save_state(st)
        return True

    def delete(self, slug):
        # Chỉ gọi từ giao diện (người bấm), không có công cụ nào cho model xoá skill.
        p = self._path(slug)
        if os.path.isfile(p):
            os.replace(p, p + f".xoa-{int(time.time())}")  # đổi tên để còn khôi phục được
        return True


def skill_specs():
    """Skill tool definitions for the model, in the current UI language."""
    return [
        {"type": "function", "function": {
            "name": "use_skill",
            "description": L("Mở một skill (công thức làm việc đã duyệt) để làm theo. Gọi trước khi bắt tay vào việc khớp với skill đó.",
                             "Open a skill (an approved work recipe) to follow. Call it before starting a task that matches the skill."),
            "parameters": {"type": "object", "properties": {
                "name": {"type": "string", "description": L("Tên skill, ví dụ viet-caption-facebook", "Skill name, e.g. meeting-notes")}},
                "required": ["name"]}}},
        {"type": "function", "function": {
            "name": "save_skill",
            "description": L("Lưu một công thức làm việc thành skill để lần sau dùng lại. Người dùng sẽ được hỏi trước khi lưu. Chỉ dùng khi người dùng đồng ý.",
                             "Save a work recipe as a skill so it can be reused later. The user is asked before it is saved. Only use this when the user agrees."),
            "parameters": {"type": "object", "properties": {
                "name": {"type": "string", "description": L("Tên ngắn, chữ thường, nối bằng gạch, ví dụ kiem-tra-bai-web",
                                                             "Short name, lowercase, joined with hyphens, e.g. check-web-article")},
                "description": {"type": "string", "description": L("Một câu: khi nào dùng skill này", "One sentence: when to use this skill")},
                "steps": {"type": "string", "description": L("Các bước làm, viết rõ để lần sau tự làm theo được (markdown, đánh số)",
                                                              "The steps, written clearly enough to follow on your own next time (markdown, numbered)")}},
                "required": ["name", "description", "steps"]}}},
    ]


def skill_labels():
    """Short action names shown in the UI for each skill call."""
    return {"use_skill": L("Dùng skill", "Use skill"), "save_skill": L("Lưu skill", "Save skill")}
