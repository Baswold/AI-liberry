"""
AI Client for AI Library
Handles communication with different AI providers (local models, APIs)
"""

import requests
import json
from typing import Dict, Any, Optional
from logger_config import LoggerMixin
from ai_cache import AICache
from retry_utils import retry_with_exponential_backoff, RetryableError

class AIClient(LoggerMixin):
    def __init__(self, config: Dict[str, Any], enable_cache: bool = True):
        self.ai_type = config.get('aiType', '')
        self.api_key = config.get('apiKey', '')
        self.api_provider = config.get('apiProvider', 'openai')  # 'openai', 'anthropic', etc.
        self.local_endpoint = config.get('localEndpoint', 'http://localhost:11434')
        self.enable_cache = enable_cache

        # Initialize cache
        if self.enable_cache:
            self.cache = AICache(cache_ttl_days=30, max_cache_size_mb=100)
            self.logger.info("AI response caching enabled")
        else:
            self.cache = None

        self.logger.info(f"Initializing AI client with type: {self.ai_type}")

        # Validate configuration
        if self.ai_type == 'api' and not self.api_key:
            self.logger.error("API key is required for API-based AI")
            raise ValueError("API key is required for API-based AI")
        elif self.ai_type == 'local' and not self.local_endpoint:
            self.logger.error("Local endpoint is required for local AI")
            raise ValueError("Local endpoint is required for local AI")

        self.logger.debug(f"AI client initialized successfully")
    
    def generate_description(self, file_path: str, file_content: str = None, metadata: Dict = None) -> str:
        """Generate a description for a file"""
        try:
            self.logger.debug(f"Generating description for: {file_path}")

            # Create prompt based on available information
            prompt = self._create_description_prompt(file_path, file_content, metadata)

            # Check cache first
            if self.cache:
                cached_response = self.cache.get(prompt, context={'type': 'description'})
                if cached_response:
                    self.logger.debug(f"Using cached description for: {file_path}")
                    return cached_response.strip()

            # Get response from AI
            response = self._call_ai(prompt)

            # Cache the response
            if self.cache:
                self.cache.set(prompt, response, context={'type': 'description'})

            self.logger.debug(f"Description generated successfully for: {file_path}")
            return response.strip()

        except Exception as e:
            self.logger.error(f"Error generating description for {file_path}: {e}", exc_info=True)
            return f"File: {file_path.split('/')[-1]}"
    
    def search_query(self, query: str, file_descriptions: list) -> Dict[str, Any]:
        """Process a search query and return relevant files"""
        try:
            self.logger.info(f"Processing search query: {query}")
            prompt = self._create_search_prompt(query, file_descriptions)

            # Check cache first
            if self.cache:
                cached_response = self.cache.get(prompt, context={'type': 'search', 'query': query})
                if cached_response:
                    self.logger.debug(f"Using cached search results for: {query}")
                    # Parse cached response
                    result = self._parse_search_response(cached_response, query)
                    self.logger.debug(f"Search query processed (cached), found {len(result.get('file_numbers', []))} matches")
                    return result

            response = self._call_ai(prompt)

            # Cache the response
            if self.cache:
                self.cache.set(prompt, response, context={'type': 'search', 'query': query})

            # Parse the AI response
            result = self._parse_search_response(response, query)
            self.logger.debug(f"Search query processed, found {len(result.get('file_numbers', []))} matches")
            return result

        except Exception as e:
            self.logger.error(f"Error processing search query: {e}", exc_info=True)
            return {
                'message': "I encountered an error while searching. Please try again.",
                'files': []
            }
    
    def _create_description_prompt(self, file_path: str, file_content: str = None, metadata: Dict = None) -> str:
        """Create a prompt for file description generation"""
        filename = file_path.split('/')[-1]
        
        prompt = f"Describe this file in 1-2 sentences for search purposes:\n"
        prompt += f"Filename: {filename}\n"
        
        if metadata:
            if 'size' in metadata:
                prompt += f"Size: {metadata['size']} bytes\n"
            if 'modified' in metadata:
                prompt += f"Modified: {metadata['modified']}\n"
            if 'file_type' in metadata:
                prompt += f"Type: {metadata['file_type']}\n"
        
        if file_content:
            # Limit content to avoid token limits
            content_preview = file_content[:2000] + "..." if len(file_content) > 2000 else file_content
            prompt += f"Content preview: {content_preview}\n"
        
        prompt += "\nProvide a concise description focusing on what this file contains and what someone might search for to find it:"
        
        return prompt
    
    def _create_search_prompt(self, query: str, file_descriptions: list) -> str:
        """Create a prompt for search query processing"""
        prompt = f"User is searching for: '{query}'\n\n"
        prompt += "Here are the available files with their descriptions:\n\n"
        
        for i, file_info in enumerate(file_descriptions[:50]):  # Limit to avoid token limits
            prompt += f"{i+1}. {file_info['name']} - {file_info['description']}\n"
        
        prompt += f"\nBased on the user's query '{query}', which files are most relevant? "
        prompt += "Respond with a helpful message and list the relevant file numbers (if any). "
        prompt += "Format your response as: MESSAGE: [your helpful message] FILES: [comma-separated list of file numbers, or 'none' if no matches]"
        
        return prompt
    
    def _call_ai(self, prompt: str) -> str:
        """Call the appropriate AI service"""
        if self.ai_type == 'api':
            return self._call_api(prompt)
        elif self.ai_type == 'local':
            return self._call_local(prompt)
        else:
            raise ValueError(f"Unknown AI type: {self.ai_type}")
    
    @retry_with_exponential_backoff(
        max_retries=3,
        initial_delay=2.0,
        backoff_factor=2.0,
        max_delay=30.0,
        exceptions=(requests.exceptions.RequestException, requests.exceptions.Timeout, RetryableError)
    )
    def _call_api(self, prompt: str) -> str:
        """Call external API (OpenAI, Anthropic, etc.)"""
        if self.api_provider == 'anthropic':
            return self._call_anthropic(prompt)
        else:
            return self._call_openai(prompt)

    def _call_openai(self, prompt: str) -> str:
        """Call OpenAI API"""
        self.logger.debug("Calling OpenAI API")

        headers = {
            'Authorization': f'Bearer {self.api_key}',
            'Content-Type': 'application/json'
        }

        data = {
            'model': 'gpt-3.5-turbo',  # Default model
            'messages': [
                {'role': 'user', 'content': prompt}
            ],
            'max_tokens': 500,
            'temperature': 0.3
        }

        try:
            response = requests.post(
                'https://api.openai.com/v1/chat/completions',
                headers=headers,
                json=data,
                timeout=30
            )

            # Check for rate limiting
            if response.status_code == 429:
                self.logger.warning("Rate limit exceeded, will retry...")
                raise RetryableError("Rate limit exceeded")

            response.raise_for_status()

            result = response.json()
            self.logger.debug("OpenAI API call successful")
            return result['choices'][0]['message']['content']

        except requests.exceptions.RequestException as e:
            self.logger.error(f"OpenAI API call error: {e}")
            raise

    def _call_anthropic(self, prompt: str) -> str:
        """Call Anthropic Claude API"""
        self.logger.debug("Calling Anthropic Claude API")

        headers = {
            'x-api-key': self.api_key,
            'Content-Type': 'application/json',
            'anthropic-version': '2023-06-01'
        }

        data = {
            'model': 'claude-3-haiku-20240307',  # Fast and cost-effective model
            'messages': [
                {'role': 'user', 'content': prompt}
            ],
            'max_tokens': 500,
            'temperature': 0.3
        }

        try:
            response = requests.post(
                'https://api.anthropic.com/v1/messages',
                headers=headers,
                json=data,
                timeout=30
            )

            # Check for rate limiting
            if response.status_code == 429:
                self.logger.warning("Rate limit exceeded, will retry...")
                raise RetryableError("Rate limit exceeded")

            response.raise_for_status()

            result = response.json()
            self.logger.debug("Anthropic API call successful")

            # Extract text from Claude's response format
            if 'content' in result and len(result['content']) > 0:
                return result['content'][0]['text']
            else:
                raise ValueError("Unexpected response format from Claude API")

        except requests.exceptions.RequestException as e:
            self.logger.error(f"Anthropic API call error: {e}")
            raise
    
    @retry_with_exponential_backoff(
        max_retries=3,
        initial_delay=1.0,
        backoff_factor=2.0,
        max_delay=10.0,
        exceptions=(requests.exceptions.RequestException, requests.exceptions.Timeout)
    )
    def _call_local(self, prompt: str) -> str:
        """Call local AI model (Ollama, etc.)"""
        try:
            self.logger.debug(f"Calling local AI model at {self.local_endpoint}")

            # Ollama API format
            data = {
                'model': 'llama2',  # Default model - user should configure this
                'prompt': prompt,
                'stream': False
            }

            response = requests.post(
                f'{self.local_endpoint}/api/generate',
                json=data,
                timeout=60
            )
            response.raise_for_status()

            result = response.json()
            self.logger.debug("Local AI call successful")
            return result.get('response', '')

        except requests.exceptions.RequestException as e:
            self.logger.error(f"Local AI call error: {e}")
            raise
    
    def _parse_search_response(self, response: str, query: str) -> Dict[str, Any]:
        """Parse AI search response"""
        try:
            self.logger.debug("Parsing AI search response")

            # Look for MESSAGE: and FILES: patterns
            message_start = response.find('MESSAGE:')
            files_start = response.find('FILES:')
            
            if message_start != -1 and files_start != -1:
                message = response[message_start + 8:files_start].strip()
                files_text = response[files_start + 6:].strip()
                
                # Parse file numbers
                file_numbers = []
                if files_text.lower() != 'none':
                    try:
                        file_numbers = [int(x.strip()) for x in files_text.split(',') if x.strip().isdigit()]
                    except:
                        pass
                
                return {
                    'message': message,
                    'file_numbers': file_numbers
                }
            else:
                # Fallback parsing
                return {
                    'message': response,
                    'file_numbers': []
                }

        except Exception as e:
            self.logger.error(f"Error parsing search response: {e}", exc_info=True)
            return {
                'message': f"I found some information related to '{query}', but had trouble formatting the response.",
                'file_numbers': []
            }

    def get_cache_stats(self) -> Dict[str, Any]:
        """Get cache statistics"""
        if self.cache:
            return self.cache.get_stats()
        return {'message': 'Caching is disabled'}

    def clear_cache(self):
        """Clear all cached responses"""
        if self.cache:
            self.cache.clear_all()
            self.logger.info("AI cache cleared")
        else:
            self.logger.warning("Caching is disabled, nothing to clear")

