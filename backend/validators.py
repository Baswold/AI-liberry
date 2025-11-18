"""
Input validation and sanitization utilities for AI Library
Provides comprehensive validation for user inputs
"""

import re
import os
from pathlib import Path
from typing import Optional, Dict, Any
from logger_config import get_logger

logger = get_logger('validators')


class ValidationError(Exception):
    """Exception raised for validation errors"""
    pass


class InputValidator:
    """Comprehensive input validation"""

    # Maximum lengths for various inputs
    MAX_QUERY_LENGTH = 500
    MAX_PATH_LENGTH = 4096
    MAX_CONFIG_VALUE_LENGTH = 1000

    # Allowed file extensions (extensible)
    DANGEROUS_EXTENSIONS = {
        '.exe', '.bat', '.cmd', '.com', '.pif', '.scr', '.vbs', '.js',
        '.jar', '.msi', '.app', '.deb', '.rpm', '.dmg', '.pkg'
    }

    @staticmethod
    def validate_directory_path(path: str) -> str:
        """
        Validate and sanitize a directory path

        Args:
            path: Directory path to validate

        Returns:
            Sanitized absolute path

        Raises:
            ValidationError: If path is invalid
        """
        if not path:
            raise ValidationError("Directory path cannot be empty")

        if len(path) > InputValidator.MAX_PATH_LENGTH:
            raise ValidationError(f"Directory path too long (max {InputValidator.MAX_PATH_LENGTH} characters)")

        try:
            # Convert to Path object for better handling
            path_obj = Path(path).resolve()

            # Check if path exists
            if not path_obj.exists():
                raise ValidationError(f"Directory does not exist: {path}")

            # Check if it's actually a directory
            if not path_obj.is_dir():
                raise ValidationError(f"Path is not a directory: {path}")

            # Check for dangerous patterns
            path_str = str(path_obj)

            # Prevent traversal attempts
            if '..' in path_str:
                logger.warning(f"Potential path traversal attempt: {path}")

            # Check read permissions
            if not os.access(path_obj, os.R_OK):
                raise ValidationError(f"Directory is not readable: {path}")

            logger.info(f"Directory path validated: {path_str}")
            return path_str

        except Exception as e:
            if isinstance(e, ValidationError):
                raise
            raise ValidationError(f"Invalid directory path: {str(e)}")

    @staticmethod
    def validate_file_path(path: str, must_exist: bool = True) -> str:
        """
        Validate and sanitize a file path

        Args:
            path: File path to validate
            must_exist: Whether the file must exist

        Returns:
            Sanitized absolute path

        Raises:
            ValidationError: If path is invalid
        """
        if not path:
            raise ValidationError("File path cannot be empty")

        if len(path) > InputValidator.MAX_PATH_LENGTH:
            raise ValidationError(f"File path too long (max {InputValidator.MAX_PATH_LENGTH} characters)")

        try:
            path_obj = Path(path).resolve()

            if must_exist:
                if not path_obj.exists():
                    raise ValidationError(f"File does not exist: {path}")

                if not path_obj.is_file():
                    raise ValidationError(f"Path is not a file: {path}")

                # Check read permissions
                if not os.access(path_obj, os.R_OK):
                    raise ValidationError(f"File is not readable: {path}")

            # Check for dangerous file extensions
            if path_obj.suffix.lower() in InputValidator.DANGEROUS_EXTENSIONS:
                logger.warning(f"Potentially dangerous file extension: {path_obj.suffix}")

            return str(path_obj)

        except Exception as e:
            if isinstance(e, ValidationError):
                raise
            raise ValidationError(f"Invalid file path: {str(e)}")

    @staticmethod
    def validate_search_query(query: str) -> str:
        """
        Validate and sanitize a search query

        Args:
            query: Search query to validate

        Returns:
            Sanitized query

        Raises:
            ValidationError: If query is invalid
        """
        if not query:
            raise ValidationError("Search query cannot be empty")

        # Strip whitespace
        query = query.strip()

        if not query:
            raise ValidationError("Search query cannot be empty after trimming")

        if len(query) > InputValidator.MAX_QUERY_LENGTH:
            raise ValidationError(f"Search query too long (max {InputValidator.MAX_QUERY_LENGTH} characters)")

        # Remove potentially dangerous characters (SQL injection, XSS, etc.)
        # Allow alphanumeric, spaces, and common punctuation
        if not re.match(r'^[a-zA-Z0-9\s\.,\?!\'"\-_:;()\[\]]+$', query):
            # Log suspicious query
            logger.warning(f"Query contains unusual characters: {query}")

            # Sanitize by removing dangerous characters
            query = re.sub(r'[^a-zA-Z0-9\s\.,\?!\'"\-_:;()\[\]]', '', query)

        return query

    @staticmethod
    def validate_ai_config(config: Dict[str, Any]) -> Dict[str, Any]:
        """
        Validate AI configuration

        Args:
            config: Configuration dictionary

        Returns:
            Validated configuration

        Raises:
            ValidationError: If configuration is invalid
        """
        if not isinstance(config, dict):
            raise ValidationError("Configuration must be a dictionary")

        validated_config = {}

        # Validate AI type
        ai_type = config.get('aiType', '')
        if ai_type not in ['local', 'api']:
            raise ValidationError("AI type must be 'local' or 'api'")
        validated_config['aiType'] = ai_type

        # Validate based on type
        if ai_type == 'api':
            # Validate API key
            api_key = config.get('apiKey', '')
            if not api_key or not isinstance(api_key, str):
                raise ValidationError("API key is required for API-based AI")

            if len(api_key) > InputValidator.MAX_CONFIG_VALUE_LENGTH:
                raise ValidationError("API key too long")

            # Basic API key format validation
            if not re.match(r'^[a-zA-Z0-9\-_\.]+$', api_key):
                raise ValidationError("API key contains invalid characters")

            validated_config['apiKey'] = api_key

            # Validate API provider
            api_provider = config.get('apiProvider', 'openai')
            if api_provider not in ['openai', 'anthropic']:
                raise ValidationError("API provider must be 'openai' or 'anthropic'")
            validated_config['apiProvider'] = api_provider

        elif ai_type == 'local':
            # Validate local endpoint
            endpoint = config.get('localEndpoint', 'http://localhost:11434')
            if not endpoint or not isinstance(endpoint, str):
                raise ValidationError("Local endpoint is required for local AI")

            # Basic URL validation
            if not re.match(r'^https?://[\w\.\-:]+(:\d+)?(/.*)?$', endpoint):
                raise ValidationError("Invalid local endpoint URL format")

            validated_config['localEndpoint'] = endpoint

        logger.debug("AI configuration validated successfully")
        return validated_config

    @staticmethod
    def sanitize_filename(filename: str) -> str:
        """
        Sanitize a filename for safe storage

        Args:
            filename: Filename to sanitize

        Returns:
            Sanitized filename
        """
        # Remove path separators
        filename = filename.replace('/', '_').replace('\\', '_')

        # Remove potentially dangerous characters
        filename = re.sub(r'[^\w\s\-\.]', '', filename)

        # Limit length
        if len(filename) > 255:
            name, ext = os.path.splitext(filename)
            filename = name[:255-len(ext)] + ext

        return filename

    @staticmethod
    def validate_json_data(data: Any, max_depth: int = 10, max_size: int = 1_000_000) -> bool:
        """
        Validate JSON data for safety

        Args:
            data: JSON data to validate
            max_depth: Maximum nesting depth
            max_size: Maximum size in characters when serialized

        Returns:
            True if valid

        Raises:
            ValidationError: If data is invalid or unsafe
        """
        import json

        try:
            # Check serialization size
            serialized = json.dumps(data)
            if len(serialized) > max_size:
                raise ValidationError(f"JSON data too large (max {max_size} characters)")

            # Check nesting depth
            def check_depth(obj, current_depth=0):
                if current_depth > max_depth:
                    raise ValidationError(f"JSON nesting too deep (max {max_depth} levels)")

                if isinstance(obj, dict):
                    for value in obj.values():
                        check_depth(value, current_depth + 1)
                elif isinstance(obj, list):
                    for item in obj:
                        check_depth(item, current_depth + 1)

            check_depth(data)
            return True

        except json.JSONDecodeError as e:
            raise ValidationError(f"Invalid JSON data: {str(e)}")
        except RecursionError:
            raise ValidationError("JSON nesting too deep")
