import sys

if len(sys.argv) > 1 and sys.argv[1] == "mcp":
    from .mcp_server import serve
    sys.exit(serve())

from .app import main

sys.exit(main())
