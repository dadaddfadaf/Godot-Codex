"""
File tools for Godot Codex
Provides file system operations for LLM agents
"""

import os
import json
import aiofiles
from pathlib import Path
from typing import Dict, Any, List
from tool_registry import BaseTool
import logging

logger = logging.getLogger(__name__)


class ReadFileTool(BaseTool):
    """Tool for reading files"""
    
    def __init__(self, project_root: Path):
        super().__init__(
            name="read_file",
            description="Read a file from the project"
        )
        self.project_root = project_root
    
    async def execute(self, file_path: str) -> Dict[str, Any]:
        """Read a file"""
        try:
            # Security: ensure file_path is within project_root
            full_path = (self.project_root / file_path).resolve()
            if not str(full_path).startswith(str(self.project_root.resolve())):
                return {
                    "error": "Access denied: file path is outside project root"
                }
            
            if not full_path.exists():
                return {
                    "error": f"File not found: {file_path}"
                }
            
            if not full_path.is_file():
                return {
                    "error": f"Path is not a file: {file_path}"
                }
            
            async with aiofiles.open(full_path, 'r', encoding='utf-8') as f:
                content = await f.read()
            
            return {
                "content": content,
                "file_path": file_path,
                "size": len(content)
            }
        except Exception as e:
            logger.error(f"Error reading file {file_path}: {e}")
            return {
                "error": f"Failed to read file: {str(e)}"
            }
    
    def get_schema(self) -> Dict[str, Any]:
        """Get JSON schema for the tool"""
        return {
            "type": "object",
            "properties": {
                "file_path": {
                    "type": "string",
                    "description": "Path to the file relative to project root"
                }
            },
            "required": ["file_path"]
        }


class WriteFileTool(BaseTool):
    """Tool for writing files"""
    
    def __init__(self, project_root: Path):
        super().__init__(
            name="write_file",
            description="Write content to a file"
        )
        self.project_root = project_root
    
    async def execute(self, file_path: str, content: str) -> Dict[str, Any]:
        """Write content to a file"""
        try:
            # Security: ensure file_path is within project_root
            full_path = (self.project_root / file_path).resolve()
            if not str(full_path).startswith(str(self.project_root.resolve())):
                return {
                    "error": "Access denied: file path is outside project root"
                }
            
            # Create parent directories if they don't exist
            full_path.parent.mkdir(parents=True, exist_ok=True)
            
            async with aiofiles.open(full_path, 'w', encoding='utf-8') as f:
                await f.write(content)
            
            return {
                "success": True,
                "file_path": file_path,
                "size": len(content),
                "message": f"File written successfully: {file_path}"
            }
        except Exception as e:
            logger.error(f"Error writing file {file_path}: {e}")
            return {
                "error": f"Failed to write file: {str(e)}"
            }
    
    def get_schema(self) -> Dict[str, Any]:
        """Get JSON schema for the tool"""
        return {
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


class EditFileTool(BaseTool):
    """Tool for editing files using search/replace"""
    
    def __init__(self, project_root: Path):
        super().__init__(
            name="edit_file",
            description="Make targeted edits to a file using search/replace blocks"
        )
        self.project_root = project_root
    
    async def execute(self, file_path: str, search: str, replace: str) -> Dict[str, Any]:
        """Edit a file using search/replace"""
        try:
            # Security: ensure file_path is within project_root
            full_path = (self.project_root / file_path).resolve()
            if not str(full_path).startswith(str(self.project_root.resolve())):
                return {
                    "error": "Access denied: file path is outside project root"
                }
            
            if not full_path.exists():
                return {
                    "error": f"File not found: {file_path}"
                }
            
            if not full_path.is_file():
                return {
                    "error": f"Path is not a file: {file_path}"
                }
            
            # Read the file
            async with aiofiles.open(full_path, 'r', encoding='utf-8') as f:
                content = await f.read()
            
            # Check if search string exists
            if search not in content:
                return {
                    "error": f"Search string not found in file: {file_path}"
                }
            
            # Replace all occurrences (or just first? Let's do all for now)
            new_content = content.replace(search, replace)
            
            # Write the file back
            async with aiofiles.open(full_path, 'w', encoding='utf-8') as f:
                await f.write(new_content)
            
            return {
                "success": True,
                "file_path": file_path,
                "changes_made": content.count(search),
                "message": f"File edited successfully: {file_path}"
            }
        except Exception as e:
            logger.error(f"Error editing file {file_path}: {e}")
            return {
                "error": f"Failed to edit file: {str(e)}"
            }
    
    def get_schema(self) -> Dict[str, Any]:
        """Get JSON schema for the tool"""
        return {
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


class ListDirectoryTool(BaseTool):
    """Tool for listing directory contents"""
    
    def __init__(self, project_root: Path):
        super().__init__(
            name="list_directory",
            description="List contents of a directory"
        )
        self.project_root = project_root
    
    async def execute(self, path: str = "") -> Dict[str, Any]:
        """List directory contents"""
        try:
            # Security: ensure path is within project_root
            if path:
                full_path = (self.project_root / path).resolve()
                if not str(full_path).startswith(str(self.project_root.resolve())):
                    return {
                        "error": "Access denied: path is outside project root"
                    }
            else:
                full_path = self.project_root.resolve()
            
            if not full_path.exists():
                return {
                    "error": f"Path not found: {path}"
                }
            
            if not full_path.is_dir():
                return {
                    "error": f"Path is not a directory: {path}"
                }
            
            items = []
            for item in full_path.iterdir():
                # Skip hidden files and directories by default
                if item.name.startswith('.'):
                    continue
                
                item_info = {
                    "name": item.name,
                    "path": str(item.relative_to(self.project_root)),
                    "is_dir": item.is_dir(),
                    "size": item.stat().st_size if item.is_file() else None
                }
                items.append(item_info)
            
            # Sort: directories first, then files, both alphabetically
            items.sort(key=lambda x: (not x["is_dir"], x["name"].lower()))
            
            return {
                "path": path,
                "items": items,
                "count": len(items)
            }
        except Exception as e:
            logger.error(f"Error listing directory {path}: {e}")
            return {
                "error": f"Failed to list directory: {str(e)}"
            }
    
    def get_schema(self) -> Dict[str, Any]:
        """Get JSON schema for the tool"""
        return {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Path to the directory relative to project root (empty for root)"
                }
            }
        }


def register_file_tools(registry, project_root: Path):
    """Register all file tools with the registry"""
    registry.register(ReadFileTool(project_root))
    registry.register(WriteFileTool(project_root))
    registry.register(EditFileTool(project_root))
    registry.register(ListDirectoryTool(project_root))