# Session Save Bug Analysis & Fix Plan

## Problem
Sessions do not persist properly — when the user reopens a project, session data (name, model preference, messages) is lost or incomplete.

---

## Verification Status (as of 2026-05-27)

| Bug | Description | Status |
|-----|-------------|--------|
| Bug 1 | `saveSessionSettingsBtn` only updates in-memory state | ✅ **FIXED** — Frontend now calls `PATCH /api/sessions/{id}` |
| Bug 2 | `create_project` does not persist session name or defaultModel | ✅ **FIXED** — `SessionCreate` includes `name`/`defaultModel`; `initial_data` writes them |
| Bug 3 | `_append_message_to_session_file` uses blocking synchronous I/O | ✅ **FIXED** — Now uses `aiofiles` + per-session `asyncio.Lock` |
| Bug 4 | WebSocket handler uses `rglob` fallback without `project_path` | ⚠️ **PARTIALLY FIXED** — Backend reads `project_path` from WS message; **frontend still doesn't send it** |
| Bug 5 | Duplicate `PROJECT_ROOT` / `DATA_DIR` definitions | ✅ **FIXED** — Only one definition at line 33-36 |

---

## Remaining Work

### Issue A — Frontend WebSocket does not send `project_path` (Bug 4 remnant)

**File:** [`web/script.js`](web/script.js:598)

```js
// CURRENT — missing project_path
ws.send(JSON.stringify({ session_id: sessionId, agent, message: msg, model: selectedModel }));
```

**Fix:** Add `project_path` to the WebSocket message payload:

```js
ws.send(JSON.stringify({ session_id: sessionId, agent, message: msg, model: selectedModel, project_path: projectPath }));
```

This ensures the backend WebSocket handler at [`main.py:786`](main.py:786) uses the fast direct lookup path instead of falling back to `rglob`.

---

### Issue B — Add in-memory session cache to avoid repeated disk reads

Currently every endpoint that needs session data reads the JSON file from disk. The WebSocket handler alone reads the session file on every single chat message. An in-memory cache with write-through will dramatically reduce disk I/O and latency.

**Design:**

```python
import time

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
    """Remove entries older than TTL. Called periodically."""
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
```

**`global_config.json` schema addition:**

```json
{
  "recent_projects": [...],
  "api_keys": {},
  "session_cache": {
    "max_size": 100,
    "ttl": 1800
  }
}
```

**Cache safety strategy:**
- **Write-through**: Every write updates both disk and cache atomically — cache is always consistent
- **TTL**: Configurable via `global_config.json` (`session_cache.ttl`, default 1800s / 30 min); expired entries purged on every `_get_session_data()` call
- **Max-size**: Configurable via `global_config.json` (`session_cache.max_size`, default 100); when exceeded, oldest 20% evicted (LRU-style) to avoid thrashing
- **Config fallback**: `_get_cache_config()` reads from `global_config.json` on every call; if the `session_cache` key is missing or values are absent, defaults are used — no migration needed for existing configs
- **Delete**: Explicitly removed from cache on `DELETE /api/sessions/{id}`
- **Last-access tracking**: Both TTL and eviction use `last_access` timestamp, updated on every read and write

**Endpoints that benefit from the cache:**

| Endpoint | Current | After Cache |
|----------|---------|-------------|
| `PATCH /api/sessions/{id}` | Read disk → write disk | Cache hit → write disk + cache |
| `POST /api/sessions/{id}/message` | Read disk → write disk | Cache hit → write disk + cache |
| `GET /api/sessions/{id}` | Read disk | Cache hit — no disk I/O |
| `GET /api/sessions/{id}/export` | Read disk | Cache hit — no disk I/O |
| `DELETE /api/sessions/{id}` | Read disk → delete file | Cache hit → delete file + invalidate |
| `POST /api/files/context` | Read disk → write disk | Cache hit → write disk + cache |
| WebSocket handler | Read disk per message | Cache hit — no disk I/O for history |

---

### Issue C — Extract `_find_session_file()` helper to replace `rglob` fallbacks

**Current pattern repeated 6 times:**

```python
session_file = None
if project_path:
    project_dir = get_project_path(project_path)
    candidate = project_dir / "sessions" / f"{session_id}.json"
    if candidate.exists():
        session_file = candidate
if not session_file:
    for proj_dir in PROJECT_ROOT.rglob(".codex"):
        candidate = proj_dir / "sessions" / f"{session_id}.json"
        if candidate.exists():
            session_file = candidate
            break
```

