"""
Context Service for Godot Codex
Manages project context including CODEX.md, file context, and token counting
"""

import json
import aiofiles
from pathlib import Path
from typing import Dict, List, Optional, Any
import tiktoken
import logging

logger = logging.getLogger(__name__)


class ContextService:
    """Service for managing project context"""
    
    def __init__(self, project_root: Path):
        self.project_root = project_root
        self.codex_file = project_root / "CODEX.md"
        self.context_cache: Dict[str, Any] = {}
        # Initialize tokenizer for token counting
        try:
            self.encoding = tiktoken.get_encoding("cl100k_base")  # GPT-4 encoding
        except Exception:
            self.encoding = None
    
    async def load_codex(self) -> str:
        """Load CODEX.md file content"""
        if not self.codex_file.exists():
            return ""
        
        try:
            async with aiofiles.open(self.codex_file, 'r', encoding='utf-8') as f:
                content = await f.read()
            return content
        except Exception as e:
            logger.error(f"Failed to load CODEX.md: {e}")
            return ""
    
    async def save_codex(self, content: str) -> bool:
        """Save CODEX.md file content"""
        try:
            async with aiofiles.open(self.codex_file, 'w', encoding='utf-8') as f:
                await f.write(content)
            logger.info("CODEX.md saved successfully")
            return True
        except Exception as e:
            logger.error(f"Failed to save CODEX.md: {e}")
            return False
    
    async def get_project_structure(self, max_depth: int = 3) -> Dict[str, Any]:
        """Get project structure as a nested dictionary"""
        def _scan_directory(directory: Path, current_depth: int) -> Dict[str, Any]:
            if current_depth > max_depth:
                return {"__truncated__": True}
            
            result = {}
            try:
                for item in directory.iterdir():
                    # Skip hidden files and directories
                    if item.name.startswith('.'):
                        continue
                    # Skip common ignore patterns
                    if item.name in ['__pycache__', 'node_modules', '.git', '.godot', 'addons']:
                        continue
                    
                    if item.is_dir():
                        result[item.name] = {
                            "type": "directory",
                            "contents": _scan_directory(item, current_depth + 1)
                        }
                    else:
                        result[item.name] = {
                            "type": "file",
                            "size": item.stat().st_size
                        }
            except Exception as e:
                logger.error(f"Error scanning directory {directory}: {e}")
                result["__error__"] = str(e)
            
            return result
        
        return _scan_directory(self.project_root, 0)
    
    async def get_recent_changes(self, limit: int = 10) -> List[Dict[str, Any]]:
        """Get recent file changes from snapshots (if available)"""
        # This would integrate with the diff engine's snapshots
        # For now, return empty list
        return []
    
    async def build_context(
        self,
        session_id: str,
        include_codex: bool = True,
        include_structure: bool = True,
        include_recent_files: bool = True,
        max_tokens: int = 2000
    ) -> Dict[str, Any]:
        """Build context for LLM prompts"""
        context = {
            "project_root": str(self.project_root),
            "timestamp": datetime.utcnow().isoformat()
        }
        
        # Load CODEX.md
        if include_codex:
            codex_content = await self.load_codex()
            if codex_content:
                context["codex"] = codex_content
        
        # Get project structure
        if include_structure:
            structure = await self.get_project_structure()
            context["structure"] = structure
        
        # Get recent files from session (this would come from session storage)
        # For now, we'll skip this as it requires session integration
        
        # Count tokens and truncate if necessary
        context_json = json.dumps(context, indent=2)
        token_count = self.count_tokens(context_json)
        
        if token_count > max_tokens and self.encoding:
            # Simple truncation strategy - remove structure first, then codex
            if include_structure and token_count > max_tokens:
                context.pop("structure", None)
                context_json = json.dumps(context, indent=2)
                token_count = self.count_tokens(context_json)
            
            if include_codex and token_count > max_tokens:
                # Truncate CODEX content
                if "codex" in context:
                    lines = context["codex"].split('\n')
                    # Keep first and last lines, remove middle
                    if len(lines) > 10:
                        kept_lines = lines[:5] + ["... (content truncated) ..."] + lines[-5:]
                        context["codex"] = '\n'.join(kept_lines)
                        context_json = json.dumps(context, indent=2)
                        token_count = self.count_tokens(context_json)
        
        context["_token_count"] = token_count
        return context
    
    def count_tokens(self, text: str) -> int:
        """Count tokens in text"""
        if self.encoding:
            return len(self.encoding.encode(text))
        # Fallback approximation
        return len(text) // 4
    
    async def add_file_to_context(self, session_id: str, file_path: str) -> bool:
        """Add a file to session context (stored in session file)"""
        try:
            # Find session file
            for project_dir in self.project_root.rglob(".codex"):
                session_file = project_dir / "sessions" / f"{session_id}.json"
                if session_file.exists():
                    async with aiofiles.open(session_file, 'r+', encoding='utf-8') as f:
                        data = json.loads(await f.read())
                        context_files = data.get("context_files", [])
                        if file_path not in context_files:
                            context_files.append(file_path)
                            data["context_files"] = context_files
                            # Rewrite file
                            await f.seek(0)
                            await f.write(json.dumps(data, indent=2))
                            await f.truncate()
                    return True
        except Exception as e:
            logger.error(f"Failed to add file to context: {e}")
        return False
    
    async def get_context_files(self, session_id: str) -> List[str]:
        """Get list of files in session context"""
        try:
            # Find session file
            for project_dir in self.project_root.rglob(".codex"):
                session_file = project_dir / "sessions" / f"{session_id}.json"
                if session_file.exists():
                    async with aiofiles.open(session_file, 'r', encoding='utf-8') as f:
                        data = json.loads(await f.read())
                        return data.get("context_files", [])
        except Exception as e:
            logger.error(f"Failed to get context files: {e}")
        return []


# Global context service instance (will be initialized per project)
context_service: Optional[ContextService] = None


def init_context_service(project_root: Path) -> ContextService:
    """Initialize context service for a project"""
    global context_service
    context_service = ContextService(project_root)
    logger.info(f"Context service initialized for project: {project_root}")
    return context_service


def get_context_service() -> Optional[ContextService]:
    """Get the global context service"""
    return context_service