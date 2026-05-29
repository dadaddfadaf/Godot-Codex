"""
Shell tools for Godot Codex
Provides shell command execution for LLM agents
"""

import json
from typing import Dict, Any
from sandbox import SandboxManager, init_sandbox, get_sandbox
from tool_registry import BaseTool
import logging
from pathlib import Path

logger = logging.getLogger(__name__)


class RunCommandTool(BaseTool):
    """Tool for executing shell commands"""
    
    def __init__(self, project_root: Path):
        super().__init__(
            name="run_command",
            description="Execute a shell command in the project sandbox"
        )
        self.project_root = project_root
        # Initialize sandbox for this project
        self.sandbox = init_sandbox(project_root)
    
    async def execute(self, command: str) -> Dict[str, Any]:
        """Execute a shell command"""
        try:
            # Execute command in sandbox
            result = await self.sandbox.execute_command(
                command=command,
                cwd=self.project_root,
                timeout=30  # 30 second timeout
            )
            
            return {
                "success": result["success"],
                "stdout": result["stdout"],
                "stderr": result["stderr"],
                "return_code": result["return_code"],
                "error": result["error"],
                "execution_time": result["execution_time"],
                "command": command
            }
        except Exception as e:
            logger.error(f"Error executing command {command}: {e}")
            return {
                "success": False,
                "stdout": "",
                "stderr": str(e),
                "return_code": -1,
                "error": f"Failed to execute command: {str(e)}",
                "execution_time": 0,
                "command": command
            }
    
    def get_schema(self) -> Dict[str, Any]:
        """Get JSON schema for the tool"""
        return {
            "type": "object",
            "properties": {
                "command": {
                    "type": "string",
                    "description": "Shell command to execute"
                }
            },
            "required": ["command"]
        }


def register_shell_tools(registry, project_root: Path):
    """Register shell tools with the registry"""
    registry.register(RunCommandTool(project_root))