from .server import serve
from .watcher import Watcher

watcher = Watcher()
watcher.start()
serve(watcher)
