"""Configuration package — application settings and logging setup.

Exposes `settings`, the single, application-wide configuration instance.
Everything else in the app (core/, workers/, services/, ...) should import
`settings` from here rather than reading environment variables directly.
"""

from app.config.settings import settings

__all__ = ["settings"]
