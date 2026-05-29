"""Godot Codex API - main entry point"""
import os
import subprocess
import json
import uuid
import asyncio
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Any
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import aiofiles
import aiofiles.os

# Import LLM router
from llm_router import llm_router
from tool_registry import tool_registry
from tools.file_tools import register_file_tools
from tools.shell_tools import register_shell_tools
from approval import approval_manager, ApprovalMode
from diff_engine import init_diff_engine
from context_service import init_context_service
from history_service import init_history_service
from search_service import init_search_service
from terminal_service import get_terminal_manager

# Initialize FastAPI app
app = FastAPI(title="Godot Codex API", version="1.0.0")
app.mount("/static", StaticFiles(directory="web"), name="static")

# Global configuration
PROJECT_ROOT = Path(__file__).absolute().parent
DATA_DIR = PROJECT_ROOT / ".codex"
global_config_path = PROJECT_ROOT / "global_config.json"

# Initialize tool registry with project root
register_file_tools(tool_registry, PROJECT_ROOT)
from tools.shell_tools import register_shell_tools
register_shell_tools(tool_registry, PROJECT_ROOT)

# Initialize diff engine
init_diff_engine(PROJECT_ROOT)

# Initialize context service
init_context_service(PROJECT_ROOT)

# Initialize history service
init_history_service(PROJECT_ROOT)

# Initialize search service
init_search_service(PROJECT_ROOT)

# Terminal service is managed globally, no per-project initialization needed

# Set default approval modes for agents
approval_manager.set_default_mode(ApprovalMode.SUGGEST)
# You can customize per agent if needed
# approval_manager.set_agent_mode("Claude", ApprovalMode.AUTO_EDIT)


# Tool execution endpoint
@app.post("/api/tools/execute")
async def execute_tool(tool_name: str, arguments: Dict[str, Any]):
    """Execute a tool by name with given arguments"""
    try:
        result = await tool_registry.execute_tool(tool_name, **arguments)
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# Approval endpoints
@app.get("/api/approval/pending")
async def get_pending_actions(agent: Optional[str] = None):
    """Get pending actions awaiting approval"""
    actions = approval_manager.get_pending_actions(agent)
    return {
        "pending_actions": [
            {
                "id": action.id,
                "action_type": action.action_type.value,
                "description": action.description,
                "agent": action.agent,
                "details": action.details,
                "created_at": action.created_at,
                "expires_at": action.expires_at
            }
            for action in actions
        ]
    }


@app.post("/api/approval/{action_id}/approve")
async def approve_action(action_id: str):
    """Approve a pending action"""
    success = approval_manager.approve_action(action_id)
    if success:
        return {"status": "approved"}
    else:
        raise HTTPException(status_code=400, detail="Failed to approve action")


@app.post("/api/approval/{action_id}/reject")
async def reject_action(action_id: str):
    """Reject a pending action"""
    success = approval_manager.reject_action(action_id)
    if success:
        return {"status": "rejected"}
    else:
        raise HTTPException(status_code=400, detail="Failed to reject action")


# History/Undo endpoints
@app.get("/api/history/{session_id}")
async def get_history(session_id: str, limit: int = 50, offset: int = 0):
    """Get history for a session"""
    service = get_history_service()
    if not service:
        raise HTTPException(status_code=500, detail="History service not initialized")
    
    history = await service.get_history(session_id, limit=limit, offset=offset)
    return {
        "history": [
            {
                "id": entry.id,
                "action_type": entry.action_type,
                "description": entry.description,
                "agent": entry.agent,
                "timestamp": entry.timestamp,
                "snapshot_id": entry.snapshot_id,
                "data": entry.data
            }
            for entry in history
        ]
    }


@app.post("/api/history/{session_id}/undo")
async def undo_last_action(session_id: str):
    """Undo the last action for a session"""
    service = get_history_service()
    if not service:
        raise HTTPException(status_code=500, detail="History service not initialized")
    
    success = await service.undo_last_action(session_id)
    if success:
        return {"status": "undone"}
    else:
        raise HTTPException(status_code=400, detail="Failed to undo last action")


@app.delete("/api/history/{session_id}")
async def clear_history(session_id: str):
    """Clear history for a session"""
    service = get_history_service()
    if not service:
        raise HTTPException(status_code=500, detail="History service not initialized")
    
    await service.clear_history(session_id)
    return {"status": "cleared"}


# Codebase Search endpoints
@app.post("/api/search/grep")
async def grep_search(pattern: str, path: str = "", extensions: Optional[List[str]] = None,
                     case_sensitive: bool = False, context_lines: int = 2, limit: int = 100):
    """Search for content matching a regex pattern"""
    service = get_search_service()
    if not service:
        raise HTTPException(status_code=500, detail="Search service not initialized")
    
    result = await service.grep_search(
        pattern=pattern,
        path=path,
        extensions=extensions,
        case_sensitive=case_sensitive,
        context_lines=context_lines,
        limit=limit
    )
    return result


