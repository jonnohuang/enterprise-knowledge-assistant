# Asynchronous programming with MicroProfile Fault Tolerance

## Source lines 170 to 175

The attempt is now complete and has a result.
If a retry is needed, then the result is discarded and a new attempt is started, meaning that the previous steps are repeated.
After an attempt completes and no retry is needed, a fallback might be needed if the last attempt resulted in an exception.
Whether a fallback is needed depends on the fallback configuration.
If a fallback is needed, the fallback runs and the result of the fallback replaces the previous result.
Finally, the result is returned to the user.

## Source lines 205 to 207

If any requests are in the queue when one execution of the method finishes, then the first request from the queue starts.
When the queue is full, then the method fails with a `BulkheadException` exception.
The size of the queue can be configured with the `waitingTaskQueue` parameter on the `@Bulkhead` annotation.
