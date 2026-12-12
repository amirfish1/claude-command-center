# Session workspace

In a conversation, choose **Artifacts**, **Side chat**, **PRs**, **Editor**, **Project**, **Extensions** or **Quick task** directly in the right-hand panel. **Files** lists session files. **Editor** opens the repository editor. Drag the divider to resize it. You can keep typing in chat while the workspace is open. Switch back to Metadata, Files or Queues to return to other panel tools. **More actions (+) → Artifacts & workspace** opens the same panel. On phones and in narrow panes the workspace opens over the conversation. A normal click on a Claude artifact link opens the viewer. A modified click follows the original link.

## Artifacts and feedback

Paste a Claude artifact URL or the iframe code from the publisher. Only the Claude URL is used. The publisher controls which sites can embed it. If the frame is blocked, use **Open in Claude** for your own sign-in. **Try CCC browser** uses an isolated browser without your sign-in.

Use **Import file** for a downloaded HTML, SVG, JSX or TSX file up to 2 MiB. A matching code block in a conversation has a **Preview** button. Only run content you trust. The preview executes scripts in a sandboxed, opaque-origin iframe with restricted network access. Self-contained examples work best. JSX and TSX use React 18, ReactDOM and Babel, fetched with pinned integrity hashes from jsDelivr on demand. External packages, app backends and Claude-hosted tools are unavailable in local previews.

Choose **Code** to edit a local preview and **Preview** to rerun it. **Select element** lets you click an element and add feedback to your session draft. **Save version** keeps a local copy that you can reopen from the library. The library keeps the latest 30 entries per project, subject to browser storage limits. Download important work before clearing site data. Saving a hosted link records only the URL.

## Questions and tasks

- **Side chat** (Ctrl or Command + semicolon) starts another agent with a recent excerpt of up to 16,000 characters. Inspect the excerpt and selected agent before sending. The side agent is instructed to answer only. It has its usual permissions in the same working folder. Follow-ups go to the side conversation.
- **Quick task** (Ctrl or Command + Shift + period) starts a separate task. Choose a project and agent, or use **Schedule** to review it in the existing jobs form.
- **Project** searches earlier decisions and sessions. Append the relevant excerpts to project notes, then save. Notes stay in this browser until you explicitly add them to a draft.
- **Extensions** lists discovered skill, plugin and MCP names. Review CCC hooks and skills through the existing consent dialog. Other setup and management actions prepare an editable agent request.

## Pull requests and files

**PRs** uses the dashboard host's authenticated GitHub CLI. Link a PR to this session or look up a number. **Watch while open** checks every two minutes when visible. A reported blocker can be a failing or pending check, missing review, requested change, draft or conflict. **Draft investigation** prepares a prompt. The panel never merges, pushes or posts to GitHub.

**Editor** searches tracked text files in a known local Git repository on macOS or Linux. Save writes to disk without staging. Hidden paths, symlinks, hard links, binary data and files above 512 KiB are excluded. If an agent edited the file since you opened it, copy your draft before reloading.

## Optional Mac tools

For a system-wide shortcut, run `swift scripts/desktop-tools/QuickTask.swift` on macOS. Pass your HTTPS dashboard address as an argument for a remote dashboard. While the helper runs, Control + Option + Command + J opens the project picker. Nothing is sent until you submit. Quit the helper to unregister the shortcut. You can also bookmark `/?quick-task=1` on any dashboard.

**Artifacts → iOS simulator** lists booted iOS devices on a Mac with Xcode. Select one to capture its screen. For a dashboard running elsewhere, set `CCC_SIMULATOR_HOST` in the dashboard environment to an SSH alias for your Mac and restart the dashboard. This gives dashboard users access to simulator screenshots on that Mac. Access is off by default on non-Mac hosts. Capture never boots a device or records your desktop.

## Moving between Files, Editor and Artifacts

Choose **Edit** on a session file or its preview to open the same path in **Editor**. The repository search button under **Files** carries over your search. Editor lists session matches and unsaved drafts first. **Session files** returns to the list. **Resume** reopens a draft, including its original conflict check. Drafts stay in memory while you switch tools or sessions and are lost on reload.

Use **Save file** or Command/Ctrl+S for supported tracked files. **Edit copy** uses the existing session viewer for supported documents outside the repository. When a document can only be previewed, **Download copy** keeps your edits without changing the original. **Add to chat** inserts the file path and any selected text into the current draft.

**Artifacts** collects Claude artifact links and previewable session files. Preview the current editor buffer, select an element for feedback or use **Save version** for a browser-local snapshot. This is separate from saving the file. In **Side chat** and **Quick task**, you can include session paths or the linked PR in the editable context before sending.
