# Send bidirectional messages between services with WebSocket

## Source lines 15 to 15

The WebSocket protocol supports real-time bidirectional messaging between a client and server. The Open Liberty Jakarta WebSocket feature supports applications that use this protocol.

## Source lines 21 to 22

WebSocket is beneficial for applications that need to frequently send and receive messages with minimal latency, such as applications for chat, gaming, or virtual collaboration.
For example, an online multiplayer racing game might use the WebSocket protocol to receive each player's position while it sends the location of the other players back to each browser client.

## Source lines 24 to 24

To initiate a WebSocket connection, a client sends a WebSocket handshake request to a server over HTTP. This request includes a request to upgrade from the HTTP protocol to the WebSocket protocol, where the new communication occurs. After the connection is established, the server can send and receive messages among one or more clients simultaneously until the connection is closed.
