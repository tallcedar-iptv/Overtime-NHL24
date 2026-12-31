"""The AI bridge from source, from any folder: python <...>\\source\\bridge.py  (the exe has it as --bridge). docs/BRIDGE.md."""
import sys

from overtime_roster.ai import mcp

if __name__ == '__main__':
    sys.exit(mcp.main())
