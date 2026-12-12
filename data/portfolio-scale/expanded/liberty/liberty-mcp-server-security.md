# Securing an MCP server

## Source lines 25 to 25

Without the `<protectedResourceMetadata>` sub-element, token validation still works, but clients must be preconfigured with the authorization server details — they cannot discover it automatically.

## Source lines 40 to 40

Any MCP client that implements the specification can complete this flow automatically without requiring the user to configure the authorization server details in the client.

## Source lines 59 to 59

To protect the MCP endpoint, configure `<openidConnectClient>` with `inboundPropagation="required"` and an `<authFilter>` that covers only the MCP endpoint path. This restricts bearer-token validation to the MCP endpoint path. All other paths, including `/.well-known/oauth-protected-resource`, remain unauthenticated so that clients can read the metadata document without a token.
