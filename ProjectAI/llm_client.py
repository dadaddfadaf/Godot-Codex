"""
LLM Client for Godot Codex
Supports OpenAI and Anthropic APIs with streaming and function calling
"""

import json
import asyncio
from abc import ABC, abstractmethod
from typing import AsyncGenerator, Dict, Any, List, Optional
from dataclasses import dataclass
import httpx
import tiktoken


@dataclass
class LLMMessage:
    role: str  # "system", "user", "assistant"
    content: str
    name: Optional[str] = None


@dataclass
class LLMToolCall:
    id: str
    type: str  # "function"
    function: Dict[str, Any]


@dataclass
class LLMResponse:
    content: Optional[str] = None
    tool_calls: List[LLMToolCall] = None
    finish_reason: Optional[str] = None
    
    def __post_init__(self):
        if self.tool_calls is None:
            self.tool_calls = []


class BaseLLMClient(ABC):
    """Abstract base class for LLM clients"""
    
    def __init__(self, api_key: str, model: str):
        self.api_key = api_key
        self.model = model
        self.client = httpx.AsyncClient(timeout=120.0)
    
    @abstractmethod
    async def chat_completion(
        self,
        messages: List[LLMMessage],
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        stream: bool = False
    ) -> AsyncGenerator[LLMResponse, None]:
        """Generate chat completion with optional streaming"""
        pass
    
    @abstractmethod
    def count_tokens(self, text: str) -> int:
        """Count tokens in text"""
        pass
    
    async def close(self):
        await self.client.aclose()


class OpenAIClient(BaseLLMClient):
    """OpenAI API client"""
    
    def __init__(self, api_key: str, model: str = "gpt-4"):
        super().__init__(api_key, model)
        self.base_url = "https://api.openai/v1"
        # Initialize tokenizer for token counting
        try:
            self.encoding = tiktoken.encoding_for_model(model)
        except KeyError:
            # Fallback to cl100k_base for unknown models
            self.encoding = tiktoken.get_encoding("cl100k_base")
    
    async def chat_completion(
        self,
        messages: List[LLMMessage],
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        stream: bool = False
    ) -> AsyncGenerator[LLMResponse, None]:
        """OpenAI chat completion with streaming support"""
        
        # Convert messages to OpenAI format
        openai_messages = []
        for msg in messages:
            openai_msg = {"role": msg.role, "content": msg.content}
            if msg.name:
                openai_msg["name"] = msg.name
            openai_messages.append(openai_msg)
        
        payload = {
            "model": self.model,
            "messages": openai_messages,
            "temperature": temperature,
            "stream": stream
        }
        
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        
        if max_tokens:
            payload["max_tokens"] = max_tokens
        
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        
        async with self.client.stream(
            "POST",
            f"{self.base_url}/chat/completions",
            json=payload,
            headers=headers
        ) as response:
            response.raise_for_status()
            
            async for line in response.aiter_lines():
                if line.startswith("data: "):
                    data = line[6:]  # Remove "data: " prefix
                    if data.strip() == "[DONE]":
                        break
                    
                    try:
                        chunk = json.loads(data)
                        choice = chunk["choices"][0]
                        
                        # Extract content
                        content = choice.get("delta", {}).get("content")
                        
                        # Extract tool calls
                        tool_calls = []
                        if "delta" in choice and "tool_calls" in choice["delta"]:
                            for tc in choice["delta"]["tool_calls"]:
                                tool_calls.append(LLMToolCall(
                                    id=tc.get("id", ""),
                                    type=tc.get("type", "function"),
                                    function=tc.get("function", {})
                                ))
                        
                        yield LLMResponse(
                            content=content,
                            tool_calls=tool_calls,
                            finish_reason=choice.get("finish_reason")
                        )
                    except json.JSONDecodeError:
                        continue
    
    def count_tokens(self, text: str) -> int:
        """Count tokens using tiktoken"""
        return len(self.encoding.encode(text))


class AnthropicClient(BaseLLMClient):
    """Anthropic API client"""
    
    def __init__(self, api_key: str, model: str = "claude-3-opus-20240229"):
        super().__init__(api_key, model)
        self.base_url = "https://api.anthropic/v1"
        # For Anthropic, we'll use a simple approximation for now
        # In production, you'd want to use their tokenizer
        self.encoding = None
    
    async def chat_completion(
        self,
        messages: List[LLMMessage],
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        stream: bool = False
    ) -> AsyncGenerator[LLMResponse, None]:
        """Anthropic chat completion with streaming support"""
        
        # Convert messages to Anthropic format
        # Anthropic expects: system prompt + user/assistant alternating
        system_prompt = ""
        anthropic_messages = []
        
        for msg in messages:
            if msg.role == "system":
                system_prompt = msg.content
            else:
                anthropic_messages.append({
                    "role": msg.role,
                    "content": msg.content
                })
        
        payload = {
            "model": self.model,
            "max_tokens": max_tokens or 4096,
            "temperature": temperature,
            "system": system_prompt,
            "messages": anthropic_messages,
            "stream": stream
        }
        
        if tools:
            payload["tools"] = tools
        
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json"
        }
        
        async with self.client.stream(
            "POST",
            f"{self.base_url}/messages",
            json=payload,
            headers=headers
        ) as response:
            response.raise_for_status()
            
            async for line in response.aiter_lines():
                if line.startswith("data: "):
                    data = line[6:]  # Remove "data: " prefix
                    
                    try:
                        event = json.loads(data)
                        event_type = event.get("type")
                        
                        if event_type == "content_block_delta":
                            delta = event.get("delta", {})
                            content = delta.get("text")
                            
                            yield LLMResponse(
                                content=content,
                                finish_reason=None
                            )
                        elif event_type == "message_stop":
                            yield LLMResponse(
                                content=None,
                                finish_reason=event.get("delta", {}).get("stop_reason")
                            )
                        elif event_type == "content_block_start":
                            # Handle tool use start
                            content_block = event.get("content_block", {})
                            if content_block.get("type") == "tool_use":
                                # For now, we'll yield a placeholder - full tool call handling
                                # would need to accumulate across events
                                pass
                                
                    except json.JSONDecodeError:
                        continue
    
    def count_tokens(self, text: str) -> int:
        """Approximate token count for Anthropic (4 chars per token)"""
        # This is a rough approximation - for production use Anthropic's tokenizer
        return len(text) // 4


def create_llm_client(provider: str, api_key: str, model: str) -> BaseLLMClient:
    """Factory function to create LLM client"""
    provider = provider.lower()
    if provider == "openai":
        return OpenAIClient(api_key, model)
    elif provider == "anthropic":
        return AnthropicClient(api_key, model)
    else:
        raise ValueError(f"Unsupported LLM provider: {provider}")