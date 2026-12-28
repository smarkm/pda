from mcp.server.mcpserver import MCPServer
s = MCPServer("demo")

@s.tool()
def get_guide() -> str:
    """使用指南"""
    return "指南内容"

@s.tool()
def start_generation(title: str) -> str:
    """开始生成"""
    return "已开始 " + title

s.run()
