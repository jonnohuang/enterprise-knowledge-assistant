# Asynchronous input and output

## Source lines 17 to 18

Asynchronous read and asynchronous write help you process inbound data and write outbound responses faster than synchronous read and synchronous write.
Asynchronous read and asynchronous write can improve the throughput of your Open Liberty server, particularly if large amounts of post data or response data must be processed.

## Source lines 26 to 31

In asynchronous read, the application relinquishes the thread after the first packet is received from the client, and the application is redispatched when the second packet arrives.
Assume that each inbound request takes 0.1 seconds to process so that the inbound request occupies a thread for 0.2 seconds.
In this case, the same server with 10 threads can process 50 inbound requests per second.
Ideally, the throughput of your application server isn't affected by the rate at which data is received from a client.
If throughput is affected by the rate at which data is received, a few bad clients can significantly reduce throughput.
With asynchronous read, you can have more consistent throughput.

## Source lines 52 to 57

This example shows a `doPost` method that includes the two steps that are required by a servlet to read asynchronously.
The implementation in the example is for the `doPost` method because a `ReadListener` object is useful only when a request includes post data.
The first step starts asynchronous processing, and the second step registers a `ReadListener` object with the `ServletInputStream` object for the request.
After these steps complete, the servlet returns to relinquish the thread.
If you need the servlet to perform extra steps, the servlet must perform these extra steps before the `ReadListener` object is set.
Otherwise, the servlet processing and the `ReadListener` object processing compete with each other.
