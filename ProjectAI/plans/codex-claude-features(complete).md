# Plan for Implementing Codex (OpenAI) and Claude Code Mechanics in Godot Codex

## Project Overview

**Godot Codex** — a desktop application (FastAPI + PyWebView) for multi-agent AI assistance in Godot project development. It is currently a UI wrapper without real LLM API integration and without the key mechanics that make Codex and Claude Code powerful tools.

### Critical Issues in Current Code
- [`markdownToHtml()`](web/script.js:37) duplicated 3 times (lines 37, 104, 170)
- No real LLM API call — WebSocket only relays messages between clients
- No command execution sandbox
- No diff/patch mechanism — [`apply_code()`](main.py:453) overwrites the entire file
- No project context management (analogous to CLAUDE.md / CODEX_HOME)

---

## Target System Architecture

```mermaid
graph TB
    subgraph UI[Frontend - web/script.js]
        Chat[Chat Interface]
        DiffViewer[Diff Viewer]
        TermPanel[Terminal Panel]
        ApprovalBar[Approval Bar]
        ContextMgr[Context Manager UI]
        FileTree[File Tree + Search]
    end

    subgraph API[FastAPI Backend - main.py]
        SessionAPI[Session API]
        LLMRouter[LLM Router]
        ToolEngine[Tool Engine]
        Sandbox[Sandbox Manager]
        DiffEngine[Diff/Patch Engine]
        ContextService[Context Service]
        HistoryService[History/Undo Service]
    end

    subgraph LLM[LLM Providers]
        OpenAI[OpenAI API]
        Anthropic[Anthropic API]
        Custom[Custom Endpoints]
    end

    subgraph FS[File System Layer]
        ProjectDir[Project Directory]
        CodexDir[.codex/ metadata]
        Snapshots[.codex/snapshots/]
        CodexMD[CODEX.md]
    end

    Chat -->|WebSocket| LLMRouter
    Chat -->|REST| SessionAPI
    ApprovalBar -->|REST| ToolEngine
    DiffViewer -->|REST| DiffEngine
    TermPanel -->|WebSocket| Sandbox
    ContextMgr -->|REST| ContextService
    FileTree -->|REST| SessionAPI

    LLMRouter -->|Streaming| OpenAI
    LLMRouter -->|Streaming| Anthropic
    LLMRouter -->|Streaming| Custom

    LLMRouter -->|Tool Calls| ToolEngine
    ToolEngine -->|Execute| Sandbox
    ToolEngine -->|Apply| DiffEngine
    ToolEngine -->|Read/Write| FS

    DiffEngine -->|Snapshots| Snapshots
    ContextService -->|Read| CodexMD
    HistoryService -->|Snapshots| Snapshots
```

---

## Implementation Phases

### Phase 1: LLM Connection Infrastructure — Streaming API Client

**Goal:** Real connection to OpenAI/Anthropic API with streaming output.

**What Codex and Claude Code do:**
- Codex uses OpenAI Responses API with streaming, supports function calling
- Claude Code uses Anthropic Messages API with streaming and tool_use blocks

**Tasks:**
1. Create `llm_client.py` — unified client for OpenAI and Anthropic
2. Implement streaming via Server-Sent Events (SSE) over WebSocket
3. Add function calling / tool_use support in each provider's format
4. Implement request routing to the appropriate provider based on agent configuration
5. Update WebSocket handler to proxy streaming responses from LLM

**New files:**
- `llm_client.py` — abstract base class + implementations for OpenAI and Anthropic
- `llm_router.py` — request routing to the appropriate provider

**Modified files:**
- [`main.py`](main.py:471) — WebSocket endpoint: call LLM instead of simple relay
- [`web/script.js`](web/script.js:733) — `connectWebSocket()`: handle streaming tokens
- [`requirements.txt`](requirements.txt:1) — add `openai`, `anthropic`, `httpx`

**Streaming response data model:**
```json
{
  "type": "token" | "tool_call" | "tool_result" | "done" | "error",
  "agent": "Claude",
  "content": "...",
  "tool_call": { "name": "read_file", "args": { "path": "..." } },
  "tool_result": { "output": "..." }
}
```

---

### Phase 2: Tool Use / Function Calling — Agent Tools

**Goal:** Agents receive tools for interacting with the file system and project.

**What Codex and Claude Code do:**
- Codex: `shell`, `text_editor` (create, delete, edit, read, search)
- Claude Code: `Read`, `Write`, `Edit`, `Bash`, `Glob`, `Grep`, `LS`, `TodoRead`, `TodoWrite`

