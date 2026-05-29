"""
Codebase Search Service for Godot Codex
Provides file and content search capabilities for LLM agents
"""

import os
import re
import json
import aiofiles
from pathlib import Path
from typing import Dict, List, Any, Optional
import logging

logger = logging.getLogger(__name__)


class SearchService:
    """Service for searching files and content in the project"""
    
    def __init__(self, project_root: Path):
        self.project_root = project_root
        # Common file extensions to search by default
        self.default_extensions = {
            '.gd', '.gdc', '.gde',  # Godot
            '.py', '.js', '.ts', '.html', '.css',  # Web
            '.cpp', '.c', '.h', '.hpp',  # C/C++
            '.cs',  # C#
            '.java',  # Java
            '.rs',  # Rust
            '.go',  # Go
            '.txt', '.md', '.json', '.xml', '.yaml', '.yml'  # Text/Config
        }
        # Directories to ignore
        self.ignore_dirs = {
            '.git', '.godot', 'addons', '__pycache__', 'node_modules',
            '.vscode', '.idea', 'build', 'dist', 'bin', 'obj'
        }
        # Files to ignore
        self.ignore_files = {
            '*.pyc', '*.pyo', '*.pyd', '.DS_Store', 'Thumbs.db'
        }
    
    def _should_ignore_path(self, path: Path) -> bool:
        """Check if a path should be ignored during search"""
        # Check directory names
        for part in path.parts:
            if part in self.ignore_dirs:
                return True
        
        # Check file patterns
        file_name = path.name
        for pattern in self.ignore_files:
            if pattern.startswith('*'):
                if file_name.endswith(pattern[1:]):
                    return True
            elif file_name == pattern:
                return True
        
        return False
    
    def _should_search_file(self, file_path: Path, extensions: Optional[List[str]] = None) -> bool:
        """Check if a file should be searched based on extension"""
        if self._should_ignore_path(file_path):
            return False
        
        if not file_path.is_file():
            return False
        
        # If specific extensions provided, check against them
        if extensions:
            return file_path.suffix.lower() in [ext.lower() for ext in extensions]
        
        # Otherwise, use default extensions
        return file_path.suffix.lower() in self.default_extensions
    
    async def grep_search(
        self,
        pattern: str,
        path: str = "",
        extensions: Optional[List[str]] = None,
        case_sensitive: bool = False,
        context_lines: int = 2,
        limit: int = 100
    ) -> Dict[str, Any]:
        """
        Search for content matching a regex pattern (like grep)
        
        Args:
            pattern: Regex pattern to search for
            path: Relative path to search in (empty for project root)
            extensions: List of file extensions to search (empty for default)
            case_sensitive: Whether search should be case-sensitive
            context_lines: Number of context lines to include before/after match
            limit: Maximum number of matches to return
            
        Returns:
            Dictionary with search results
        """
        try:
            # Compile regex pattern
            flags = 0 if case_sensitive else re.IGNORECASE
            regex = re.compile(pattern, flags)
            
            # Determine search directory
            search_dir = (self.project_root / path).resolve() if path else self.project_root
            if not str(search_dir).startswith(str(self.project_root.resolve())):
                return {
                    "error": "Access denied: search path is outside project root"
                }
            
            if not search_dir.exists():
                return {
                    "error": f"Search path not found: {path}"
                }
            
            matches = []
            files_searched = 0
            
            # Walk through directory
            for root, dirs, files in os.walk(search_dir):
                # Filter out ignored directories
                dirs[:] = [d for d in dirs if not self._should_ignore_path(Path(root) / d)]
                
                for file_name in files:
                    file_path = Path(root) / file_name
                    
                    if not self._should_search_file(file_path, extensions):
                        continue
                    
                    files_searched += 1
                    
                    try:
                        async with aiofiles.open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                            lines = await f.readlines()
                        
                        # Search through lines
                        for i, line in enumerate(lines):
                            try:
                                line_content = line.rstrip('\n\r')
                                matches_found = list(regex.finditer(line_content))
                                
                                if matches_found:
                                    # Calculate context
                                    start_line = max(0, i - context_lines)
                                    end_line = min(len(lines), i + context_lines + 1)
                                    
                                    context_before = [
                                        lines[j].rstrip('\n\r') 
                                        for j in range(start_line, i)
                                    ]
                                    context_after = [
                                        lines[j].rstrip('\n\r') 
                                        for j in range(i + 1, end_line)
                                    ]
                                    
                                    for match in matches_found:
                                        if len(matches) >= limit:
                                            break
                                        
                                        matches.append({
                                            "file": str(file_path.relative_to(self.project_root)),
                                            "line": i + 1,  # 1-based line numbers
                                            "column": match.start() + 1,  # 1-based column
                                            "match": match.group(),
                                            "before_context": context_before,
                                            "after_context": context_after,
                                            "full_line": line_content
                                        })
                            except Exception:
                                # Skip lines that can't be processed
                                continue
                                
                    except Exception as e:
                        logger.warning(f"Could not read file {file_path}: {e}")
                        continue
                    
                    if len(matches) >= limit:
                        break
                
                if len(matches) >= limit:
                    break
            
            return {
                "pattern": pattern,
                "path": path,
                "files_searched": files_searched,
                "matches": matches,
                "total_matches": len(matches),
                "truncated": len(matches) >= limit
            }
            
        except re.error as e:
            return {
                "error": f"Invalid regex pattern: {str(e)}"
            }
        except Exception as e:
            logger.error(f"Error during grep search: {e}")
            return {
                "error": f"Search failed: {str(e)}"
            }
    
    async def glob_search(
        self,
        pattern: str,
        path: str = "",
        limit: int = 100
    ) -> Dict[str, Any]:
        """
        Search for files matching a glob pattern (like glob)
        
        Args:
            pattern: Glob pattern to match (e.g., "*.gd", "**/*.ts")
            path: Relative path to search in (empty for project root)
            limit: Maximum number of results to return
            
        Returns:
            Dictionary with search results
        """
        try:
            # Determine search directory
            search_dir = (self.project_root / path).resolve() if path else self.project_root
            if not str(search_dir).startswith(str(self.project_root.resolve())):
                return {
                    "error": "Access denied: search path is outside project root"
                }
            
            if not search_dir.exists():
                return {
                    "error": f"Search path not found: {path}"
                }
            
            matches = []
            files_searched = 0
            
            # Walk through directory
            for root, dirs, files in os.walk(search_dir):
                # Filter out ignored directories
                dirs[:] = [d for d in dirs if not self._should_ignore_path(Path(root) / d)]
                
                for file_name in files:
                    file_path = Path(root) / file_name
                    
                    if self._should_ignore_path(file_path):
                        continue
                    
                    files_searched += 1
                    
                    # Check if file matches the glob pattern
                    try:
                        # Convert to relative path for matching
                        rel_path = file_path.relative_to(search_dir)
                        # Simple glob matching - for production, consider using pathlib's match
                        if self._simple_glob_match(str(rel_path), pattern):
                            matches.append({
                                "file": str(file_path.relative_to(self.project_root)),
                                "path": str(file_path.relative_to(self.project_root)),
                                "name": file_name,
                                "is_dir": False,
                                "size": file_path.stat().st_size if file_path.exists() else 0
                            })
                    except Exception:
                        # If we can't get stats, still include the file
                        matches.append({
                            "file": str(file_path.relative_to(self.project_root)),
                            "path": str(file_path.relative_to(self.project_root)),
                            "name": file_name,
                            "is_dir": False,
                            "size": 0
                        })
                    
                    if len(matches) >= limit:
                        break
                
                if len(matches) >= limit:
                    break
            
            # Sort matches by file path
            matches.sort(key=lambda x: x["file"])
            
            return {
                "pattern": pattern,
                "path": path,
                "files_searched": files_searched,
                "matches": matches,
                "total_matches": len(matches),
                "truncated": len(matches) >= limit
            }
            
        except Exception as e:
            logger.error(f"Error during glob search: {e}")
            return {
                "error": f"Search failed: {str(e)}"
            }
    
    def _simple_glob_match(self, text: str, pattern: str) -> bool:
        """Simple glob pattern matching (supports * and ?)"""
        # Convert glob pattern to regex
        regex_pattern = ""
        i = 0
        while i < len(pattern):
            if pattern[i] == '*':
                regex_pattern += ".*"
                i += 1
            elif pattern[i] == '?':
                regex_pattern += "."
                i += 1
            elif pattern[i] == '.':
                regex_pattern += "\\."
                i += 1
            else:
                # Escape special regex characters
                if pattern[i] in '.^$+{}[]\\|()':
                    regex_pattern += '\\' + pattern[i]
                else:
                    regex_pattern += pattern[i]
                i += 1
        
        try:
            regex = re.compile(regex_pattern)
            return bool(regex.match(text))
        except re.error:
            # Fallback to simple string matching if regex fails
            return pattern in text


# Global search service instance (will be initialized per project)
search_service: Optional[SearchService] = None


def init_search_service(project_root: Path) -> SearchService:
    """Initialize search service for a project"""
    global search_service
    search_service = SearchService(project_root)
    logger.info(f"Search service initialized for project: {project_root}")
    return search_service


def get_search_service() -> Optional[SearchService]:
    """Get the global search service"""
    return search_service