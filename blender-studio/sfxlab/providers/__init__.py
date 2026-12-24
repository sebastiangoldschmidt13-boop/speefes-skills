"""Search providers. Each module exposes NAME, search(query, licence_filter, max_seconds, limit) and get(id)."""
from . import freesound, internet_archive, opensoundlibrary, openverse, wikimedia

PROVIDERS = {m.NAME: m for m in (openverse, internet_archive, wikimedia, freesound, opensoundlibrary)}
