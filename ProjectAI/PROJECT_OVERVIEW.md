# Godot Codex - AI-Powered Development Assistant

## Overview

Godot Codex is a desktop application designed to assist developers working with Godot Engine projects by providing an AI-powered coding assistant interface. It combines a FastAPI backend with a pywebview frontend to deliver a seamless experience that integrates large language models (LLMs) with project context, file operations, and collaborative agent workflows.

## Key Features

### 1. Multi-Agent LLM Interface
- Interact with multiple AI agents (Claude, Sonnet, GPT-4, and custom models)
- Each agent can be configured with different models, API keys, and system prompts
- Agents collaborate in a team-like environment where they can critique and improve each other's suggestions

### 2. Streaming LLM Responses
- Real-time token-by-token streaming from LLM providers (OpenAI, Anthropic)
- Support for function calling and tool use during streaming
- Partial response display for immediate feedback

### 3. Tool Use & Function Calling
Agents have access to a comprehensive set of tools:
- **File Operations**: read_file, write_file, edit_file (search/replace), list_directory
- **Shell Commands**: run_command (with security sandboxing)
- **Search**: grep_search (content search), glob_search (file pattern matching)
- **Context Management**: Add files to session context for improved LLM awareness

### 4. Approval Modes
Control how agents interact with your project:
- **Suggest**: Agents only propose changes; user applies manually
- **Auto-edit**: Agents automatically apply file edits but request approval for shell commands
- **Full-auto**: Agents execute all actions automatically (use with caution)

### 5. Diff/Patch System with Snapshots
- All file changes are stored as snapshots for easy review and undo
- Visual diff preview before applying changes
- One-click undo/redo functionality
- Snapshots stored in `.codex/snapshots/`

### 6. Context Management
- Automatic loading of `CODEX.md` project documentation (similar to CLAUDE.md)
- Project structure awareness
- Session-specific context files
- Token counting to manage context window limits

### 7. History & Undo
- Complete history of all actions performed by agents
- Undo/redo capabilities for file changes via snapshot restoration
- Action history stored in `.codex/history/`

### 8. Integrated Terminal
- Full-featured terminal embedded in the interface
- Secure execution with sandboxing restrictions
- Real-time output streaming

### 9. Codebase Search
- Fast content search (grep-like) with regex support
- File pattern search (glob-like)
- Results include context lines for better understanding

### 10. Session Management
- Create, save, export, and import sessions
- Recent projects tracking
- Session-specific agent configurations and model preferences

## Architecture

### Backend (FastAPI)
- `main.py`: Core application with WebSocket endpoints for real-time communication
- Modular service architecture:
  - LLM routing and streaming (`llm_router.py`, `llm_client.py`)
  - Tool system (`tool_registry.py`, `tools/`)
  - Sandboxed command execution (`sandbox.py`)
  - Approval management (`approval.py`)
  - Diff/patch engine (`diff_engine.py`)
  - Context service (`context_service.py`)
  - History service (`history_service.py`)
  - Search service (`search_service.py`)
  - Terminal service (`terminal_service.py`)

### Frontend (pywebview + HTML/CSS/JS)
- `web/index.html`: Main application structure
- `web/script.js`: UI logic, WebSocket communication, and component rendering
- `web/style.css`: VS Code-inspired dark theme UI
- Modular UI components for chat, file tree, settings, etc.

## Project Structure
```
Godot Codex/
├── main.py                  # FastAPI backend
├── run_app.py               # pywebview launcher
├── llm_client.py            # LLM provider abstractions
├── llm_router.py            # Request routing to providers
├── tool_registry.py         # Tool management
├── approval.py              # Approval mode system
├── diff_engine.py           # Diff/patch and snapshots
├── context_service.py       # CODEX.md and context handling
├── history_service.py       # History and undo/redo
├── search_service.py        # File and content search
├── terminal_service.py      # Integrated terminal
├── tools/                   # Individual tool implementations
│   ├── file_tools.py
│   └── shell_tools.py
├── global_config.json       # API keys, recent projects, model configs
├── requirements.txt         # Python dependencies
├── PROJECT_OVERVIEW.md      # This file
├── plans/
│   └── codex-claude-features.md  # Detailed implementation plan
└── web/
    ├── index.html           # Main UI
    ├── script.js            # Frontend logic
    └── style.css            # Styling
```

## Getting Started

### Prerequisites
- Python 3.8+
- Git (for cloning)
- API keys for desired LLM providers (OpenAI, Anthropic, etc.)

### Installation
1. Clone the repository:
   ```bash
   git clone <repository-url>
   cd "Godot Codex"
   ```

2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

3. Configure API keys:
   - Edit `global_config.json` to add your API keys
   - Or use the Settings UI in the application

### Running the Application
```bash
python run_app.py
```

This will launch the pywebview window connected to the local FastAPI server.

## Extending the System

### Adding New LLM Providers
1. Create a new class in `llm_client.py` inheriting from `BaseLLMClient`
2. Implement the `chat_completion` and `count_tokens` methods
3. Add the provider to the `create_llm_client` factory function
4. Register the provider in the UI model settings

### Adding New Tools
1. Create a new class inheriting from `BaseTool` in the `tools/` directory
2. Implement the `execute` and `get_schema` methods
3. Register the tool in the appropriate registration function (e.g., `register_file_tools`)
4. Import and call the registration in `main.py` during startup

### Customizing the UI
- Modify `web/index.html` for structural changes
- Update `web/script.js` for logic and event handling
- Edit `web/style.css` for styling adjustments

## Data Storage
All project-specific data is stored in a `.codex` directory within each project:
- `.codex/sessions/` - Session JSON files
- `.codex/snapshots/` - File change snapshots for undo/redo
- `.codex/history/` - Action history logs
- `.codex/logs/` - Agent diary logs (if enabled)
- `CODEX.md` - Project documentation file (in project root)

## Security Considerations
- Sandboxed command execution with blocked dangerous commands
- Path restriction to prevent directory traversal attacks
- Input validation and sanitization for all user-provided data
- API keys stored only in `global_config.json` (consider using environment variables for production)

## Continuing Development on Another Device

To continue working on this project on another device:

1. **Copy the entire project directory** to the new device
2. **Ensure Python 3.8+ is installed**
3. **Recreate the virtual environment** (if used) and install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
4. **Copy your `global_config.json`** (contains API keys and configurations) or reconfigure API keys in the Settings UI
5. **Run the application** with `python run_app.py`

All project-specific data (sessions, snapshots, history) is stored alongside each Godot project in its `.codex` directory, so working on different Godot projects will maintain separate data.

## Future Enhancements

### Planned Features
- Git integration for version-controlled snapshots
- Custom agent creation and sharing
- Pre-built agent templates for specific tasks (debugging, refactoring, etc.)
- Enhanced CODEX.md templating and variables
- Performance optimizations for large projects
- Mobile device companion app

### Known Limitations
- Terminal service may have limited functionality on Windows due to PTY constraints
- Large file operations may be slow due to full-file reads/writes
- Context window limits still apply despite token counting and truncation

## License
This project is provided as-is for educational and development purposes. See individual file headers for specific licensing information.

---
*Godot Codex - Empowering Godot developers with AI-assisted development*