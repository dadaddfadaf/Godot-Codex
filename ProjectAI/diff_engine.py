"""
Diff/Patch Engine for Godot Codex
Handles creating and applying diffs, storing snapshots for undo/redo
"""

import json
import hashlib
import difflib
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Any
import aiofiles
import logging

logger = logging.getLogger(__name__)


class Snapshot:
    """Represents a snapshot of a file at a point in time"""
    
    def __init__(
        self,
        file_path: str,
        old_content: str,
        new_content: str,
        diff: str,
        agent: Optional[str] = None,
        session_id: Optional[str] = None,
        timestamp: Optional[str] = None
    ):
        self.file_path = file_path
        self.old_content = old_content
        self.new_content = new_content
        self.diff = diff
        self.agent = agent
        self.session_id = session_id
        self.timestamp = timestamp or datetime.utcnow().isoformat()
        # Generate a unique ID for this snapshot
        self.id = self._generate_id()
    
    def _generate_id(self) -> str:
        """Generate a unique ID for the snapshot"""
        data = f"{self.file_path}:{self.timestamp}:{hashlib.md5(self.old_content.encode()).hexdigest()}"
        return hashlib.md5(data.encode()).hexdigest()[:16]
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert snapshot to dictionary for storage"""
        return {
            "id": self.id,
            "file_path": self.file_path,
            "old_content": self.old_content,
            "new_content": self.new_content,
            "diff": self.diff,
            "agent": self.agent,
            "session_id": self.session_id,
            "timestamp": self.timestamp
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'Snapshot':
        """Create snapshot from dictionary"""
        return cls(
            file_path=data["file_path"],
            old_content=data["old_content"],
            new_content=data["new_content"],
            diff=data["diff"],
            agent=data.get("agent"),
            session_id=data.get("session_id"),
            timestamp=data.get("timestamp")
        )


class DiffEngine:
    """Engine for creating diffs and managing snapshots"""
    
    def __init__(self, project_root: Path):
        self.project_root = project_root
        self.snapshots_dir = project_root / ".codex" / "snapshots"
        self.snapshots_dir.mkdir(parents=True, exist_ok=True)
    
    def _get_file_snapshot_dir(self, file_path: str) -> Path:
        """Get the directory where snapshots for a file are stored"""
        # Hash the file path to create a safe directory name
        file_hash = hashlib.md5(file_path.encode()).hexdigest()
        return self.snapshots_dir / file_hash
    
    async def create_snapshot(
        self,
        file_path: str,
        old_content: str,
        new_content: str,
        agent: Optional[str] = None,
        session_id: Optional[str] = None
    ) -> Snapshot:
        """Create a snapshot of a file change"""
        # Generate unified diff
        diff_lines = difflib.unified_diff(
            old_content.splitlines(keepends=True),
            new_content.splitlines(keepends=True),
            fromfile=f"{file_path} (before)",
            tofile=f"{file_path} (after)",
            lineterm=''
        )
        diff = '\n'.join(diff_lines)
        
        # Create snapshot object
        snapshot = Snapshot(
            file_path=file_path,
            old_content=old_content,
            new_content=new_content,
            diff=diff,
            agent=agent,
            session_id=session_id
        )
        
        # Store snapshot to disk
        snapshot_dir = self._get_file_snapshot_dir(file_path)
        snapshot_dir.mkdir(parents=True, exist_ok=True)
        
        snapshot_file = snapshot_dir / f"{snapshot.timestamp}_{snapshot.id}.json"
        async with aiofiles.open(snapshot_file, 'w', encoding='utf-8') as f:
            await f.write(json.dumps(snapshot.to_dict(), indent=2))
        
        logger.info(f"Created snapshot {snapshot.id} for file {file_path}")
        return snapshot
    
    async def get_snapshots_for_file(self, file_path: str) -> List[Snapshot]:
        """Get all snapshots for a file, ordered by timestamp (newest first)"""
        snapshot_dir = self._get_file_snapshot_dir(file_path)
        if not snapshot_dir.exists():
            return []
        
        snapshots = []
        for snapshot_file in snapshot_dir.glob("*.json"):
            try:
                async with aiofiles.open(snapshot_file, 'r', encoding='utf-8') as f:
                    content = await f.read()
                data = json.loads(content)
                snapshot = Snapshot.from_dict(data)
                snapshots.append(snapshot)
            except Exception as e:
                logger.error(f"Failed to load snapshot {snapshot_file}: {e}")
        
        # Sort by timestamp (newest first)
        snapshots.sort(key=lambda x: x.timestamp, reverse=True)
        return snapshots
    
    async def get_snapshot(self, snapshot_id: str) -> Optional[Snapshot]:
        """Get a specific snapshot by ID"""
        # We need to search through all snapshot directories
        for snapshot_dir in self.snapshots_dir.iterdir():
            if snapshot_dir.is_dir():
                snapshot_file = snapshot_dir / f"{snapshot_id}.json"
                # Actually, our files are named {timestamp}_{id}.json, so we need to search differently
                for file in snapshot_dir.glob(f"*_{snapshot_id}.json"):
                    try:
                        async with aiofiles.open(file, 'r', encoding='utf-8') as f:
                            content = await f.read()
                        data = json.loads(content)
                        snapshot = Snapshot.from_dict(data)
                        if snapshot.id == snapshot_id:
                            return snapshot
                    except Exception as e:
                        logger.error(f"Failed to load snapshot {file}: {e}")
        return None
    
    async def apply_snapshot(self, snapshot_id: str) -> bool:
        """Apply a snapshot (restore the old content)"""
        snapshot = await self.get_snapshot(snapshot_id)
        if not snapshot:
            logger.error(f"Snapshot not found: {snapshot_id}")
            return False
        
        file_path = self.project_root / snapshot.file_path
        try:
            # Ensure the file path is within project root (security)
            if not str(file_path.resolve()).startswith(str(self.project_root.resolve())):
                logger.error(f"Snapshot file path is outside project root: {snapshot.file_path}")
                return False
            
            # Write the old content back to the file
            async with aiofiles.open(file_path, 'w', encoding='utf-8') as f:
                await f.write(snapshot.old_content)
            
            logger.info(f"Applied snapshot {snapshot_id}, restored {snapshot.file_path} to previous state")
            return True
        except Exception as e:
            logger.error(f"Failed to apply snapshot {snapshot_id}: {e}")
            return False
    
    async def create_diff(self, old_content: str, new_content: str) -> str:
        """Create a unified diff between two strings"""
        diff_lines = difflib.unified_diff(
            old_content.splitlines(keepends=True),
            new_content.splitlines(keepends=True),
            fromfile='before',
            tofile='after',
            lineterm=''
        )
        return '\n'.join(diff_lines)
    
    async def apply_diff_to_content(self, old_content: str, diff: str) -> Optional[str]:
        """Apply a unified diff to old content and return new content"""
        # This is a simplified implementation - for production, consider using a proper diff library
        # For now, we'll just return the new content if we have it (but we don't in this function)
        # Actually, we don't have the new content here, only the diff.
        # Implementing a patch applier is complex. Since we already have the new content in the snapshot,
        # we don't really need this function for the apply_code endpoint.
        # We'll leave it as a placeholder for future use.
        logger.warning("apply_diff_to_content is not fully implemented")
        return None


# Global diff engine instance (will be initialized per project)
diff_engine: Optional[DiffEngine] = None


def init_diff_engine(project_root: Path) -> DiffEngine:
    """Initialize diff engine for a project"""
    global diff_engine
    diff_engine = DiffEngine(project_root)
    logger.info(f"Diff engine initialized for project: {project_root}")
    return diff_engine


def get_diff_engine() -> Optional[DiffEngine]:
    """Get the global diff engine"""
    return diff_engine