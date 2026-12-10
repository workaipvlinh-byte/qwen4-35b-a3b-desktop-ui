---
name: meeting-notes
description: Turn raw meeting notes or a transcript into clean minutes with decisions, action items, owners and deadlines
---

1. Take the notes the user pasted or attached. If nothing was given, ask for them.
2. Write the minutes in the same language as the notes, with these parts:
   - Topic, date and attendees (only if they appear in the notes; never invent them).
   - Main points, at most 6 bullets.
   - Decisions made.
   - Action items as a table: task, owner, deadline. Write "?" when the notes do not say.
3. List anything ambiguous at the end as open questions.
4. Offer to save the minutes as a Markdown file in the working folder with write_file.
