# Server configuration overview

## Source lines 13 to 15

The Open Liberty server configuration is made up of one mandatory file, the `server.xml` file, and a set of optional files.
The `server.xml` file must be well-formed XML and the root element must be `server`.
When the `server.xml` file is processed, any elements or attributes that are not understood are ignored.

## Source lines 36 to 37

The term _server configuration_ can be used to refer to all of the files that make up the server configuration or specifically to the configuration that's in the XML files.
If it's not clear in context, the term _server XML configuration_ might be used to refer to the configuration in the XML files.

## Source lines 69 to 69

If the same property is set in multiple locations, then the last value that is found is used. You can also specify these environment variables in the shell environment, but the `server.env` files take precedence over those variables.
