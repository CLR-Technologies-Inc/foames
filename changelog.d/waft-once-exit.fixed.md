WAFT `run --once` exits 1 when the final flush fails, events remain buffered or events were dropped, so schedulers see undelivered telemetry.
WAFT puts a batch that failed to send back at the head of its buffer, keeping events in order for the retry.
 A batch the endpoint rejects with a 4xx answer is counted as failed and set aside, so later events keep flowing; transient failures are still requeued in order.
