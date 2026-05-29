"""
Terminal Service for Godot Codex
Provides integrated terminal functionality for command execution
"""

import asyncio
import json
import os
import subprocess
import threading
import time
from typing import Dict, Any, Optional, Callable, List
from pathlib import Path
import logging
import sys

logger = logging.getLogger(__name__)


class TerminalSession:
    """Represents a single terminal session"""
    
    def __init__(self, session_id: str, cwd: Path, rows: int = 24, cols: int = 80):
        self.session_id = session_id
        self.cwd = cwd
        self.rows = rows
        self.cols = cols
        self.process: Optional[subprocess.Popen] = None
        self.is_active = False
        self.output_callback: Optional[Callable[[str], None]] = None
        self.exit_callback: Optional[Callable[[int], None]] = None
        self._read_thread: Optional[threading.Thread] = None
        self._write_queue: Optional[asyncio.Queue] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
    
    async def start(self, output_callback: Callable[[str], None], 
                   exit_callback: Callable[[int], None]):
        """Start the terminal session"""
        self.output_callback = output_callback
        self.exit_callback = exit_callback
        self._loop = asyncio.get_event_loop()
        
        # Determine the shell to use
        if sys.platform == "win32":
            # Use PowerShell on Windows for better ANSI support
            shell = ["powershell.exe", "-NoLogo", "-NoProfile"]
        else:
            # Use the default shell on Unix-like systems
            shell = [os.environ.get('SHELL', '/bin/bash')]
        
        # Create the process
        try:
            self.process = subprocess.Popen(
                shell,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,  # Combine stderr with stdout
                cwd=str(self.cwd),
                bufsize=0,  # Unbuffered
                universal_newlines=False,  # Work with bytes
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            )
        except Exception as e:
            logger.error(f"Failed to start terminal process: {e}")
            raise
        
        self.is_active = True
        
        # Start the read thread
        self._read_thread = threading.Thread(target=self._read_output, daemon=True)
        self._read_thread.start()
        
        # Start the write task
        self._write_queue = asyncio.Queue()
        asyncio.create_task(self._write_process())
    
    def _read_output(self):
        """Read output from the terminal process in a background thread"""
        if not self.process or not self.process.stdout:
            return
        
        try:
            while self.is_active and self.process.poll() is None:
                # Read data in chunks
                data = self.process.stdout.read(4096)
                if data:
                    try:
                        # Decode the data, replacing errors
                        decoded_data = data.decode('utf-8', errors='replace')
                        if self.output_callback and self._loop:
                            # Schedule the callback in the event loop
                            asyncio.run_coroutine_threadsafe(
                                self.output_callback(decoded_data),
                                self._loop
                            )
                    except Exception as e:
                        logger.error(f"Error decoding terminal output: {e}")
                else:
                    # No data, sleep a bit to avoid busy waiting
                    time.sleep(0.01)
            
            # Process has terminated, get the exit code
            if self.process:
                return_code = self.process.wait()
                if self.exit_callback and self._loop:
                    asyncio.run_coroutine_threadsafe(
                        self.exit_callback(return_code),
                        self._loop
                    )
        except Exception as e:
            logger.error(f"Error reading terminal output: {e}")
        finally:
            self.is_active = False
    
    async def _write_process(self):
        """Write data to the terminal process from the queue"""
        if not self.process or not self.process.stdin:
            return
        
        try:
            while self.is_active:
                # Get data from the queue
                data = await self._write_queue.get()
                if data is None:  # Sentinel to stop
                    break
                try:
                    # Write the data to the process stdin
                    self.process.stdin.write(data.encode('utf-8'))
                    self.process.stdin.flush()
                except (BrokenPipeError, OSError) as e:
                    logger.error(f"Error writing to terminal process: {e}")
                    break
        except Exception as e:
            logger.error(f"Error in terminal write task: {e}")
        finally:
            # Clean up
            if self.process and self.process.stdin:
                try:
                    self.process.stdin.close()
                except:
                    pass
    
    async def write(self, data: str):
        """Write data to the terminal"""
        if self.is_active and self._write_queue:
            await self._write_queue.put(data)
    
    async def terminate(self):
        """Terminate the terminal session"""
        if not self.is_active:
            return
        
        self.is_active = False
        
        # Signal the write task to stop
        if self._write_queue:
            await self._write_queue.put(None)
        
        # Terminate the process
        if self.process:
            try:
                self.process.terminate()
                # Wait for termination with timeout
                try:
                    self.process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait()
            except Exception as e:
                logger.error(f"Error terminating terminal process: {e}")
            finally:
                self.process = None
        
        # Wait for the read thread to finish
        if self._read_thread and self._read_thread.is_alive():
            self._read_thread.join(timeout=2)
        
        logger.info(f"Terminal session {self.session_id} terminated")


class TerminalManager:
    """Manages multiple terminal sessions"""
    
    def __init__(self):
        self.sessions: Dict[str, TerminalSession] = {}
    
    def create_session(self, session_id: str, cwd: Path, 
                      rows: int = 24, cols: int = 80) -> TerminalSession:
        """Create a new terminal session"""
        if session_id in self.sessions:
            # Terminate existing session
            self.sessions[session_id].terminate()
        
        session = TerminalSession(session_id, cwd, rows, cols)
        self.sessions[session_id] = session
        return session
    
    def get_session(self, session_id: str) -> Optional[TerminalSession]:
        """Get a terminal session by ID"""
        return self.sessions.get(session_id)
    
    def remove_session(self, session_id: str):
        """Remove and terminate a terminal session"""
        if session_id in self.sessions:
            self.sessions[session_id].terminate()
            del self.sessions[session_id]
    
    def list_sessions(self) -> List[str]:
        """List all active session IDs"""
        return list(self.sessions.keys())


# Global terminal manager instance
terminal_manager = TerminalManager()


def get_terminal_manager() -> TerminalManager:
    """Get the global terminal manager"""
    return terminal_manager