**Tasks:**
1. Create tool registry `tool_registry.py`
2. Implement basic tools:
   - `read_file` — read file with line range specification
   - `write_file` — create/overwrite file
   - `edit_file` — targeted editing (search/replace blocks)
   - `list_directory` — directory listing
   - `search_files` — regex search (grep analog)
   - `glob_files` — file search by pattern
   - `run_command` — shell command execution (with restrictions)
3. Define JSON schemas for OpenAI function calling and Anthropic tool_use
4. Implement agent loop: LLM → tool_call → execute → tool_result → LLM

**New files:**
- `tool_registry.py` — registry and base tool class
- `tools/` — directory with tool implementations
  - `tools/file_tools.py` — read_file, write_file, edit_file, list_directory
  - `tools/search_tools.py` — search_files, glob_files
  - `tools/shell_tools.py` — run_command

**Tool schema example:**
```python
{
    "name": "edit_file",
    "description": "Make targeted edits to a file using search/replace blocks",
    "parameters": {
        "type": "object",
        "properties": {
            "file_path": { "type": "string" },
            "search": { "type": "string", "description": "Exact content to find" },
            "replace": { "type": "string", "description": "New content to replace with" }
        },
        "required": ["file_path", "search", "replace"]
    }
}
```

---

### Phase 3: Sandboxed Execution — Safe Command Execution

**Goal:** Safe shell command execution with restrictions and timeouts.

**What Codex and Claude Code do:**
- Codex: full Docker isolation with network restrictions
- Claude Code: execution in user context with confirmation request

**Tasks:**
1. Create `sandbox.py` — safe command execution manager
2. Implement restrictions:
   - Execution timeout (default 30 sec)
   - Blocking dangerous commands (`rm -rf /`, `sudo`, disk formatting, etc.)
   - Memory limit (optional)
   - Network command blocking (optional)
3. Implement execution via `subprocess` with stdout/stderr capture
4. Add configurable command whitelist/blacklist
5. Save command execution logs to `.codex/logs/`

**New files:**
- `sandbox.py` — sandbox manager

**Data model:**
```python
class SandboxConfig(BaseModel):
    timeout: int = 30
    max_output_bytes: int = 100_000
    blocked_commands: List[str] = ["rm -rf /", "sudo", "mkfs", "dd if="]
    allowed_paths: List[str] = []  # empty = only project_path
    network_enabled: bool = False
```

---

### Phase 4: Approval Mode — Action Confirmation Modes

**Goal:** User controls which actions the agent can perform automatically.

**What Codex and Claude Code do:**
- Codex: 3 modes — Suggest (suggestions only), Auto-edit (auto file editing), Full-auto (everything automatic)
- Claude Code: each action requests confirmation, can approve permanently

**Tasks:**
1. Define 3 approval modes:
   - **Suggest** — agent only suggests changes, user applies manually
   - **Auto-edit** — agent automatically edits files, but asks before shell commands
   - **Full-auto** — agent executes everything automatically (with logging)
2. Create API for managing modes
3. Implement UI approval bar — panel with Approve / Reject / Approve All buttons
4. Add pending actions queue awaiting confirmation
5. Save user choice for specific action types

**New files:**
- `approval.py` — approval manager

**Modified files:**
- [`web/index.html`](web/index.html:69) — add approval bar to chat-form
- [`web/script.js`](web/script.js:706) — handle pending actions
- [`web/style.css`](web/style.css:661) — approval bar styles

**Data model:**
```python
class ApprovalMode(str, Enum):
    SUGGEST = "suggest"
    AUTO_EDIT = "auto_edit"
    FULL_AUTO = "full_auto"

class PendingAction(BaseModel):
    id: str
    action_type: str  # "file_edit", "shell_command", "file_create", "file_delete"
    description: str
    details: Dict  # file_path, diff, command, etc.
    agent: str
    status: str  # "pending", "approved", "rejected"
```

---

### Phase 5: Diff/Patch — Change Application with Preview

**Goal:** Apply changes to files via diff/patch with visual preview before application.

**What Codex and Claude Code do:**
- Codex: applies patches via text_editor tool
- Claude Code: shows diff before applying, supports undo via git

**Tasks:**
1. Create `diff_engine.py` — diff/patch engine
2. Implement unified diff creation for any changes
3. Implement patch application to file
4. Create snapshot system — save file state before change
5. Implement visual diff viewer in UI (side-by-side or inline)
6. Replace current [`apply_code()`](main.py:453) with new diff-based mechanism

**New files:**
- `diff_engine.py` — diff/patch creation and application

**Modified files:**
- [`main.py`](main.py:453) — replace `apply_code()` with diff-based approach
- [`web/index.html`](web/index.html) — add diff viewer panel
- [`web/script.js`](web/script.js) — diff rendering, Apply/Reject buttons
- [`web/style.css`](web/style.css) — diff viewer styles

