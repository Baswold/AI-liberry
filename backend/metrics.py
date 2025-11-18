"""
Performance metrics and monitoring for AI Library
Tracks and reports performance statistics
"""

import time
import functools
from typing import Dict, Any, Callable
from collections import defaultdict
from datetime import datetime
from logger_config import get_logger

logger = get_logger('metrics')


class PerformanceMetrics:
    """Track performance metrics across the application"""

    def __init__(self):
        self.metrics = defaultdict(list)
        self.counters = defaultdict(int)
        self.start_time = time.time()

    def record_duration(self, operation: str, duration: float):
        """Record the duration of an operation"""
        self.metrics[f"{operation}_duration"].append(duration)
        logger.debug(f"{operation} took {duration:.3f}s")

    def increment_counter(self, counter: str, amount: int = 1):
        """Increment a counter"""
        self.counters[counter] += amount

    def get_stats(self, operation: str) -> Dict[str, Any]:
        """Get statistics for an operation"""
        durations = self.metrics.get(f"{operation}_duration", [])

        if not durations:
            return {}

        return {
            'count': len(durations),
            'total': sum(durations),
            'average': sum(durations) / len(durations),
            'min': min(durations),
            'max': max(durations)
        }

    def get_all_stats(self) -> Dict[str, Any]:
        """Get all statistics"""
        stats = {
            'uptime_seconds': time.time() - self.start_time,
            'counters': dict(self.counters),
            'operations': {}
        }

        # Get stats for all operations
        operations = set(key.replace('_duration', '') for key in self.metrics.keys())
        for op in operations:
            stats['operations'][op] = self.get_stats(op)

        return stats

    def reset(self):
        """Reset all metrics"""
        self.metrics.clear()
        self.counters.clear()
        logger.info("Metrics reset")


# Global metrics instance
metrics = PerformanceMetrics()


def track_performance(operation_name: str = None):
    """
    Decorator to track performance of a function

    Args:
        operation_name: Name of the operation (defaults to function name)
    """

    def decorator(func: Callable) -> Callable:
        op_name = operation_name or func.__name__

        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            start_time = time.time()

            try:
                result = func(*args, **kwargs)
                metrics.increment_counter(f"{op_name}_success")
                return result

            except Exception as e:
                metrics.increment_counter(f"{op_name}_error")
                raise

            finally:
                duration = time.time() - start_time
                metrics.record_duration(op_name, duration)

        return wrapper

    return decorator


def get_system_metrics() -> Dict[str, Any]:
    """Get system-level metrics"""
    import psutil
    import platform

    try:
        process = psutil.Process()

        return {
            'system': {
                'platform': platform.system(),
                'python_version': platform.python_version(),
                'cpu_percent': psutil.cpu_percent(interval=0.1),
                'memory_percent': psutil.virtual_memory().percent,
                'disk_usage_percent': psutil.disk_usage('/').percent
            },
            'process': {
                'memory_mb': process.memory_info().rss / (1024 * 1024),
                'cpu_percent': process.cpu_percent(),
                'num_threads': process.num_threads(),
                'open_files': len(process.open_files())
            }
        }

    except Exception as e:
        logger.error(f"Error getting system metrics: {e}")
        return {}
