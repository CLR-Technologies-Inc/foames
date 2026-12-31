The MCP stdio bridge and the PQ stress client accept only http(s) site URLs with a host, so a `file:`, `ftp:` or custom-scheme URL is refused before any request.
The benchmark dataset fetcher and the hosted-model picker send requests only to https URLs.
