# Settings Overhaul Plan — Roo Code Style

## Overview

Redesign the Godot Codex settings system to be more comprehensive like Roo Code, with proper tabbed navigation, topics support, and granular session/project settings. Remove all hardcoded Sonnet, GPT, and Opus model references.

---

## Current State Analysis

### What Exists Now
- **Settings Modal** in [`index.html`](web/index.html:99) — only 2 tabs: "Project" and "Session"
- **Project tab** — only has Models section (nickname, model_name, endpoint, api_key per row)
- **Session tab** — only has session name + default model dropdown
- **Backend** [`main.py`](main.py:1110) — hardcodes 3 default agents: `Claude`, `Sonnet`, `GPT-4`
- **Frontend** [`script.js`](web/script.js:324) — hardcodes `selectedAgents = ['Claude', 'Sonnet', 'GPT-4']`
- **global_config.json** — stores `models` array, `api_keys`, `recent_projects`, `session_cache`
- **No topics system** exists at all
- **No project-level settings** beyond models (no project name, description, language, etc.)
- **No session-level settings** beyond name and defaultModel

### What Needs to Be Removed
- Hardcoded `Sonnet` agent in [`main.py`](main.py:1111) and [`script.js`](web/script.js:324)
- Hardcoded `GPT-4` agent in [`main.py`](main.py:1111) and [`script.js`](web/script.js:324)
- Hardcoded `Claude` agent (Opus) in [`main.py`](main.py:1111) and [`script.js`](web/script.js:324)
- The model mapping `claude-opus` / `sonnet` / `gpt-4` in [`main.py`](main.py:1115)

---

## New Settings Architecture

### Settings Modal Tabs (5 tabs)

```mermaid
graph TD
    A[Settings Modal] --> B[General]
    A --> C[Models]
    A --> D[Topics]
    A --> E[Session]
    A --> F[Project]
    B --> B1[Theme - Dark/Light]
    B --> B2[Language - en/pt/etc]
    B --> B3[Default Approval Mode]
    B --> B4[Auto-save interval]
    C --> C1[Model cards with full config]
    C --> C2[Add/Remove/Edit models]
    C --> C3[Set default model]
    D --> D1[Topic cards]
    D --> D2[Add/Remove/Edit topics]
    D --> D3[Assign topics to session]
    E --> E1[Session name]
    E --> E2[Session model override]
    E --> E3[Session topics]
    E --> E4[Session system prompt]
    E --> E5[Session approval mode]
    E --> E6[Session temperature]
    E --> E7[Session max tokens]
    F --> F1[Project name]
    F --> F2[Project description]
    F --> F3[Project language/framework]
    F --> F4[Project default model]
    F --> F5[Project ignore patterns]
    F --> F6[Project system prompt prefix]
```

### 1. General Tab

| Setting | Type | Storage | Default |
|---------|------|---------|---------|
| Theme | select: dark/light | global_config | dark |
| Language | select: en/pt/es | global_config | en |
| Default Approval Mode | select: suggest/auto_edit/full_auto | global_config | suggest |
| Auto-save Interval | number (seconds) | global_config | 30 |

### 2. Models Tab (enhanced)

Each model card now has:
- **Nickname** — display name
- **Model Name** — e.g. `glm-5.1`, `deepseek-r1`
- **Endpoint URL** — API base URL
- **API Key** — password field
- **Provider Type** — select: `openai_compatible` / `anthropic` / `custom`
- **Temperature** — number 0.0-2.0, default 0.7
- **Max Tokens** — number, default 4096
- **Is Default** — checkbox to mark as the project default model

### 3. Topics Tab (NEW)

Topics are reusable conversation themes/contexts that can be assigned to sessions.

Each topic has:
- **Name** — e.g. "Architecture Review", "Bug Fix", "Refactoring"
- **Description** — short description of the topic purpose
- **System Prompt** — prepended to the system prompt when topic is active
- **Color** — hex color for visual identification
- **Icon** — emoji or icon identifier

Topics are stored in `global_config.json` under a `topics` key and can also be overridden per-project in `.codex/project_settings.json`.

### 4. Session Tab (enhanced)