**Snapshot format:**
```
.codex/snapshots/{session_id}/{timestamp}_{file_hash}.json
{
    "file_path": "...",
    "before": "content before change",
    "after": "content after change",
    "diff": "unified diff",
    "timestamp": "...",
    "agent": "..."
}
```

---

### Phase 6: Context Management — CODEX.md and Context Control

**Goal:** Automatic project context management for more accurate AI responses.

**What Codex and Claude Code do:**
- Codex: uses CODEX_HOME, loads instructions from repository
- Claude Code: reads CLAUDE.md from project root, supports .claude/ directory

**Tasks:**
1. Introduce `CODEX.md` — project instructions file in root (analogous to CLAUDE.md)
2. Automatically load CODEX.md when opening a project
3. Add UI for editing CODEX.md
4. Implement automatic context:
   - Project file list
   - CODEX.md content
   - Recent changes (git log if available)
   - Project structure
5. Add context file management — select files for inclusion in context
6. Implement token counting for context size control

**New files:**
- `context_service.py` — context management service

**Modified files:**
- [`main.py`](main.py:431) — extend `/api/files/context`
- [`web/index.html`](web/index.html) — add context panel and CODEX.md editor
- [`web/script.js`](web/script.js) — context management UI

**CODEX.md template:**
```markdown
# Project: {name}

## Architecture
{architecture description}

## Conventions
- GDScript style guide
- Naming conventions
- File organization

## Current Focus
{current tasks}
```

---

### Phase 7: Command History / Undo — Change History and Rollback

**Goal:** Ability to roll back any changes made by agents.

**What Codex and Claude Code do:**
- Codex: git-based undo, each step is committed
- Claude Code: similar, undo via git or snapshots

**Tasks:**
1. Create `history_service.py` — change history service
2. Save snapshots before each file change
3. Implement undo for individual changes
4. Implement undo for entire session (rollback to start)
5. Add UI for viewing change history
6. Optional: git integration for undo via `git checkout`

**New files:**
- `history_service.py` — history and undo service

**Modified files:**
- [`main.py`](main.py) — add API endpoints: `/api/history/list`, `/api/history/undo/{action_id}`
- [`web/index.html`](web/index.html) — add history panel
- [`web/script.js`](web/script.js) — history UI

---

### Phase 8: Multi-file Edits — Batch File Changes

**Goal:** Agent can propose and apply changes to multiple files simultaneously.

**What Codex and Claude Code do:**
- Codex: multiple tool_calls in one response
- Claude Code: multiple tool_use blocks, parallel execution

**Tasks:**
1. Extend tool calling to support multiple calls in one response
2. Implement batch change application with atomicity (all or nothing)
3. Add UI for viewing and confirming batch changes
4. Implement grouping of related changes

**Modified files:**
- `llm_client.py` — handle multiple tool_calls
- `tool_registry.py` — batch execution
- [`web/script.js`](web/script.js) — batch changes UI

---

### Phase 9: Terminal/Shell Integration — Terminal Integration

**Goal:** Built-in terminal for executing commands and viewing results.

**What Codex and Claude Code do:**
- Codex: built-in terminal in sandbox
- Claude Code: bash command execution with output in interface

**Tasks:**
1. Create WebSocket-based terminal (pty) for interactive command execution
2. Implement real-time stdout/stderr output
3. Add support for long-running processes (servers, watch modes)
4. Integrate with approval mode — request confirmation before execution
5. Add executed command history

**New files:**
- `terminal_service.py` — terminal service

**Modified files:**
- [`main.py`](main.py) — add WebSocket endpoint `/terminal`
- [`web/index.html`](web/index.html) — add terminal panel
- [`web/script.js`](web/script.js) — xterm.js integration
- [`web/style.css`](web/style.css) — terminal styles
- [`requirements.txt`](requirements.txt) — add `pypiwin32` (Windows PTY)

---

### Phase 10: Codebase Search — Codebase Search

**Goal:** Fast file and content search across the project.

**What Codex and Claude Code do:**
- Codex: search tool with regex
- Claude Code: Glob (file search) + Grep (content search)

**Tasks:**
1. Implement server-side content search (grep)
2. Implement file search by pattern (glob)
3. Add search UI in sidebar
4. Integrate search results into agent context
5. Support regex and plain text search

**New files:**
- `search_service.py` — search service

**Modified files:**
- [`main.py`](main.py) — add API endpoints: `/api/search/grep`, `/api/search/glob`
- [`web/index.html`](web/index.html) — add search bar in sidebar
- [`web/script.js`](web/script.js) — search UI

---

