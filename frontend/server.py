"""
Simple HTTP server script to serve the MEDNEX Multi-Role Web Frontend on http://localhost:3000
"""

import http.server
import socketserver
import os
import sys

PORT = 3000
WEB_DIR = os.path.join(os.path.dirname(__file__), "web")

class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=WEB_DIR, **kwargs)

if __name__ == "__main__":
    print(f"🏥 MEDNEX Web Frontend starting on http://localhost:{PORT}")
    print(f"📁 Serving files from: {WEB_DIR}")
    try:
        with socketserver.TCPServer(("", PORT), Handler) as httpd:
            httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server.")
        sys.exit(0)