@app.post("/api/search/glob")
async def glob_search(pattern: str, path: str = "", limit: int = 100):
    """Search for files matching a glob pattern"""
    service = get_search_service()
    if not service:
        raise HTTPException(status_code=500, detail="Search service not initialized")
    
    result = await service.glob_search(
        pattern=pattern,
        path=path,
        limit=limit
    )
    return result


# Approval Mode endpoint
@app.post("/api/approval/mode")
async def set_approval_mode(mode: str, agent: Optional[str] = None):
    """Set approval mode for an agent or globally"""
    try:
        approval_mode = ApprovalMode(mode.lower())
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid mode")
    
    if agent:
        approval_manager.set_agent_mode(agent, approval_mode)
    else:
        approval_manager.set_default_mode(approval_mode)
    return {"status": "ok"}

# Models
class AgentConfig(BaseModel):
    name: str
    model: str
    api_key: str
    system_prompt: str

class ModelConfig(BaseModel):
    nickname: str
    model_name: str
    endpoint: str
    api_key: str
    provider_type: Optional[str] = "openai_compatible"
    temperature: Optional[float] = 0.7
    max_tokens: Optional[int] = 4096
    is_default: Optional[bool] = False

class TopicConfig(BaseModel):
    id: str
    name: str
    description: Optional[str] = ""
    system_prompt: Optional[str] = ""
    color: Optional[str] = "#4ec9b0"
    icon: Optional[str] = "📝"

class GeneralSettings(BaseModel):
    theme: Optional[str] = "dark"
    language: Optional[str] = "en"
    default_approval_mode: Optional[str] = "suggest"
    autosave_interval: Optional[int] = 30

class ProjectSettings(BaseModel):
    project_name: Optional[str] = ""
    description: Optional[str] = ""
    language: Optional[str] = "gdscript"
    default_model: Optional[str] = ""
    default_topics: Optional[List[str]] = []
    ignore_patterns: Optional[List[str]] = [".godot", ".git", "addons", "__pycache__", "*.pyc"]
    system_prompt_prefix: Optional[str] = ""

class SessionCreate(BaseModel):
    project_path: str
    agents: List[str]
    name: Optional[str] = "Session 1"
    defaultModel: Optional[str] = "default"
    topics: Optional[List[str]] = []
    system_prompt: Optional[str] = ""
    approval_mode: Optional[str] = "suggest"
    temperature: Optional[float] = 0.7
    max_tokens: Optional[int] = 4096

class SessionUpdate(BaseModel):
    name: Optional[str] = None
    defaultModel: Optional[str] = None
    topics: Optional[List[str]] = None
    system_prompt: Optional[str] = None
    approval_mode: Optional[str] = None
    temperature: Optional[float] = None
    max_tokens: Optional[int] = None
    context_files_limit: Optional[int] = None

class SessionMessage(BaseModel):
    role: str
    content: str
    agent: Optional[str] = None

class CodeBlock(BaseModel):
    file_path: str
    code: str
    language: str

class SessionImport(BaseModel):
    project_path: str
    session_data: Dict

# In-memory storage for active sessions and agents
active_sessions: Dict[str, List[WebSocket]] = {}
agents: Dict[str, AgentConfig] = {}

# Load global config
def load_global_config():
    if global_config_path.exists():
        try:
            with open(global_config_path, "r") as f:
                return json.load(f)
        except Exception as e:
            print(f"Error loading global config: {e}")
            return {"recent_projects": [], "api_keys": {}}
    return {"recent_projects": [], "api_keys": {}}

# Save global config
def save_global_config(config: dict):
    try:
        with open(global_config_path, "w") as f:
            json.dump(config, f, indent=2)
    except Exception as e:
        print(f"Error saving global config: {e}")

# Get project-specific path
def get_project_path(project_root: str) -> Path:
    """Return the absolute path to a project's .codex folder."""
    project_path = Path(project_root)
    if not project_path.is_absolute():
        project_path = PROJECT_ROOT / project_path
    return project_path.absolute() / ".codex"

# Write to agent diary
async def write_to_diary(agent_name: str, content: str, project_path: str):
    try:
        project_dir = get_project_path(project_path)
        diary_dir = project_dir / "logs" / agent_name
        diary_dir.mkdir(parents=True, exist_ok=True)
        diary_file = diary_dir / "diary.md"
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        async with aiofiles.open(diary_file, "a", encoding="utf-8") as f:
            await f.write(f"\n\n## {timestamp}\n{content}")
    except Exception as e:
        print(f"Error writing diary: {e}")

# Load agent diary
async def load_agent_diary(agent_name: str, project_path: str) -> str:
    try:
        project_dir = get_project_path(project_path)
        diary_file = project_dir / "logs" / agent_name / "diary.md"
        if diary_file.exists():
            async with aiofiles.open(diary_file, "r", encoding="utf-8") as f:
                return await f.read()
        return ""
    except Exception as e:
        print(f"Error loading diary: {e}")
        return ""

