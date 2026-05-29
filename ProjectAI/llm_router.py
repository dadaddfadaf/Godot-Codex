"""
LLM Router for Godot Codex
Routes LLM requests to appropriate providers based on agent configuration
"""

from typing import Dict, Any, Optional, List
from llm_client import BaseLLMClient, create_llm_client, LLMMessage
import json


class LLMRouter:
    """Routes LLM requests to appropriate providers"""
    
    def __init__(self):
        self.clients: Dict[str, BaseLLMClient] = {}
        self.default_provider = "openai"
        self.default_model = "gpt-4"
    
    def register_client(self, agent_name: str, provider: str, api_key: str, model: str):
        """Register an LLM client for a specific agent"""
        client_key = f"{agent_name}:{provider}:{model}"
        if client_key not in self.clients:
            try:
                client = create_llm_client(provider, api_key, model)
                self.clients[client_key] = client
            except Exception as e:
                print(f"Failed to create LLM client for {agent_name}: {e}")
    
    def get_client(self, agent_name: str, provider: Optional[str] = None, model: Optional[str] = None) -> Optional[BaseLLMClient]:
        """Get LLM client for agent, with fallback to defaults"""
        # Try exact match first
        if provider and model:
            client_key = f"{agent_name}:{provider}:{model}"
            if client_key in self.clients:
                return self.clients[client_key]
        
        # Try to find any client for this agent
        for key, client in self.clients.items():
            if key.startswith(f"{agent_name}:"):
                return client
        
        # Fallback to default
        default_key = f"default:{self.default_provider}:{self.default_model}"
        if default_key in self.clients:
            return self.clients[default_key]
        
        return None
    
    async def chat_completion(
        self,
        agent_name: str,
        messages: List[LLMMessage],
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        stream: bool = False,
        provider: Optional[str] = None,
        model: Optional[str] = None
    ):
        """Route chat completion request to appropriate LLM client"""
        client = self.get_client(agent_name, provider, model)
        if not client:
            raise ValueError(f"No LLM client available for agent {agent_name}")
        
        async for response in client.chat_completion(
            messages=messages,
            tools=tools,
            temperature=temperature,
            max_tokens=max_tokens,
            stream=stream
        ):
            yield response
    
    def count_tokens(self, agent_name: str, text: str) -> int:
        """Count tokens using agent's client"""
        client = self.get_client(agent_name)
        if client:
            return client.count_tokens(text)
        # Fallback approximation
        return len(text) // 4
    
    async def close_all(self):
        """Close all LLM clients"""
        for client in self.clients.values():
            await client.close()
        self.clients.clear()


# Global router instance
llm_router = LLMRouter()