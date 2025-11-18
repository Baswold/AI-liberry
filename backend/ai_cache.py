"""
AI Response Cache for AI Library
Caches AI responses to reduce costs and improve performance
"""

import sqlite3
import hashlib
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, Dict, Any
from logger_config import LoggerMixin


class AICache(LoggerMixin):
    """Cache for AI responses with automatic expiration"""

    def __init__(self, cache_ttl_days=30, max_cache_size_mb=100):
        """
        Initialize AI cache

        Args:
            cache_ttl_days: Number of days to keep cached responses (default: 30)
            max_cache_size_mb: Maximum cache size in MB (default: 100)
        """
        self.cache_path = Path.home() / '.ai_library' / 'ai_cache.db'
        self.cache_ttl_days = cache_ttl_days
        self.max_cache_size_mb = max_cache_size_mb
        self._init_cache()

    def _init_cache(self):
        """Initialize the cache database"""
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)

        with sqlite3.connect(self.cache_path) as conn:
            cursor = conn.cursor()

            # Create cache table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS ai_cache (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    cache_key TEXT UNIQUE NOT NULL,
                    prompt_hash TEXT NOT NULL,
                    response TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    last_accessed TEXT NOT NULL,
                    access_count INTEGER DEFAULT 1,
                    prompt_preview TEXT
                )
            ''')

            # Create index on cache_key for faster lookups
            cursor.execute('''
                CREATE INDEX IF NOT EXISTS idx_cache_key ON ai_cache(cache_key)
            ''')

            # Create index on created_at for cleanup operations
            cursor.execute('''
                CREATE INDEX IF NOT EXISTS idx_created_at ON ai_cache(created_at)
            ''')

            conn.commit()

        self.logger.info(f"AI cache initialized at {self.cache_path}")

    def _generate_cache_key(self, prompt: str, context: Optional[Dict] = None) -> str:
        """
        Generate a unique cache key for a prompt

        Args:
            prompt: The AI prompt
            context: Additional context that affects the response

        Returns:
            A unique cache key
        """
        # Combine prompt with context for unique key
        key_data = prompt

        if context:
            # Sort context to ensure consistent keys
            context_str = json.dumps(context, sort_keys=True)
            key_data = f"{prompt}||{context_str}"

        # Generate SHA256 hash
        return hashlib.sha256(key_data.encode('utf-8')).hexdigest()

    def get(self, prompt: str, context: Optional[Dict] = None) -> Optional[str]:
        """
        Get cached AI response if available and not expired

        Args:
            prompt: The AI prompt
            context: Additional context

        Returns:
            Cached response or None if not found or expired
        """
        cache_key = self._generate_cache_key(prompt, context)

        try:
            with sqlite3.connect(self.cache_path) as conn:
                cursor = conn.cursor()

                cursor.execute('''
                    SELECT response, created_at, access_count
                    FROM ai_cache
                    WHERE cache_key = ?
                ''', (cache_key,))

                result = cursor.fetchone()

                if result:
                    response, created_at, access_count = result

                    # Check if cache entry is expired
                    created_date = datetime.fromisoformat(created_at)
                    expiry_date = created_date + timedelta(days=self.cache_ttl_days)

                    if datetime.now() > expiry_date:
                        # Cache expired, delete it
                        self.logger.debug(f"Cache entry expired: {cache_key[:16]}...")
                        cursor.execute('DELETE FROM ai_cache WHERE cache_key = ?', (cache_key,))
                        conn.commit()
                        return None

                    # Update last accessed time and access count
                    cursor.execute('''
                        UPDATE ai_cache
                        SET last_accessed = ?, access_count = ?
                        WHERE cache_key = ?
                    ''', (datetime.now().isoformat(), access_count + 1, cache_key))
                    conn.commit()

                    self.logger.info(f"Cache hit: {cache_key[:16]}... (access count: {access_count + 1})")
                    return response

                self.logger.debug(f"Cache miss: {cache_key[:16]}...")
                return None

        except Exception as e:
            self.logger.error(f"Error retrieving from cache: {e}", exc_info=True)
            return None

    def set(self, prompt: str, response: str, context: Optional[Dict] = None):
        """
        Cache an AI response

        Args:
            prompt: The AI prompt
            response: The AI response
            context: Additional context
        """
        cache_key = self._generate_cache_key(prompt, context)
        prompt_hash = hashlib.md5(prompt.encode('utf-8')).hexdigest()

        # Create a preview of the prompt (first 200 chars)
        prompt_preview = prompt[:200] + "..." if len(prompt) > 200 else prompt

        try:
            with sqlite3.connect(self.cache_path) as conn:
                cursor = conn.cursor()

                now = datetime.now().isoformat()

                cursor.execute('''
                    INSERT OR REPLACE INTO ai_cache
                    (cache_key, prompt_hash, response, created_at, last_accessed, access_count, prompt_preview)
                    VALUES (?, ?, ?, ?, ?, 1, ?)
                ''', (cache_key, prompt_hash, response, now, now, prompt_preview))

                conn.commit()

            self.logger.debug(f"Cached response: {cache_key[:16]}...")

            # Check cache size and cleanup if needed
            self._cleanup_if_needed()

        except Exception as e:
            self.logger.error(f"Error caching response: {e}", exc_info=True)

    def _cleanup_if_needed(self):
        """Clean up old cache entries if cache is too large"""
        try:
            # Check cache size
            cache_size_bytes = self.cache_path.stat().st_size
            cache_size_mb = cache_size_bytes / (1024 * 1024)

            if cache_size_mb > self.max_cache_size_mb:
                self.logger.warning(f"Cache size {cache_size_mb:.2f}MB exceeds limit {self.max_cache_size_mb}MB, cleaning up...")

                with sqlite3.connect(self.cache_path) as conn:
                    cursor = conn.cursor()

                    # Delete oldest entries (least recently accessed) until we're under the limit
                    cursor.execute('''
                        DELETE FROM ai_cache
                        WHERE id IN (
                            SELECT id FROM ai_cache
                            ORDER BY last_accessed ASC
                            LIMIT (SELECT COUNT(*) / 4 FROM ai_cache)
                        )
                    ''')

                    deleted = cursor.rowcount
                    conn.commit()

                    # Vacuum to reclaim space
                    cursor.execute('VACUUM')

                    self.logger.info(f"Cleaned up {deleted} old cache entries")

        except Exception as e:
            self.logger.error(f"Error during cache cleanup: {e}", exc_info=True)

    def clear_expired(self):
        """Manually clear all expired cache entries"""
        try:
            expiry_date = datetime.now() - timedelta(days=self.cache_ttl_days)

            with sqlite3.connect(self.cache_path) as conn:
                cursor = conn.cursor()

                cursor.execute('''
                    DELETE FROM ai_cache
                    WHERE created_at < ?
                ''', (expiry_date.isoformat(),))

                deleted = cursor.rowcount
                conn.commit()

                if deleted > 0:
                    cursor.execute('VACUUM')
                    self.logger.info(f"Cleared {deleted} expired cache entries")

        except Exception as e:
            self.logger.error(f"Error clearing expired cache: {e}", exc_info=True)

    def get_stats(self) -> Dict[str, Any]:
        """Get cache statistics"""
        try:
            with sqlite3.connect(self.cache_path) as conn:
                cursor = conn.cursor()

                # Total entries
                cursor.execute('SELECT COUNT(*) FROM ai_cache')
                total_entries = cursor.fetchone()[0]

                # Total access count
                cursor.execute('SELECT SUM(access_count) FROM ai_cache')
                total_accesses = cursor.fetchone()[0] or 0

                # Cache size
                cache_size_bytes = self.cache_path.stat().st_size
                cache_size_mb = cache_size_bytes / (1024 * 1024)

                # Hit rate (entries with access_count > 1)
                cursor.execute('SELECT COUNT(*) FROM ai_cache WHERE access_count > 1')
                cache_hits = cursor.fetchone()[0]

                hit_rate = (cache_hits / total_entries * 100) if total_entries > 0 else 0

                return {
                    'total_entries': total_entries,
                    'total_accesses': total_accesses,
                    'cache_size_mb': round(cache_size_mb, 2),
                    'hit_rate_percent': round(hit_rate, 2),
                    'max_size_mb': self.max_cache_size_mb,
                    'ttl_days': self.cache_ttl_days
                }

        except Exception as e:
            self.logger.error(f"Error getting cache stats: {e}", exc_info=True)
            return {}

    def clear_all(self):
        """Clear all cache entries"""
        try:
            with sqlite3.connect(self.cache_path) as conn:
                cursor = conn.cursor()
                cursor.execute('DELETE FROM ai_cache')
                conn.commit()
                cursor.execute('VACUUM')

            self.logger.info("All cache entries cleared")

        except Exception as e:
            self.logger.error(f"Error clearing cache: {e}", exc_info=True)
