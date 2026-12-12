# Using Liberty behind a proxy server

## Source lines 29 to 29

These headers can be used by intermediaries and origin servers to reveal the topology of the network that was involved for a specific request.

## Source lines 31 to 32

The support of this feature allows programmers and applications to obtain the original client endpoint information that is presented by a proxy or a load balancer through Forwarded or X-Forwarded-* headers instead of the current TCP connected endpoint.
This information can be retrieved by using certain servlet API calls or the NCSA Access Log.

## Source lines 38 to 39

To use the Forwarded and X-Forwarded-* header support, you need to configure the server.xml with a new element called `<remoteIp>`.
This can be enabled in two modes: one remoteIp for each endpoint or one common remoteIp for multiple endpoints.
