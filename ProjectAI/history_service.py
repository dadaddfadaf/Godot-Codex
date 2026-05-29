"""
History/Undo Service for Godot Codex
Manages history of changes and provides undo/redo functionality
"""

import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Any
import aiofiles
import logging

logger = logging.getLogger(__name__)


class HistoryEntry:
    """Represents a single entry in the history"""
    
    def __init__(
        self,
        id: str,
        action_type: str,
        description: str,
        agent: str,
        timestamp: str,
        snapshot_id: Optional[str] = None,
        data: Optional[Dict[str, Any]] = None
    ):
        self.id = id
        self.action_type = action_type
        self.description = description
        self.agent = agent
        self.timestamp = timestamp
        self.snapshot_id = snapshot_id
        self.data = data or {}
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert history entry to dictionary"""
        return {
            "id": self.id,
            "action_type": self.action_type,
            "description": self.description,
            "agent": self.agent,
            "timestamp": self.timestamp,
            "snapshot_id": self.snapshot_id,
            "data": self.data
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'HistoryEntry':
        """Create history entry from dictionary"""
        return cls(
            id=data["id"],
            action_type=data["action_type"],
            description=data["description"],
            agent=data["agent"],
            timestamp=data["timestamp"],
            snapshot_id=data.get("snapshot_id"),
            data=data.get("data", {})
        )


class HistoryService:
    """Service for managing history and undo/redo operations"""
    
    def __init__(self, project_root: Path):
        self.project_root = project_root
        self.history_dir = project_root / ".codex" / "history"
        self.history_dir.mkdir(parents=True, exist_ok=True)
        # In-memory cache for recent history
        self.recent_history: List[HistoryEntry] = []
        self.max_history_size = 100
    
    def _get_session_history_file(self, session_id: str) -> Path:
        """Get the history file for a specific session"""
        return self.history_dir / f"session_{session_id}.json"
    
    async def add_entry(
        self,
        session_id: str,
        action_type: str,
        description: str,
        agent: str,
        snapshot_id: Optional[str] = None,
        data: Optional[Dict[str, Any]] = None
    ) -> HistoryEntry:
        """Add a new entry to the history"""
        entry_id = str(uuid.uuid4())
        timestamp = datetime.utcnow().isoformat()
        
        entry = HistoryEntry(
            id=entry_id,
            action_type=action_type,
            description=description,
            agent=agent,
            timestamp=timestamp,
            snapshot_id=snapshot_id,
            data=data
        )
        
        # Add to in-memory cache
        self.recent_history.append(entry)
        if len(self.recent_history) > self.max_history_size:
            self.recent_history.pop(0)
        
        # Save to persistent storage
        await self._save_session_history(session_id)
        
        logger.info(f"Added history entry {entry_id}: {description}")
        return entry
    
    async def get_history(
        self,
        session_id: str,
        limit: int = 50,
        offset: int = 0
    ) -> List[HistoryEntry]:
        """Get history entries for a session"""
        await self._load_session_history(session_id)
        
        # Apply offset and limit
        start = offset
        end = offset + limit
        return self.recent_history[start:end]
    
    async def get_entry(self, entry_id: str) -> Optional[HistoryEntry]:
        """Get a specific history entry by ID"""
        # Search in recent history first
        for entry in self.recent_history:
            if entry.id == entry_id:
                return entry
        
        # If not found in cache, we'd need to load from disk
        # For simplicity, we'll just search recent history
        return None
    
    async def undo_last_action(self, session_id: str) -> bool:
        """Undo the last action for a session"""
        await self._load_session_history(session_id)
        
        if not self.recent_history:
            logger.warning("No history entries to undo")
            return False
        
        # Get the most recent entry
        last_entry = self.recent_history[-1]
        
        # If it has a snapshot ID, we can restore from snapshot
        if last_entry.snapshot_id:
            from diff_engine import get_diff_engine
            engine = get_diff_engine()
            if engine:
                success = await engine.apply_snapshot(last_entry.snapshot_id)
                if success:
                    # Remove the entry from history (since we're undoing it)
                    self.recent_history.pop()
                    await self._save_session_history(session_id)
                    logger.info(f"Undid action {last_entry.id} via snapshot restoration")
                    return True
                else:
                    logger.error(f"Failed to apply snapshot {last_entry.snapshot_id} for undo")
                    return False
        
        # If no snapshot, we can't undo (this would depend on action type)
        logger.warning(f"Cannot undo action {last_entry.id}: no snapshot available")
        return False
    
    async def clear_history(self, session_id: str):
        """Clear history for a session"""
        self.recent_history.clear()
        history_file = self._get_session_history_file(session_id)
        if history_file.exists():
            history_file.unlink()
        logger.info(f"Cleared history for session {session_id}")
    
    async def _load_session_history(self, session_id: str):
        """Load history for a session from disk"""
        history_file = self._get_session_history_file(session_id)
        if not history_file.exists():
            self.recent_history = []
            return
        
        try:
            async with aiofiles.open(history_file, 'r', encoding='utf-8') as f:
                content = await f.read()
            data = json.loads(content)
            
            # Convert dictionaries back to HistoryEntry objects
            self.recent_history = [
                HistoryEntry.from_dict(entry_data) 
                for entry_data in data.get("history", [])
            ]
            
            # Limit size
            if len(self.recent_history) > self.max_history_size:
                self.recent_history = self.recent_history[-self.max_history_size:]
                
        except Exception as e:
            logger.error(f"Failed to load history for session {session_id}: {e}")
            self.recent_history = []
    
    async def _save_session_history(self, session_id: str):
        """Save history for a session to disk"""
        history_file = self._get_session_history_file(session_id)
        
        # Convert HistoryEntry objects to dictionaries
        history_data = {
            "history": [
                entry.to_dict() for entry in self.recent_history
            ]
        }
        
        try:
            async with aiofiles.open(history_file, 'w', encoding='utf-8') as f:
                await f.write(json.dumps(history_data, indent=2))
        except Exception as e:
            logger.error(f"Failed to save history for session {session_id}: {e}")


# Global history service instance (will be initialized per project)
history_service: Optional[HistoryService] = None


def init_history_service(project_root: Path) -> HistoryService:
    """Initialize history service for a project"""
    global history_service
    history_service = HistoryService(project_root)
    logger.info(f"History service initialized for project: {project_root}")
    return history_service


def get_history_service() -> Optional[HistoryService]:
    """Get the global history service"""
    return history_service