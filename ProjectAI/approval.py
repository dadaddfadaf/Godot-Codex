"""
Approval Mode Manager for Godot Codex
Handles user approval for agent actions with different modes: Suggest, Auto-edit, Full-auto
"""

from enum import Enum
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, asdict
import json
import uuid
from datetime import datetime
from pathlib import Path
import logging

logger = logging.getLogger(__name__)


class ApprovalMode(Enum):
    SUGGEST = "suggest"      # Agent only suggests, user applies manually
    AUTO_EDIT = "auto_edit"  # Agent auto-edits files, but asks for shell commands
    FULL_AUTO = "full_auto"  # Agent executes everything automatically


class ActionType(Enum):
    FILE_READ = "file_read"
    FILE_WRITE = "file_write"
    FILE_EDIT = "file_edit"
    FILE_CREATE = "file_create"
    FILE_DELETE = "file_delete"
    SHELL_COMMAND = "shell_command"
    TOOL_USE = "tool_use"


@dataclass
class PendingAction:
    """Represents an action awaiting user approval"""
    id: str
    action_type: ActionType
    description: str
    agent: str
    details: Dict[str, Any]
    status: str = "pending"  # pending, approved, rejected
    created_at: str = ""
    expires_at: Optional[str] = None  # ISO timestamp
    
    def __post_init__(self):
        if not self.created_at:
            self.created_at = datetime.utcnow().isoformat()
        # Default expiration: 5 minutes from now
        if not self.expires_at:
            from datetime import timedelta
            expires = datetime.utcnow() + timedelta(minutes=5)
            self.expires_at = expires.isoformat()


class ApprovalManager:
    """Manages approval modes and pending actions"""
    
    def __init__(self):
        self.pending_actions: Dict[str, PendingAction] = {}
        # Default approval mode per agent (can be overridden per session)
        self.agent_modes: Dict[str, ApprovalMode] = {}
        # Global default mode
        self.default_mode = ApprovalMode.SUGGEST
    
    def set_agent_mode(self, agent_name: str, mode: ApprovalMode):
        """Set approval mode for a specific agent"""
        self.agent_modes[agent_name] = mode
        logger.info(f"Set approval mode for {agent_name}: {mode.value}")
    
    def get_agent_mode(self, agent_name: str) -> ApprovalMode:
        """Get approval mode for an agent"""
        return self.agent_modes.get(agent_name, self.default_mode)
    
    def set_default_mode(self, mode: ApprovalMode):
        """Set the global default approval mode"""
        self.default_mode = mode
        logger.info(f"Set default approval mode: {mode.value}")
    
    def create_pending_action(
        self,
        action_type: ActionType,
        description: str,
        agent: str,
        details: Dict[str, Any],
        expires_in_minutes: int = 5
    ) -> PendingAction:
        """Create a new pending action"""
        action_id = str(uuid.uuid4())
        
        from datetime import timedelta
        expires_at = datetime.utcnow() + timedelta(minutes=expires_in_minutes)
        
        action = PendingAction(
            id=action_id,
            action_type=action_type,
            description=description,
            agent=agent,
            details=details,
            expires_at=expires_at.isoformat()
        )
        
        self.pending_actions[action_id] = action
        logger.info(f"Created pending action {action_id}: {description}")
        return action
    
    def get_pending_action(self, action_id: str) -> Optional[PendingAction]:
        """Get a pending action by ID"""
        return self.pending_actions.get(action_id)
    
    def approve_action(self, action_id: str) -> bool:
        """Approve a pending action"""
        action = self.pending_actions.get(action_id)
        if not action:
            logger.warning(f"Attempted to approve non-existent action: {action_id}")
            return False
        
        if action.status != "pending":
            logger.warning(f"Attempted to approve non-pending action: {action_id} (status: {action.status})")
            return False
        
        action.status = "approved"
        logger.info(f"Approved action {action_id}")
        return True
    
    def reject_action(self, action_id: str) -> bool:
        """Reject a pending action"""
        action = self.pending_actions.get(action_id)
        if not action:
            logger.warning(f"Attempted to reject non-existent action: {action_id}")
            return False
        
        if action.status != "pending":
            logger.warning(f"Attempted to reject non-pending action: {action_id} (status: {action.status})")
            return False
        
        action.status = "rejected"
        logger.info(f"Rejected action {action_id}")
        return True
    
    def get_pending_actions(self, agent: Optional[str] = None) -> List[PendingAction]:
        """Get all pending actions, optionally filtered by agent"""
        actions = [
            action for action in self.pending_actions.values()
            if action.status == "pending"
        ]
        
        if agent:
            actions = [action for action in actions if action.agent == agent]
        
        # Sort by creation time (newest first)
        actions.sort(key=lambda x: x.created_at, reverse=True)
        return actions
    
    def cleanup_expired_actions(self):
        """Remove expired pending actions"""
        now = datetime.utcnow()
        expired_ids = []
        
        for action_id, action in self.pending_actions.items():
            if action.expires_at:
                expires = datetime.fromisoformat(action.expires_at)
                if now > expires:
                    expired_ids.append(action_id)
        
        for action_id in expired_ids:
            del self.pending_actions[action_id]
            logger.info(f"Cleaned up expired action: {action_id}")
    
    def should_auto_approve(
        self,
        agent_name: str,
        action_type: ActionType
    ) -> bool:
        """
        Determine if an action should be auto-approved based on approval mode
        
        Returns:
            True if action should be executed automatically, False if approval needed
        """
        mode = self.get_agent_mode(agent_name)
        
        if mode == ApprovalMode.FULL_AUTO:
            return True
        elif mode == ApprovalMode.SUGGEST:
            return False  # Always require approval in suggest mode
        elif mode == ApprovalMode.AUTO_EDIT:
            # Auto-approve file operations, but require approval for shell commands
            if action_type in [ActionType.FILE_READ, ActionType.FILE_WRITE, 
                              ActionType.FILE_EDIT, ActionType.FILE_CREATE,
                              ActionType.FILE_DELETE]:
                return True
            else:  # SHELL_COMMAND, TOOL_USE, etc.
                return False
        
        return False  # Default to requiring approval
    
    def to_dict(self) -> Dict[str, Any]:
        """Serialize approval manager state to dictionary"""
        return {
            "default_mode": self.default_mode.value,
            "agent_modes": {k: v.value for k, v in self.agent_modes.items()},
            "pending_actions": {
                k: asdict(v) for k, v in self.pending_actions.items()
                if v.status == "pending"  # Only serialize pending actions
            }
        }
    
    def from_dict(self, data: Dict[str, Any]):
        """Deserialize approval manager state from dictionary"""
        self.default_mode = ApprovalMode(data.get("default_mode", "suggest"))
        self.agent_modes = {
            k: ApprovalMode(v) for k, v in data.get("agent_modes", {}).items()
        }
        
        # Deserialize pending actions
        pending_data = data.get("pending_actions", {})
        self.pending_actions = {}
        for action_id, action_dict in pending_data.items():
            try:
                action = PendingAction(
                    id=action_dict["id"],
                    action_type=ActionType(action_dict["action_type"]),
                    description=action_dict["description"],
                    agent=action_dict["agent"],
                    details=action_dict["details"],
                    status=action_dict["status"],
                    created_at=action_dict["created_at"],
                    expires_at=action_dict.get("expires_at")
                )
                self.pending_actions[action_id] = action
            except Exception as e:
                logger.error(f"Failed to deserialize pending action {action_id}: {e}")


# Global approval manager instance
approval_manager = ApprovalManager()