# Root endpoint with HTML UI
@app.get("/", response_class=HTMLResponse)
async def read_root():
    async with aiofiles.open("web/index.html", "r", encoding="utf-8") as f:
        html_content = await f.read()
    return HTMLResponse(content=html_content)

# Project hub endpoints
@app.post("/api/projects")
async def create_project(project: SessionCreate):
    """Create a new session and initialize project data."""
    try:
        session_id = str(uuid.uuid4())
        project_dir = get_project_path(project.project_path)
        project_dir.mkdir(parents=True, exist_ok=True)

        # Initialize agents folder
        agents_dir = project_dir / "agents"
        agents_dir.mkdir(parents=True, exist_ok=True)

        # Save agent configs if they don't exist
        for agent_name in project.agents:
            agent_config_path = agents_dir / f"{agent_name}.json"
            if not agent_config_path.exists():
                config = AgentConfig(
                    name=agent_name,
                    model="default",
                    api_key="",
                    system_prompt="You are an AI coding assistant."
                )
                with open(agent_config_path, "w") as f:
                    json.dump(config.dict(), f, indent=2)

        # Save session
        session_file = project_dir / "sessions" / f"{session_id}.json"
        session_file.parent.mkdir(exist_ok=True)
        initial_data = {
            "session_id": session_id,
            "project_path": project.project_path,
            "agents": project.agents,
            "name": project.name,
            "defaultModel": project.defaultModel,
            "topics": project.topics,
            "system_prompt": project.system_prompt,
            "approval_mode": project.approval_mode,
            "temperature": project.temperature,
            "max_tokens": project.max_tokens,
            "context_files_limit": 20,
            "messages": [],
            "context_files": []
        }
        with open(session_file, "w") as f:
            json.dump(initial_data, f, indent=2)

        # Update recent projects
        config = load_global_config()
        config["recent_projects"].insert(0, project.project_path)
        config["recent_projects"] = list(set(config["recent_projects"]))[:10]
        save_global_config(config)

        return {"session_id": session_id}
    except Exception as e:
        print(f"Error creating project: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/projects/recent")
async def get_recent_projects():
    """Get list of recently opened projects."""
    config = load_global_config()
    return {"projects": config.get("recent_projects", [])}

# Session management

# Per-session file locks to prevent concurrent write corruption
_session_file_locks: Dict[str, asyncio.Lock] = {}

def _get_session_lock(session_file: Path) -> asyncio.Lock:
    """Get or create an asyncio lock for a session file."""
    key = str(session_file.absolute())
    if key not in _session_file_locks:
        _session_file_locks[key] = asyncio.Lock()
    return _session_file_locks[key]


def _find_session_file(session_id: str, project_path: Optional[str] = None) -> Path:
    """Find session file with direct lookup. Raises 404 if not found."""
    if project_path:
        project_dir = get_project_path(project_path)
        candidate = project_dir / "sessions" / f"{session_id}.json"
        if candidate.exists():
            return candidate
    # Fallback to rglob with warning
    for proj_dir in PROJECT_ROOT.rglob(".codex"):
        candidate = proj_dir / "sessions" / f"{session_id}.json"
        if candidate.exists():
            print(f"WARNING: rglob fallback used for session {session_id} \u2014 provide project_path for better performance")
            return candidate
    raise HTTPException(status_code=404, detail=f"Session {session_id} not found")


# Cache entry: stores data + last-access timestamp
class _CacheEntry:
    __slots__ = ("data", "last_access")
    def __init__(self, data: dict):
        self.data = data
        self.last_access = time.monotonic()

# In-memory session cache: session_id -> _CacheEntry
_session_cache: Dict[str, _CacheEntry] = {}

# Default cache configuration (overridden by global_config.json)
_SESSION_CACHE_DEFAULTS = {
    "max_size": 100,    # Max cached sessions
    "ttl": 1800,        # 30 minutes in seconds
}

def _get_cache_config() -> dict:
    """Read cache config from global_config.json, falling back to defaults."""
    config = load_global_config()
    cache_cfg = config.get("session_cache", {})
    return {
        "max_size": cache_cfg.get("max_size", _SESSION_CACHE_DEFAULTS["max_size"]),
        "ttl": cache_cfg.get("ttl", _SESSION_CACHE_DEFAULTS["ttl"]),
    }

