# API rate limits

On the standard plan, each API key gets 600 requests per minute. On the enterprise plan, it's 3000 requests per minute.

Go over the limit and the API sends back HTTP status 429 with a Retry-After header. When that happens, back off exponentially before you retry.
