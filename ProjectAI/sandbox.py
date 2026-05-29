"""
Sandbox Manager for Godot Codex
Provides safe execution of shell commands with restrictions
"""

import subprocess
import asyncio
import shlex
from typing import Dict, Any, Optional, List
from pathlib import Path
import logging
import time

logger = logging.getLogger(__name__)


class SandboxConfig:
    """Configuration for sandbox execution"""
    
    def __init__(
        self,
        timeout: int = 30,
        max_output_bytes: int = 100_000,
        blocked_commands: Optional[List[str]] = None,
        allowed_paths: Optional[List[Path]] = None,
        network_enabled: bool = False,
        cwd: Optional[Path] = None
    ):
        self.timeout = timeout
        self.max_output_bytes = max_output_bytes
        self.blocked_commands = blocked_commands or [
            "rm -rf /", "sudo", "mkfs", "dd if=", ":(){ :|:& };:", 
            "chmod -R 777 /", "> /dev/sda", "fork bomb"
        ]
        self.allowed_paths = allowed_paths or []
        self.network_enabled = network_enabled
        self.cwd = cwd


class SandboxError(Exception):
    """Exception raised for sandbox violations"""
    pass


class SandboxManager:
    """Manages safe execution of commands in a sandboxed environment"""
    
    def __init__(self, config: SandboxConfig):
        self.config = config
    
    def _is_command_allowed(self, command: str) -> bool:
        """Check if a command is allowed based on blocked list"""
        command_lower = command.lower().strip()
        
        # Check against blocked commands
        for blocked in self.config.blocked_commands:
            if blocked.lower() in command_lower:
                logger.warning(f"Blocked command detected: {command}")
                return False
        
        # Additional safety checks
        dangerous_patterns = [
            "rm -rf", "> /dev/", "mkfs", "fdisk", "format", 
            "del /f", "deltree", "shutdown", "reboot", "init 0",
            "init 6", "halt", "poweroff"
        ]
        
        for pattern in dangerous_patterns:
            if pattern in command_lower:
                logger.warning(f"Dangerous pattern detected: {pattern} in {command}")
                return False
        
        return True
    
    def _is_path_allowed(self, path: Path) -> bool:
        """Check if a path is allowed based on allowed paths list"""
        if not self.config.allowed_paths:
            # If no allowed paths specified, allow everything within project
            return True
        
        try:
            resolved_path = path.resolve()
            for allowed_path in self.config.allowed_paths:
                if str(resolved_path).startswith(str(allowed_path.resolve())):
                    return True
        except Exception:
            pass
        
        return False
    
    async def execute_command(
        self, 
        command: str, 
        cwd: Optional[Path] = None,
        timeout: Optional[int] = None
    ) -> Dict[str, Any]:
        """
        Execute a command in the sandbox
        
        Returns:
            Dict with keys: success, stdout, stderr, return_code, error
        """
        start_time = time.time()
        
        # Use provided cwd or fallback to config
        effective_cwd = cwd or self.config.cwd or Path.cwd()
        
        # Security checks
        if not self._is_command_allowed(command):
            return {
                "success": False,
                "stdout": "",
                "stderr": "Command blocked by security policy",
                "return_code": -1,
                "error": "Security violation: command not allowed",
                "execution_time": 0
            }
        
        # Check if cwd is allowed
        if not self._is_path_allowed(effective_cwd):
            return {
                "success": False,
                "stdout": "",
                "stderr": "Working directory not allowed by security policy",
                "return_code": -1,
                "error": "Security violation: path not allowed",
                "execution_time": 0
            }
        
        # Set timeout
        effective_timeout = timeout or self.config.timeout
        
        try:
            # Create subprocess
            process = await asyncio.create_subprocess_shell(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=str(effective_cwd),
                # Limit environment for security
                env={
                    "PATH": "/usr/bin:/bin",  # Minimal PATH
                    "HOME": str(effective_cwd),
                    "USER": "sandbox"
                }
            )
            
            # Wait for completion with timeout
            try:
                stdout, stderr = await asyncio.wait_for(
                    process.communicate(), 
                    timeout=effective_timeout
                )
            except asyncio.TimeoutError:
                # Kill the process if it times out
                try:
                    process.kill()
                    await process.wait()
                except:
                    pass
                
                return {
                    "success": False,
                    "stdout": "",
                    "stderr": f"Command timed out after {effective_timeout} seconds",
                    "return_code": -1,
                    "error": "Timeout exceeded",
                    "execution_time": effective_timeout
                }
            
            # Limit output size
            stdout_str = stdout.decode('utf-8', errors='replace')
            stderr_str = stderr.decode('utf-8', errors='replace')
            
            if len(stdout_str) > self.config.max_output_bytes:
                stdout_str = stdout_str[:self.config.max_output_bytes] + "\n... (output truncated)"
            
            if len(stderr_str) > self.config.max_output_bytes:
                stderr_str = stderr_str[:self.config.max_output_bytes] + "\n... (output truncated)"
            
            execution_time = time.time() - start_time
            
            return {
                "success": process.returncode == 0,
                "stdout": stdout_str,
                "stderr": stderr_str,
                "return_code": process.returncode,
                "error": None if process.returncode == 0 else f"Command failed with exit code {process.returncode}",
                "execution_time": execution_time
            }
            
        except Exception as e:
            logger.error(f"Sandbox execution error: {e}")
            return {
                "success": False,
                "stdout": "",
                "stderr": str(e),
                "return_code": -1,
                "error": f"Sandbox execution failed: {str(e)}",
                "execution_time": time.time() - start_time
            }


# Global sandbox manager instance (will be initialized per project)
sandbox_manager: Optional[SandboxManager] = None


def init_sandbox(project_root: Path) -> SandboxManager:
    """Initialize sandbox manager for a project"""
    global sandbox_manager
    
    # Configure sandbox with project root as allowed path
    config = SandboxConfig(
        timeout=30,
        max_output_bytes=100_000,
        blocked_commands=[
            "rm -rf /", "sudo", "mkfs", "dd if=", ":(){ :|:& };:", 
            "chmod -R 777 /", "> /dev/sda", "fork bomb",
            "shutdown", "reboot", "init 0", "init 6", "halt", "poweroff",
            "del /f", "deltree", "format", "fdisk"
        ],
        allowed_paths=[project_root],
        network_enabled=False,  # Disable network by default for security
        cwd=project_root
    )
    
    sandbox_manager = SandboxManager(config)
    logger.info(f"Sandbox initialized for project: {project_root}")
    return sandbox_manager


def get_sandbox() -> Optional[SandboxManager]:
    """Get the global sandbox manager"""
    return sandbox_manager