| Setting | Type | Storage | Default |
|---------|------|---------|---------|
| Session Name | text | session file | "Session N" |
| Model Override | select from models | session file | project default |
| Topics | multi-select from topics | session file | [] |
| System Prompt | textarea | session file | "" |
| Approval Mode | select | session file | project default |
| Temperature | number 0.0-2.0 | session file | model default |
| Max Tokens | number | session file | model default |
| Context Files Limit | number | session file | 20 |

### 5. Project Tab (enhanced)

| Setting | Type | Storage | Default |
|---------|------|---------|---------|
| Project Name | text | .codex/project_settings.json | folder name |
| Description | textarea | .codex/project_settings.json | "" |
| Language/Framework | select: gdscript/csharp/both | .codex/project_settings.json | gdscript |
| Default Model | select from models | .codex/project_settings.json | global default |
| Default Topics | multi-select | .codex/project_settings.json | [] |
| Ignore Patterns | textarea (one per line) | .codex/project_settings.json | .godot,.git,... |
| System Prompt Prefix | textarea | .codex/project_settings.json | "" |

---

## Data Model Changes

### global_config.json (new structure)

```json
{
  "recent_projects": [],
  "api_keys": {},
  "session_cache": {
    "max_size": 100,
    "ttl": 1800
  },
  "models": [
    {
      "nickname": "GLM 5.1",
      "model_name": "glm-5.1",
      "endpoint": "https://integrate.api.nvidia.com/v1",
      "api_key": "...",
      "provider_type": "openai_compatible",
      "temperature": 0.7,
      "max_tokens": 4096,
      "is_default": true
    }
  ],
  "topics": [
    {
      "id": "uuid",
      "name": "Architecture Review",
      "description": "Focus on system architecture and design patterns",
      "system_prompt": "Focus your analysis on architectural decisions...",
      "color": "#4ec9b0",
      "icon": "🏗️"
    }
  ],
  "general": {
    "theme": "dark",
    "language": "en",
    "default_approval_mode": "suggest",
    "autosave_interval": 30
  }
}
```

### .codex/project_settings.json (new file)

```json
{
  "project_name": "My Game",
  "description": "A 2D top-down game",
  "language": "gdscript",
  "default_model": "GLM 5.1",
  "default_topics": [],
  "ignore_patterns": [".godot", ".git", "addons", "__pycache__"],
  "system_prompt_prefix": ""
}
```

### Session file (enhanced)

```json
{
  "session_id": "uuid",
  "project_path": "...",
  "name": "Session 1",
  "defaultModel": "GLM 5.1",
  "topics": [],
  "system_prompt": "",
  "approval_mode": "suggest",
  "temperature": 0.7,
  "max_tokens": 4096,
  "context_files_limit": 20,
  "messages": [],
  "context_files": []
}
```

---

## Backend API Changes (main.py)

### New Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/settings/general` | Get general settings |
| POST | `/api/settings/general` | Save general settings |
| GET | `/api/settings/topics` | Get all topics |
| POST | `/api/settings/topics` | Save all topics |
| POST | `/api/settings/topics/add` | Add a single topic |
| DELETE | `/api/settings/topics/{topic_id}` | Delete a topic |
| GET | `/api/settings/project` | Get project settings (requires project_path) |
| POST | `/api/settings/project` | Save project settings (requires project_path) |

### Modified Endpoints

| Method | Path | Change |
|--------|------|-------|
| PATCH | `/api/sessions/{session_id}` | Accept additional fields: topics, system_prompt, approval_mode, temperature, max_tokens, context_files_limit |
| POST | `/api/projects` | Accept additional session fields: topics, system_prompt, approval_mode, temperature, max_tokens |

### Pydantic Model Changes

- **ModelConfig** — add `provider_type`, `temperature`, `max_tokens`, `is_default` fields
- **SessionCreate** — add `topics`, `system_prompt`, `approval_mode`, `temperature`, `max_tokens` fields
- **SessionUpdate** — add `topics`, `system_prompt`, `approval_mode`, `temperature`, `max_tokens`, `context_files_limit` fields
- **New**: `TopicConfig` pydantic model
- **New**: `GeneralSettings` pydantic model
- **New**: `ProjectSettings` pydantic model

### Remove Default Agents

