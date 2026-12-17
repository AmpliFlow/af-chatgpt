# Connect ChatGPT to AmpliFlow

Use AmpliFlow's hosted Model Context Protocol (MCP) server. You don't need to install anything from this repository.

## Set up the connection

1. In ChatGPT, open **Plugins** and select **Add** → **Add custom MCP server**.
2. Enter `AmpliFlow` as the name and `https://mcp.ampliflow.com/mcp` as the server URL.
3. Choose **OAuth**, review the connection details and select **Create as a plugin**.
4. Continue to AmpliFlow. Enter your tenant name or URL and sign in with your AmpliFlow account.
5. Start a new conversation, select `@AmpliFlow` and ask: "Which projects can I see?"

Check the conversation activity for an AmpliFlow call. Your AmpliFlow permissions determine which records you can access. Only request data your organization allows you to share with ChatGPT.

If you don't see **Add custom MCP server**, check with your workspace administrator or see [OpenAI's setup guide](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt).

Other clients that support remote MCP servers and OAuth can use the same server URL.
