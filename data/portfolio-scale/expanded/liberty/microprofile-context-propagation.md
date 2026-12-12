# Concurrency with MicroProfile Context Propagation

## Source lines 15 to 15

Concurrency, or the ability to coordinate, run, and track multiple tasks at once, is a key capability for microservice-based applications. MicroProfile Context Propagation enhances Java SE and Jakarta EE concurrency support by providing context awareness between concurrent tasks, which improves consistency and visibility across an application.

## Source lines 30 to 30

With Microprofile Context Propagation, you have control over how and when context awareness is enabled in your application. You can configure certain context types to clear rather than capture context. For example, if you clear the security context, no particular user is associated with the thread while the completion stage action runs. When a managed executor creates a completion stage, the managed executor remains associated with that completion stage. That managed executor determines thread context propagation for any dependent stages that are requested to run asynchronously without designating a specific executor. The managed executor remains associated with each dependent stage that is created, and each dependent stage that is created from those stages, and so forth. This configuration allows for predictable thread context propagation at every stage in the pipeline.

## Source lines 32 to 32

The following example shows a managed executor that is used to propagate the application's namespace to an asynchronous action.
