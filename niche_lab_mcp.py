r"""Start the Niche Lab chatbot connector from any folder (chat apps launch servers from their own folder).

Point an MCP chat app at:  <repo>\.venv\Scripts\python.exe <repo>\niche_lab_mcp.py
"""
from niche_lab.mcp_server import main

if __name__ == "__main__":
    main()
