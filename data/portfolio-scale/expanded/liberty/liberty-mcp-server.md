# MCP Servers

## Source lines 20 to 20

NOTE: The MCP protocol includes various features, but the `mcp-1.0` feature only supports tools. For more information, see <<supported-features>>.

## Source lines 188 to 188

NOTE: The class must be annotated with a CDI scope such as `@ApplicationScoped` or `@RequestScoped` for tools to be discovered. Liberty does not discover tools in unannotated classes.

## Source lines 248 to 248

A parameter is treated as optional if `required = false`, `defaultValue` is set, or the parameter type is `java.util.Optional<T>`, `OptionalInt`, `OptionalDouble`, or `OptionalLong`.
