"""File storage package.

Per MY_PROJECT_ARCHITECTURE.md, the MVP uses local filesystem storage
(no S3/MinIO). local_storage.py defines the storage interface and its
local implementation; Phase 1's upload endpoint (app/api/v1/documents.py)
will depend on this interface, not on filesystem calls directly, so a
cloud-backed implementation could be swapped in later without touching
callers.
"""