Delete the hardcoded default agents block at [`main.py:1110-1118`](main.py:1110):

```python
# REMOVE THIS ENTIRELY:
default_agents = ["Claude", "Sonnet", "GPT-4"]
for agent in default_agents:
    agents[agent] = AgentConfig(...)
```

Instead, agents should be dynamically created from the models configured in `global_config.json`. Each model becomes its own agent with the model's nickname as the agent name.

---

## Frontend Changes

### index.html — Settings Modal Restructure

Replace the current 2-tab settings modal with a 5-tab version:

```html
<div id="settings-modal" class="modal">
  <div class="modal-content settings-modal-wide">
    <span class="close-btn">&times;</span>
    <h2>Settings</h2>
    <div class="settings-tabs">
      <button class="settings-tab active" data-tab="general">General</button>
      <button class="settings-tab" data-tab="models">Models</button>
      <button class="settings-tab" data-tab="topics">Topics</button>
      <button class="settings-tab" data-tab="session">Session</button>
      <button class="settings-tab" data-tab="project">Project</button>
    </div>
    <!-- 5 panel divs, one per tab -->
  </div>
</div>
```

### script.js — Key Changes

1. **Remove hardcoded agents** — Change [`selectedAgents = ['Claude', 'Sonnet', 'GPT-4']`](web/script.js:324) to dynamically load from configured models
2. **Add topics CRUD** — `createTopicRow()`, `renderTopicSettings()`, `saveTopics()`
3. **Add general settings** — `loadGeneralSettings()`, `saveGeneralSettings()`
4. **Add project settings** — `loadProjectSettings()`, `saveProjectSettings()`
5. **Enhance session settings** — Add topics multi-select, system prompt, approval mode, temperature, max tokens
6. **Enhance model row** — Add provider_type select, temperature, max_tokens, is_default checkbox
7. **Dynamic agent checkboxes** — Generate from model configs instead of hardcoded list

### style.css — New Styles

- `.settings-modal-wide` — wider modal to accommodate more settings
- `.topic-card` — styled card for each topic with color indicator
- `.topic-icon-picker` — emoji picker for topic icons
- `.settings-group` — grouping for related settings within a tab
- `.multi-select` — custom multi-select for topics assignment
- `.range-input` — styled range slider for temperature
- Enhanced `.model-row` — accommodate new fields

---

## Implementation Order

1. **global_config.json** — Update structure, remove old models, add topics and general
2. **main.py** — Remove default agents, add new Pydantic models, add new API endpoints, update session create/update
3. **web/index.html** — Restructure settings modal with 5 tabs and all form fields
4. **web/script.js** — Implement all new settings logic, remove hardcoded agents, add topics CRUD
5. **web/style.css** — Style all new components

---

## Mermaid: Settings Data Flow

```mermaid
graph LR
    subgraph Frontend
        SM[Settings Modal]
        GT[General Tab]
        MT[Models Tab]
        TT[Topics Tab]
        ST[Session Tab]
        PT[Project Tab]
    end

    subgraph Backend API
        G[/api/settings/general]
        M[/api/settings/models]
        T[/api/settings/topics]
        P[/api/settings/project]
        S[/api/sessions/id]
    end

    subgraph Storage
        GC[global_config.json]
        PS[.codex/project_settings.json]
        SF[.codex/sessions/id.json]
    end

    GT --> G --> GC
    MT --> M --> GC
    TT --> T --> GC
    PT --> P --> PS
    ST --> S --> SF

    SM --- GT
    SM --- MT
    SM --- TT
    SM --- ST
    SM --- PT
```

---

## Mermaid: Session Creation with Settings

```mermaid
sequenceDiagram
    participant U as User
    participant FE as Frontend
    participant BE as Backend
    participant FS as File System

    U->>FE: Click + New Session
    FE->>BE: POST /api/projects
    Note right of FE: body includes: name, model, topics, system_prompt, approval_mode, temperature, max_tokens
    BE->>FS: Create .codex/sessions/uuid.json
    BE->>FS: Create .codex/agents/ from models
    BE-->>FE: Return session_id
    FE->>FE: Add session tab, render UI
    FE->>BE: Connect WebSocket
```
