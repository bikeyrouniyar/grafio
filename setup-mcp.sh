#!/bin/bash
# Grafio MCP — setup for Claude Code users
#
# Usage:
#   Local daemon:   bash setup-mcp.sh
#   Shared server:  GRAFIO_URL=http://grafio.internal:9742 bash setup-mcp.sh

set -e

GRAFIO_URL="${GRAFIO_URL:-http://127.0.0.1:9742}"
MCP_FILE="$HOME/.claude/.mcp.json"

# Install the MCP bridge
echo "Installing grafio-mcp..."
npm install -g grafio-mcp 2>/dev/null || {
  echo "npm install failed. Trying with sudo..."
  sudo npm install -g grafio-mcp
}

# Configure Claude Code
mkdir -p "$HOME/.claude"
cat > "$MCP_FILE" << EOF
{
  "mcpServers": {
    "grafio": {
      "command": "grafio-mcp",
      "env": {
        "GRAFIO_URL": "$GRAFIO_URL"
      }
    }
  }
}
EOF

echo ""
echo "✓ Grafio MCP configured"
echo "  Server URL: $GRAFIO_URL"
echo "  Config: $MCP_FILE"
echo ""
echo "Next: Restart Claude Code (Ctrl+Shift+P → 'Claude Code: Restart')"
echo "Then: /mcp should show 'grafio' with 6 tools"