def _evict_cache_if_needed():
    """Evict oldest entries when cache exceeds max size."""
    cfg = _get_cache_config()
    max_size = cfg["max_size"]
    if len(_session_cache) <= max_size:
        return
    # Sort by last_access ascending (oldest first), evict until under limit
    sorted_keys = sorted(_session_cache, key=lambda k: _session_cache[k].last_access)
    # Remove oldest 20% to avoid frequent evictions
    evict_count = max(1, len(_session_cache) - max_size + max_size // 5)
    for key in sorted_keys[:evict_count]:
        del _session_cache[key]

def _purge_expired_cache_entries():
    """Remove entries older than TTL."""
    cfg = _get_cache_config()
    ttl = cfg["ttl"]
    now = time.monotonic()
    expired = [k for k, v in _session_cache.items() if now - v.last_access > ttl]
    for key in expired:
        del _session_cache[key]

async def _get_session_data(session_id: str, project_path: Optional[str] = None) -> dict:
    """Load session data from cache, or read from disk on cache miss."""
    _purge_expired_cache_entries()
    entry = _session_cache.get(session_id)
    if entry is not None:
        entry.last_access = time.monotonic()
        return entry.data
    session_file = _find_session_file(session_id, project_path)
    async with aiofiles.open(session_file, "r", encoding="utf-8") as f:
        content = await f.read()
    data = json.loads(content)
    _session_cache[session_id] = _CacheEntry(data)
    _evict_cache_if_needed()
    return data

async def _save_session_data(session_id: str, data: dict, project_path: Optional[str] = None):
    """Write session data to disk and update the cache (write-through)."""
    session_file = _find_session_file(session_id, project_path)
    lock = _get_session_lock(session_file)
    async with lock:
        async with aiofiles.open(session_file, "w", encoding="utf-8") as f:
            await f.write(json.dumps(data, indent=2, ensure_ascii=False))
    _session_cache[session_id] = _CacheEntry(data)

def _invalidate_session_cache(session_id: str):
    """Remove a session from the cache (e.g., on delete)."""
    _session_cache.pop(session_id, None)


@app.patch("/api/sessions/{session_id}")
async def update_session(session_id: str, update: SessionUpdate, project_path: Optional[str] = None):
    """Update session metadata."""
    try:
        data = await _get_session_data(session_id, project_path)
        if update.name is not None:
            data["name"] = update.name
        if update.defaultModel is not None:
            data["defaultModel"] = update.defaultModel
        if update.topics is not None:
            data["topics"] = update.topics
        if update.system_prompt is not None:
            data["system_prompt"] = update.system_prompt
        if update.approval_mode is not None:
            data["approval_mode"] = update.approval_mode
        if update.temperature is not None:
            data["temperature"] = update.temperature
        if update.max_tokens is not None:
            data["max_tokens"] = update.max_tokens
        if update.context_files_limit is not None:
            data["context_files_limit"] = update.context_files_limit
        await _save_session_data(session_id, data, project_path)
        return {"status": "ok", "session_id": session_id}
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error updating session: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/sessions/{session_id}/message")
async def add_message(session_id: str, message: SessionMessage, project_path: Optional[str] = None):
    """Add a message to session."""
    try:
        data = await _get_session_data(session_id, project_path)
        data.setdefault("messages", []).append(message.dict())
        await _save_session_data(session_id, data, project_path)
        return {"status": "ok"}
    except Exception as e:
        print(f"Error adding message: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/sessions/import")
async def import_session(session_import: SessionImport):
    """Import a JSON session as a new session."""
    try:
        session_id = str(uuid.uuid4())
        project_dir = get_project_path(session_import.project_path)
        session_dir = project_dir / "sessions"
        session_dir.mkdir(parents=True, exist_ok=True)

        # Validate and set defaults for session data
        session_data = session_import.session_data
        if not isinstance(session_data, dict):
            raise ValueError("Session data must be a JSON object")
        
        # Set defaults for required fields
        session_data.setdefault("messages", [])
        session_data.setdefault("agents", [])
        session_data.setdefault("context_files", [])
        session_data.setdefault("project_path", session_import.project_path)
        # Overwrite session_id with the newly generated one
        session_data["session_id"] = session_id

        session_file = session_dir / f"{session_id}.json"
        async with aiofiles.open(session_file, "w", encoding="utf-8") as f:
            await f.write(json.dumps(session_data, indent=2, ensure_ascii=False))
        # Populate cache
        _session_cache[session_id] = _CacheEntry(session_data)
        
        # Update recent projects if this project isn't already there
        config = load_global_config()
        if session_import.project_path not in config["recent_projects"]:
            config["recent_projects"].insert(0, session_import.project_path)
            config["recent_projects"] = list(set(config["recent_projects"]))[:10]
            save_global_config(config)

        return {"session_id": session_id, "project_path": session_import.project_path}
    except Exception as e:
        print(f"Error importing session: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/sessions/list")
async def list_sessions(project_path: str):
    """Get list of all sessions for a project."""
    try:
        project_dir = get_project_path(project_path)
        sessions_dir = project_dir / "sessions"
        
        if not sessions_dir.exists():
            return {"sessions": []}
        
        sessions = []
        for session_file in sessions_dir.glob("*.json"):
            try:
                async with aiofiles.open(session_file, "r", encoding="utf-8") as f:
                    content = await f.read()
                data = json.loads(content)
                
                session_info = {
                    "session_id": data.get("session_id", session_file.stem),
                    "name": data.get("name", f"Session {session_file.stem[:8]}"),
                    "created_at": data.get("created_at", ""),
                    "message_count": len(data.get("messages", [])),
                    "project_path": data.get("project_path", project_path)
                }
                sessions.append(session_info)
            except Exception as e:
                print(f"Error reading session file {session_file}: {e}")
                continue
        
        # Sort by creation time (newest first)
        sessions.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        return {"sessions": sessions}
    except Exception as e:
        print(f"Error listing sessions: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/sessions/{session_id}/export")
async def export_session(session_id: str, project_path: Optional[str] = None):
    """Export a session as JSON file."""
    try:
        session_data = await _get_session_data(session_id, project_path)
        # Generate filename
        session_name = session_data.get("name", f"session_{session_id}")
        safe_name = "".join(c for c in session_name if c.isalnum() or c in (' ', '-', '_')).rstrip()
        filename = f"{safe_name}_{session_id[:8]}.json"
        return JSONResponse(
            content=session_data,
            headers={
                "Content-Disposition": f"attachment; filename={filename}"
            }
        )
    except Exception as e:
        print(f"Error exporting session: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/sessions/{session_id}")
async def delete_session(session_id: str, project_path: Optional[str] = None):
    """Delete a session."""
    try:
        session_file = _find_session_file(session_id, project_path)
        session_file.unlink()
        _invalidate_session_cache(session_id)
        return {"status": "ok", "message": "Session deleted"}
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error deleting session: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/sessions/{session_id}")
async def get_session(session_id: str, project_path: Optional[str] = None):
    """Get session data with optional project_path for direct lookup."""
    try:
        return await _get_session_data(session_id, project_path)
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error getting session: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# File operations
@app.get("/api/files")
async def list_files(project_path: str, path: str = "/"):
    """List files in project, ignoring certain patterns."""
    try:
        base_path = Path(project_path)
        full_path = base_path / path.lstrip("/")

        ignore_patterns = [".godot", ".git", "addons", "__pycache__", "*.pyc"]
        items = []
        if full_path.exists():
            for item in full_path.iterdir():
                # Skip ignored patterns
                skip = False
                for pattern in ignore_patterns:
                    if item.match(pattern) or item.name == pattern:
                        skip = True
                        break
                if skip:
                    continue

                items.append({
                    "name": item.name,
                    "path": str(item.relative_to(base_path)),
                    "is_dir": item.is_dir(),
                    "content": None if item.is_dir() else await read_file_content(str(item))
                })
        return {"items": items, "current_path": path}
    except Exception as e:
        print(f"Error listing files: {e}")
        raise HTTPException(status_code=400, detail=str(e))

async def read_file_content(file_path: str) -> str:
    """Read file content."""
    try:
        async with aiofiles.open(file_path, "r", encoding="utf-8") as f:
            return await f.read()
    except:
        return ""

@app.post("/api/files/context")
async def add_to_context(session_id: str, file_path: str):
    """Add a file to session context."""
    try:
        # Use context service
        service = get_context_service()
        if service:
            success = await service.add_file_to_context(session_id, file_path)
            if success:
                return {"status": "ok", "file_path": file_path}
        # Fallback using cache + async I/O + locking
        data = await _get_session_data(session_id)
        if file_path not in data.get("context_files", []):
            data.setdefault("context_files", []).append(file_path)
            await _save_session_data(session_id, data)
        return {"status": "ok", "file_path": file_path}
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error adding context: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# Apply code changes with diff/patch support
@app.post("/api/apply-code")
async def apply_code(data: CodeBlock):
    """Apply code changes to a file using diff/patch with snapshot for undo."""
    try:
        file_path = Path(data.file_path)
        if not file_path.exists():
            raise HTTPException(status_code=404, detail="File not found")

        # Read the current content
        async with aiofiles.open(file_path, "r", encoding="utf-8") as f:
            old_content = await f.read()
        
        new_content = data.code
        
        # If content hasn't changed, return early
        if old_content == new_content:
            return {"status": "ok", "file_path": data.file_path, "message": "No changes needed"}
        
        # Get diff engine
        engine = get_diff_engine()
        if not engine:
            raise HTTPException(status_code=500, detail="Diff engine not initialized")
        
        # Create snapshot before applying changes
        snapshot = await engine.create_snapshot(
            file_path=str(file_path.relative_to(PROJECT_ROOT)),
            old_content=old_content,
            new_content=new_content,
            agent=data.language,  # Using language field as agent for now
            session_id="unknown"  # We don't have session ID here, could be improved
        )
        
        # Apply the changes
        async with aiofiles.open(file_path, "w", encoding="utf-8") as f:
            await f.write(new_content)
        
        return {
            "status": "ok",
            "file_path": data.file_path,
            "snapshot_id": snapshot.id,
            "message": f"Changes applied successfully. Snapshot created: {snapshot.id}"
        }
    except Exception as e:
        print(f"Error applying code: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# WebSocket for streaming chat with LLM integration
@app.websocket("/stream")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    session_id = ""

    try:
        while True:
            data = await websocket.receive_json()
            message = data.get("message")
            agent = data.get("agent")
            session_id = data.get("session_id")
            model = data.get("model", "default")

            if not session_id:
                continue

            # Register this websocket in the session's connection list
            connections = active_sessions.setdefault(session_id, [])
            if websocket not in connections:
                connections.append(websocket)

            if message and agent:
                project_path = data.get("project_path")
                
                # Save the message to the session file via cache
                session_data = await _get_session_data(session_id, project_path)
                session_data.setdefault("messages", []).append({
                    "role": "user",
                    "content": message,
                    "agent": agent
                })
                await _save_session_data(session_id, session_data, project_path)

                # Get agent configuration for LLM
                session_file = _find_session_file(session_id, project_path)
                agent_config_path = session_file.parent.parent / "agents" / f"{agent}.json"
                agent_config = {}
                if agent_config_path.exists():
                    with open(agent_config_path, "r") as f:
                        agent_config = json.load(f)
                
                # Determine LLM provider and model from global config models first
                config = load_global_config()
                global_models = config.get("models", [])
                model_config = None
                for m in global_models:
                    if m.get("nickname") == agent or m.get("model_name") == agent:
                        model_config = m
                        break
                
                if model_config:
                    provider = model_config.get("provider_type", "openai_compatible")
                    model_name = model_config.get("model_name", "")
                    api_key = model_config.get("api_key", "")
                else:
                    # Fallback to agent config file
                    provider = agent_config.get("model", "openai_compatible").lower()
                    model_name = agent_config.get("model_name", "")
                    api_key = agent_config.get("api_key", "")
                
                # Map provider names for LLM client
                if provider == "anthropic":
                    pass
                elif provider in ("openai", "openai_compatible"):
                    provider = "openai"
                
                # If no API key, try global config api_keys
                if not api_key:
                    api_key = config.get("api_keys", {}).get(provider, "")
                
                # Prepare messages for LLM
                llm_messages = [
                    LLMMessage(role="system", content=agent_config.get("system_prompt", "You are an AI coding assistant."))
                ]
                
                # Load session history for context (from cache)
                try:
                    # Use cached session data (already loaded above)
                    recent_messages = session_data.get("messages", [])[-10:]
                    for msg in recent_messages:
                        llm_messages.append(LLMMessage(
                            role=msg.get("role", "user"),
                            content=msg.get("content", ""),
                            name=msg.get("agent")
                        ))
                except Exception:
                    pass  # If we can't load session, continue with just system prompt
                    
                    # Add current user message
                    llm_messages.append(LLMMessage(role="user", content=message, name=agent))
                    
                    # Define available tools for the agent
                    tools = [
                        {
                            "type": "function",
                            "function": {
                                "name": "read_file",
                                "description": "Read a file from the project",
                                "parameters": {
                                    "type": "object",
                                    "properties": {
                                        "file_path": {
                                            "type": "string",
                                            "description": "Path to the file relative to project root"
                                        }
                                    },
                                    "required": ["file_path"]
                                }
                            }
                        },
                        {
                            "type": "function",
                            "function": {
                                "name": "write_file",
                                "description": "Write content to a file",
                                "parameters": {
                                    "type": "object",
                                    "properties": {
                                        "file_path": {
                                            "type": "string",
                                            "description": "Path to the file relative to project root"
                                        },
                                        "content": {
                                            "type": "string",
                                            "description": "Content to write to the file"
                                        }
                                    },
                                    "required": ["file_path", "content"]
                                }
                            }
                        },
                        {
                            "type": "function",
                            "function": {
                                "name": "edit_file",
                                "description": "Make targeted edits to a file using search/replace blocks",
                                "parameters": {
                                    "type": "object",
                                    "properties": {
                                        "file_path": {
                                            "type": "string",
                                            "description": "Path to the file relative to project root"
                                        },
                                        "search": {
                                            "type": "string",
                                            "description": "Exact content to find"
                                        },
                                        "replace": {
                                            "type": "string",
                                            "description": "New content to replace with"
                                        }
                                    },
                                    "required": ["file_path", "search", "replace"]
                                }
                            }
                        }
                    ]
                    
                    # Register LLM client if not already registered
                    client_key = f"{agent}:{provider}:{model_name}"
                    if client_key not in llm_router.clients and api_key:
                        try:
                            llm_router.register_client(agent, provider, api_key, model_name)
                        except Exception as e:
                            print(f"Failed to register LLM client for {agent}: {e}")
                    
                    # Stream LLM response
                    full_response = ""
                    tool_calls_accumulated = []
                    
                    async for response in llm_router.chat_completion(
                        agent_name=agent,
                        messages=llm_messages,
                        tools=tools if api_key else None,  # Only enable tools if we have API key
                        stream=True
                    ):
                        # Handle content
                        if response.content:
                            full_response += response.content
                            # Send content chunk to frontend
                            for ws in connections:
                                try:
                                    await ws.send_json({
                                        "agent": agent,
                                        "message": response.content,
                                        "is_partial": True
                                    })
                                except:
                                    pass
                        
                        # Handle tool calls (simplified - in production would need better accumulation)
                        if response.tool_calls:
                            tool_calls_accumulated.extend(response.tool_calls)
                    
                    # Save the complete assistant response
                    if full_response:
                        session_data = await _get_session_data(session_id, project_path)
                        session_data.setdefault("messages", []).append({
                            "role": "assistant",
                            "content": full_response,
                            "agent": agent
                        })
                        await _save_session_data(session_id, session_data, project_path)
                        
                        # Send final completion signal
                        for ws in connections:
                            try:
                                await ws.send_json({
                                    "agent": agent,
                                    "message": "",
                                    "is_complete": True
                                })
                            except:
                                pass
                    
                    # Handle tool calls execution with approval checking
                    if tool_calls_accumulated:
                        tool_results = []
                        for tool_call in tool_calls_accumulated:
                            tool_name = tool_call.function.get("name")
                            tool_args = tool_call.function.get("arguments", {})
                            
                            # Handle the case where arguments might be a string (JSON)
                            if isinstance(tool_args, str):
                                try:
                                    tool_args = json.loads(tool_args)
                                except json.JSONDecodeError:
                                    tool_args = {}
                            
                            # Check if this action requires approval
                            action_type = None
                            if tool_name in ["read_file"]:
                                action_type = ActionType.FILE_READ
                            elif tool_name in ["write_file"]:
                                action_type = ActionType.FILE_WRITE
                            elif tool_name in ["edit_file"]:
                                action_type = ActionType.FILE_EDIT
                            elif tool_name in ["run_command"]:
                                action_type = ActionType.SHELL_COMMAND
                            
                            # Determine if we need approval
                            needs_approval = True
                            if action_type:
                                needs_approval = not approval_manager.should_auto_approve(agent, action_type)
                            
                            if needs_approval:
                                # Create pending action for approval
                                description = f"{agent} wants to execute {tool_name}"
                                if tool_name == "read_file":
                                    description += f" file: {tool_args.get('file_path', 'unknown')}"
                                elif tool_name == "write_file":
                                    description += f" file: {tool_args.get('file_path', 'unknown')}"
                                elif tool_name == "edit_file":
                                    description += f" file: {tool_args.get('file_path', 'unknown')}"
                                elif tool_name == "run_command":
                                    description += f" command: {tool_args.get('command', 'unknown')}"
                                
                                pending_action = approval_manager.create_pending_action(
                                    action_type=action_type or ActionType.TOOL_USE,
                                    description=description,
                                    agent=agent,
                                    details={
                                        "tool_name": tool_name,
                                        "tool_args": tool_args,
                                        "tool_call_id": tool_call.id
                                    }
                                )
                                
                                # Send approval request to frontend
                                for ws in connections:
                                    try:
                                        await ws.send_json({
                                            "agent": "system",
                                            "message": f"*APPROVAL NEEDED*: {description}",
                                            "action_id": pending_action.id,
                                            "requires_approval": True
                                        })
                                    except:
                                        pass
                                # Skip execution for now - wait for user approval
                                continue
                            
                            print(f"Executing tool: {tool_name} with args: {tool_args}")
                            
                            # Execute the tool
                            result = await tool_registry.execute_tool(tool_name, **tool_args)
                            tool_results.append({
                                "tool_call_id": tool_call.id,
                                "tool_name": tool_name,
                                "result": result
                            })
                            
                            # Send tool execution status to frontend
                            for ws in connections:
                                try:
                                    await ws.send_json({
                                        "agent": "system",
                                        "message": f"*{agent} executing {tool_name}...*",
                                        "is_partial": False
                                    })
                                except:
                                    pass
                       
                        # Send tool results back to LLM for continuation (if needed)
                        # For now, we'll just inform the user
                        for ws in connections:
                            try:
                                await ws.send_json({
                                    "agent": "system",
                                    "message": f"*{agent} completed tool execution*",
                                    "is_partial": False
                                })
                            except:
                                pass

                # Broadcast to all connections in this session (fallback for non-LLM messages)
                for ws in connections:
                    try:
                        await ws.send_json({
                            "agent": agent,
                            "message": message
                        })
                    except:
                        pass
    except WebSocketDisconnect:
        connections = active_sessions.get(session_id, [])
        if websocket in connections:
            connections.remove(websocket)
    except Exception as e:
        print(f"WebSocket error: {e}")
        try:
            await websocket.send_json({
                "agent": "system",
                "message": f"Error: {str(e)}"
            })
        except:
            pass

# Settings management
@app.post("/api/settings/api-keys")
async def save_api_keys(keys: Dict[str, str]):
    """Save API keys to global config."""
    try:
        config = load_global_config()
        config["api_keys"] = keys
        save_global_config(config)
        return {"status": "ok"}
    except Exception as e:
        print(f"Error saving API keys: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/settings/api-keys")
async def get_api_keys():
    """Get API keys from global config."""
    try:
        config = load_global_config()
        return {"api_keys": config.get("api_keys", {})}
    except Exception as e:
        print(f"Error getting API keys: {e}")
        return {"api_keys": {}}

@app.get("/api/settings/models")
async def get_models():
    """Get saved model configurations."""
    try:
        config = load_global_config()
        return {"models": config.get("models", [])}
    except Exception as e:
        print(f"Error getting models: {e}")
        return {"models": []}

@app.post("/api/settings/models")
async def save_models(models: List[ModelConfig]):
    """Save custom model configurations."""
    try:
        config = load_global_config()
        config["models"] = [model.dict() for model in models]
        save_global_config(config)
        return {"status": "ok"}
    except Exception as e:
        print(f"Error saving models: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# General settings endpoints
@app.get("/api/settings/general")
async def get_general_settings():
    """Get general application settings."""
    try:
        config = load_global_config()
        return {"general": config.get("general", {
            "theme": "dark",
            "language": "en",
            "default_approval_mode": "suggest",
            "autosave_interval": 30
        })}
    except Exception as e:
        print(f"Error getting general settings: {e}")
        return {"general": {"theme": "dark", "language": "en", "default_approval_mode": "suggest", "autosave_interval": 30}}

@app.post("/api/settings/general")
async def save_general_settings(settings: GeneralSettings):
    """Save general application settings."""
    try:
        config = load_global_config()
        config["general"] = settings.dict()
        save_global_config(config)
        return {"status": "ok"}
    except Exception as e:
        print(f"Error saving general settings: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# Topics endpoints
@app.get("/api/settings/topics")
async def get_topics():
    """Get all topics from global config."""
    try:
        config = load_global_config()
        return {"topics": config.get("topics", [])}
    except Exception as e:
        print(f"Error getting topics: {e}")
        return {"topics": []}

@app.post("/api/settings/topics")
async def save_topics(topics: List[TopicConfig]):
    """Save all topics to global config."""
    try:
        config = load_global_config()
        config["topics"] = [topic.dict() for topic in topics]
        save_global_config(config)
        return {"status": "ok"}
    except Exception as e:
        print(f"Error saving topics: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/settings/topics/add")
async def add_topic(topic: TopicConfig):
    """Add a single topic to global config."""
    try:
        config = load_global_config()
        topics = config.get("topics", [])
        # Replace if id exists, otherwise append
        for i, t in enumerate(topics):
            if t.get("id") == topic.id:
                topics[i] = topic.dict()
                break
        else:
            topics.append(topic.dict())
        config["topics"] = topics
        save_global_config(config)
        return {"status": "ok", "topic": topic.dict()}
    except Exception as e:
        print(f"Error adding topic: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/settings/topics/{topic_id}")
async def delete_topic(topic_id: str):
    """Delete a topic by ID."""
    try:
        config = load_global_config()
        topics = config.get("topics", [])
        config["topics"] = [t for t in topics if t.get("id") != topic_id]
        save_global_config(config)
        return {"status": "ok"}
    except Exception as e:
        print(f"Error deleting topic: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# Project settings endpoints
@app.get("/api/settings/project")
async def get_project_settings(project_path: str):
    """Get project-specific settings."""
    try:
        project_dir = get_project_path(project_path)
        settings_file = project_dir / "project_settings.json"
        if settings_file.exists():
            async with aiofiles.open(settings_file, "r", encoding="utf-8") as f:
                content = await f.read()
            return json.loads(content)
        return {
            "project_name": Path(project_path).name,
            "description": "",
            "language": "gdscript",
            "default_model": "",
            "default_topics": [],
            "ignore_patterns": [".godot", ".git", "addons", "__pycache__", "*.pyc"],
            "system_prompt_prefix": ""
        }
    except Exception as e:
        print(f"Error getting project settings: {e}")
        return {"error": str(e)}

@app.post("/api/settings/project")
async def save_project_settings(project_path: str, settings: ProjectSettings):
    """Save project-specific settings."""
    try:
        project_dir = get_project_path(project_path)
        project_dir.mkdir(parents=True, exist_ok=True)
        settings_file = project_dir / "project_settings.json"
        async with aiofiles.open(settings_file, "w", encoding="utf-8") as f:
            await f.write(json.dumps(settings.dict(), indent=2, ensure_ascii=False))
        return {"status": "ok"}
    except Exception as e:
        print(f"Error saving project settings: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# Dynamically create agents from configured models (no hardcoded Sonnet/GPT/Opus)
def _init_agents_from_models():
    """Initialize agents dict from global_config.json models."""
    config = load_global_config()
    models = config.get("models", [])
    for model in models:
        nickname = model.get("nickname", model.get("model_name", "Unknown"))
        if nickname not in agents:
            agents[nickname] = AgentConfig(
                name=nickname,
                model=model.get("model_name", ""),
                api_key=model.get("api_key", ""),
                system_prompt="You are an AI coding assistant."
            )

_init_agents_from_models()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
