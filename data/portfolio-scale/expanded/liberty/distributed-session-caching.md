# Distributed session caching

## Source lines 16 to 17

Caching HTTP sessions in your applications helps provide high availability for users and enables functions such as shopping cart retrieval in e-commerce applications.
The JCache Session Persistence feature in Open Liberty provides failover of non-persistent user session data with distributed in-memory HTTP session caching.

## Source lines 19 to 23

You can store HTTP sessions locally on a server, on a relational database, or in the in-memory storage of your application.
However, a cached session on the server can be lost if the application instance fails.
Also, a relational database might not be part of your application architecture.
With distributed caching, you don't need a single dedicated server or database to store a cached HTTP session.
HTTP session cache data is distributed across multiple servers that act as a cluster.

## Source lines 56 to 56

Peer-to-Peer model:: An Open Liberty server can connect with other Open Liberty servers that are also running with the JCache Session Persistence feature and configured to be part of the same cluster.