**New helper:**

```python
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
            print(f"WARNING: rglob fallback used for session {session_id} — provide project_path for better performance")
            return candidate
    raise HTTPException(status_code=404, detail=f"Session {session_id} not found")
```

**Key decision:** The `rglob` fallback is **kept** but logs a warning, so existing callers without `project_path` still work but the issue is visible. This avoids breaking changes while making the performance problem diagnosable.

**Locations to refactor:**

| Line | Endpoint |
|------|----------|
| 416 | `PATCH /api/sessions/{id}` |
| 461 | `POST /api/sessions/{id}/message` |
| 563 | `GET /api/sessions/{id}/export` |
| 605 | `DELETE /api/sessions/{id}` |
| 636 | `GET /api/sessions/{id}` |
| 698 | `POST /api/files/context` |

---

### Issue D — Rewrite `add_to_context` fallback with async I/O + locking

**File:** [`main.py`](main.py:700)

```python
# CURRENT — synchronous r+ without lock
with open(session_file, "r+") as f:
    data = json.load(f)
    if file_path not in data.get("context_files", []):
        data["context_files"].append(file_path)
        f.seek(0)
        json.dump(data, f, indent=2)
        f.truncate()
```

**Fix:** Use `_get_session_data()` + `_save_session_data()` which already handle async I/O and locking:

```python
data = await _get_session_data(session_id, project_path)
if file_path not in data.get("context_files", []):
    data.setdefault("context_files", []).append(file_path)
    await _save_session_data(session_id, data, project_path)
return {"status": "ok", "file_path": file_path}
```

---

### Issue E — Convert remaining synchronous `open()` calls to async

These endpoints still use blocking `with open()` in async context:

| Line | Endpoint | Operation | Fix |
|------|----------|-----------|-----|
| 498 | `POST /api/sessions/import` | Write new session | Use `aiofiles.open` + populate cache |
| 526 | `GET /api/sessions/list` | Read all sessions | Use `aiofiles.open` for each file |
| 837 | WebSocket handler | Read session history | Use `_get_session_data()` — cache hit after first message |

---

## Architecture Diagram

```mermaid
flowchart TD
    subgraph Cache Layer
        A[API Endpoint] --> B[_get_session_data]
        B --> C{Cache hit?}
        C -->|Yes| D[Return cached dict]
        C -->|No| E[_find_session_file]
        E --> F[aiofiles.open - read from disk]
        F --> G[Store in _session_cache]
        G --> D

        H[Write path] --> I[_save_session_data]
        I --> J[_find_session_file]
        J --> K[Acquire per-session lock]
        K --> L[aiofiles.open - write to disk]
        L --> M[Update _session_cache]
    end

    subgraph File Lookup
        N[_find_session_file] --> O{project_path provided?}
        O -->|Yes| P[Direct path lookup - fast]
        O -->|No| Q[rglob fallback + warning log]
        P --> R{File exists?}
        Q --> R
        R -->|Yes| S[Return Path]
        R -->|No| T[HTTPException 404]
    end

    subgraph Frontend Fix
        U[chatForm.onsubmit] --> V[ws.send with project_path]
        V --> W[Backend uses direct lookup]
        W --> P
    end

    subgraph Config
        X[global_config.json] --> Y[session_cache.max_size + ttl]
        Y --> Z[_get_cache_config reads on every call]
        Z --> AA[_evict_cache_if_needed + _purge_expired_cache_entries]
    end
```

---

## Implementation Steps

### Step 1: Add `project_path` to frontend WebSocket message
- **File:** [`web/script.js`](web/script.js:598)
- **Change:** Add `project_path: projectPath` to the `ws.send()` payload in `chatForm.onsubmit`

### Step 2: Add `_find_session_file()` helper
- **File:** [`main.py`](main.py) — insert after `_get_session_lock()` at line 384
- **Change:** Create helper function with direct lookup + `rglob` fallback + warning log

### Step 3: Add `_session_cache`, `_get_cache_config()`, `_get_session_data()`, `_save_session_data()`, `_invalidate_session_cache()`
- **File:** [`main.py`](main.py) — insert after `_find_session_file()`
- **Change:** Implement the in-memory cache with write-through pattern, TTL, max-size, and `global_config.json` integration