### Phase 11: Refactoring — Fixing Duplication and Bugs

**Goal:** Clean up the codebase before adding new mechanics.

**Tasks:**
1. Remove [`markdownToHtml()`](web/script.js:37) duplication — keep only one implementation (line 170 — last, but without null-check; line 37 — with null-check)
2. Merge into one function with null-check
3. Fix style duplication in [`web/style.css`](web/style.css) — `.message.agent` defined twice (lines 456 and 614), `.message.user` twice (lines 466 and 619), `.apply-button` twice (lines 532 and 645)
4. Remove unused `#code-section` and `#code-display` from CSS (not in HTML)
5. Add `display: flex` to `#code-display` or remove if not used

---

### Phase 12: UI Updates for New Mechanics

**Goal:** Update the interface to support all new mechanics.

**Tasks:**
1. Add approval bar to chat section (Approve/Reject/Mode switcher)
2. Add diff viewer panel (inline/side-by-side)
3. Add terminal panel (collapsible, at bottom of screen)
4. Add search bar in sidebar
5. Add context panel (CODEX.md editor, context files)
6. Add change history panel
7. Update chat-input — add mode indicator, toggle button
8. Add streaming indicator (animation during response generation)

**Updated UI layout:**

```mermaid
graph TB
    subgraph Layout[Main Layout]
        Sidebar[Sidebar: Files + Search + Sessions + Context]
        Main[Main Area]
    end

    subgraph Main[Main Area]
        Tabs[Session Tabs]
        Chat[Chat with Streaming + Tool Call Display]
        ApprovalBar[Approval Bar: Suggest/Auto-edit/Full-auto]
        DiffPanel[Diff Viewer Panel - collapsible]
    end

    subgraph Bottom[Bottom Panel - collapsible]
        Terminal[Terminal]
        History[History Panel]
    end
```

---

## Implementation Order (Priorities)

```mermaid
graph LR
    P11[Phase 11: Refactoring] --> P1[Phase 1: LLM Streaming]
    P1 --> P2[Phase 2: Tool Use]
    P2 --> P3[Phase 3: Sandbox]
    P2 --> P4[Phase 4: Approval Mode]
    P2 --> P5[Phase 5: Diff/Patch]
    P2 --> P6[Phase 6: Context Mgmt]
    P5 --> P7[Phase 7: History/Undo]
    P3 --> P9[Phase 9: Terminal]
    P2 --> P8[Phase 8: Multi-file]
    P2 --> P10[Phase 10: Search]
    P4 --> P12[Phase 12: UI Updates]
    P5 --> P12
    P9 --> P12
    P10 --> P12
    P6 --> P12
    P7 --> P12
```

**Recommended order:**
1. **Phase 11** (refactoring) — clean code first
2. **Phase 1** (LLM streaming) — nothing works without this
3. **Phase 2** (tool use) — foundation for all other mechanics
4. **Phase 4** (approval mode) — safety before functionality
5. **Phase 5** (diff/patch) — correct change application
6. **Phase 6** (context management) — AI response quality
7. **Phase 3** (sandbox) — shell command safety
8. **Phase 10** (search) — useful for agent and user
9. **Phase 7** (history/undo) — change safety
10. **Phase 8** (multi-file) — productivity
11. **Phase 9** (terminal) — final integration
12. **Phase 12** (UI) — interface polish

---

## New Dependencies

```
# requirements.txt additions
openai>=1.30.0
anthropic>=0.25.0
httpx>=0.27.0
tiktoken>=0.7.0          # token counting for context
unidiff>=0.7.5           # unified diff parsing
```

Optional for terminal:
```
pypiwin32>=306           # Windows PTY support
```

---

## File Structure After Implementation

```
ProjectAI/
├── main.py                  # FastAPI app (extended)
├── run_app.py               # PyWebView launcher (unchanged)
├── llm_client.py            # LLM streaming client
├── llm_router.py            # Provider routing
├── tool_registry.py         # Tool registry
├── sandbox.py               # Sandbox manager
├── approval.py              # Approval manager
├── diff_engine.py           # Diff/Patch engine
├── context_service.py       # Context management
├── history_service.py       # History and undo
├── search_service.py        # Codebase search
├── terminal_service.py      # Terminal
├── tools/
│   ├── __init__.py
│   ├── file_tools.py        # read_file, write_file, edit_file, list_directory
│   ├── search_tools.py      # search_files, glob_files
│   └── shell_tools.py       # run_command
├── global_config.json
├── requirements.txt
├── web/
│   ├── index.html           # Updated UI
│   ├── script.js            # Updated logic
│   └── style.css            # Updated styles
└── plans/
    └── codex-claude-features.md
```
