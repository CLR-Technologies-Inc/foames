WAFT `run --once` exits 1 when the final flush fails, events remain buffered or events were dropped, so schedulers see undelivered telemetry.
WAFT puts a batch that failed to send back at the head of its buffer, keeping events in order for the retry.