### Step 4: Add `session_cache` defaults to `global_config.json`
- **File:** [`global_config.json`](global_config.json)
- **Change:** Add `"session_cache": { "max_size": 100, "ttl": 1800 }` to the config file

### Step 5: Refactor `PATCH /api/sessions/{id}` to use cache + helper
- **File:** [`main.py`](main.py:402)
- **Change:** Replace inline file lookup + `aiofiles` read/write with `_get_session_data()` + `_save_session_data()`

### Step 6: Refactor `POST /api/sessions/{id}/message` to use cache + helper
- **File:** [`main.py`](main.py:447)
- **Change:** Replace inline file lookup + `_append_message_to_session_file` with `_get_session_data()` + `_save_session_data()`

### Step 7: Refactor `POST /api/sessions/import` to use `aiofiles` + populate cache
- **File:** [`main.py`](main.py:475)
- **Change:** Replace `with open(..., "w")` with `aiofiles.open(..., "w")` and add to `_session_cache`

### Step 8: Refactor `GET /api/sessions/list` to use `aiofiles`
- **File:** [`main.py`](main.py:513)
- **Change:** Replace `with open(..., "r")` with `aiofiles.open(..., "r")`

### Step 9: Refactor `GET /api/sessions/{id}/export` to use cache + helper
- **File:** [`main.py`](main.py:549)
- **Change:** Replace inline file lookup + `with open()` with `_find_session_file()` + `_get_session_data()`

### Step 10: Refactor `DELETE /api/sessions/{id}` to use cache + helper
- **File:** [`main.py`](main.py:590)
- **Change:** Replace inline file lookup with `_find_session_file()`, add `_invalidate_session_cache()` after delete

### Step 11: Refactor `GET /api/sessions/{id}` to use cache + helper
- **File:** [`main.py`](main.py:623)
- **Change:** Replace inline file lookup + `with open()` with `_find_session_file()` + `_get_session_data()`

### Step 12: Refactor `POST /api/files/context` to use cache + helper
- **File:** [`main.py`](main.py:687)
- **Change:** Replace inline `rglob` + `with open(..., "r+")` with `_find_session_file()` + `_get_session_data()` + `_save_session_data()`

### Step 13: Refactor WebSocket handler to use cache for session history
- **File:** [`main.py`](main.py:837)
- **Change:** Replace `with open(session_file, "r")` with `_get_session_data()` — cache hit after first message per session

### Step 14: Remove now-redundant `_append_message_to_session_file()`
- **File:** [`main.py`](main.py:386)
- **Change:** Remove the function since all callers now use `_get_session_data()` + `_save_session_data()`

---

## Summary of Changes

| File | Change | Fixes |
|------|--------|-------|
| [`web/script.js`](web/script.js:598) | Add `project_path` to WS send payload | Bug 4 remnant |
| [`global_config.json`](global_config.json) | Add `session_cache` config with `max_size` and `ttl` | Cache configurability |
| [`main.py`](main.py) | Add `_find_session_file()` helper — replace 6 `rglob` blocks | Robustness + performance |
| [`main.py`](main.py) | Add `_session_cache` + `_get_cache_config()` + `_get_session_data()` + `_save_session_data()` + `_invalidate_session_cache()` | Performance — eliminates repeated disk reads |
| [`main.py`](main.py:402) | Refactor `PATCH /api/sessions/{id}` to use cache | Code quality |
| [`main.py`](main.py:447) | Refactor `POST /api/sessions/{id}/message` to use cache | Code quality |
| [`main.py`](main.py:475) | Refactor `POST /api/sessions/import` — `aiofiles` + cache populate | Event loop blocking |
| [`main.py`](main.py:513) | Refactor `GET /api/sessions/list` — `aiofiles` | Event loop blocking |
| [`main.py`](main.py:549) | Refactor `GET /api/sessions/{id}/export` — cache | Event loop blocking |
| [`main.py`](main.py:590) | Refactor `DELETE /api/sessions/{id}` — cache invalidate | Code quality |
| [`main.py`](main.py:623) | Refactor `GET /api/sessions/{id}` — cache | Event loop blocking |
| [`main.py`](main.py:687) | Refactor `POST /api/files/context` — cache + async I/O + locking | Data corruption |
| [`main.py`](main.py:837) | Refactor WebSocket handler — cache for history | Event loop blocking |
| [`main.py`](main.py:386) | Remove `_append_message_to_session_file()` — superseded by cache | Code cleanup |
