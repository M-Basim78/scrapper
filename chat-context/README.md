# Chat context — Claude Code session transcript

`session.jsonl` is the full transcript of the Claude Code chat in which this
project was built (design → backend → frontend → live test → the 60-lead
Houston med-spa run). It lets you pick the conversation back up on another
machine.

## Continue the chat on another computer

1. Clone this repo to the **same-named path** you want to work in, e.g.
   `C:\Users\<you>\Documents\scrapper` (the project folder name becomes part of
   Claude Code's project key).
2. Locate Claude Code's projects directory:
   - Windows: `C:\Users\<you>\.claude\projects\`
   - macOS/Linux: `~/.claude/projects/`
3. Inside it, create (or find) the folder for this project. Its name is the
   working-directory path with separators replaced by `-`, e.g.
   `c--Users-<you>-Documents-scrapper`.
4. Copy `chat-context/session.jsonl` into that folder, renaming it to a session
   id, e.g. `b0e4bf38-bcd1-4a03-8ae7-23b4c4aa617b.jsonl`.
5. From the project directory run:
   ```
   claude --resume
   ```
   and pick this session. (Or `claude --resume b0e4bf38-bcd1-4a03-8ae7-23b4c4aa617b`.)

If the paths don't line up exactly, Claude Code may not list it automatically —
in that case the transcript is still fully readable as a record of every
decision, file, and result in this build.

> Note: this transcript contains the whole conversation, including the scraped
> lead data (business emails/owner names) and all code. Keep the repo private if
> that matters to you.
