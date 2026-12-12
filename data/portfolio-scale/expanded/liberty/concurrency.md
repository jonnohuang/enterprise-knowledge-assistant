# Concurrency in microservices

## Source lines 17 to 17

Concurrency refers to the ability to run multiple tasks at the same time, which can increase the efficiency of an application. Tasks can be submitted to run immediately, at a specified time, or in response to the completion of one or more actions upon which they depend.

## Source lines 19 to 19

For example, an application that computes the total cost of a merchandise order must run a series of tasks. First, it looks up the state and local sales tax rates in one task while concurrently calculating the shipping costs in another. Then, in a third task that runs upon completion of the first two, it totals the results.

## Source lines 32 to 32

In the Java SE environment, a single instance of an application services a single request and submits all of the associated tasks. However, in a Jakarta EE environment, multiple applications service multiple requests simultaneously. These applications perform tasks concurrently to improve throughput and decrease response time. They also share thread pools and task scheduling to maximize efficiency. Jakarta Concurrency extends the Java SE `ExecutorService`, `ScheduledExecutorService`, and `ThreadFactory` classes with the following subclasses that are implemented by the application server: `ManagedExecutorService`, `ManagedScheduledExecutorService`, and `ManagedThreadFactory`.
