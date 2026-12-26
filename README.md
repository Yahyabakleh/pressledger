# PressLedger
A FastAPI inbox for print runs. A print shop loses its connection after reporting 40 copies. Can it retry without adding another 40? This small service makes that failure easy to reproduce.

## Run locally
Python 3.11+ in a virtual environment. Tested with Python 3.14.

    python -m pip install -r requirements.txt
    python -m unittest -v
    python -m uvicorn app:create_app --factory

Open http://127.0.0.1:8000/docs or try this shell example with a fresh database:

    curl -X POST localhost:8000/runs -H 'Content-Type: application/json' -H 'Idempotency-Key: batch-7' -d '{"edition":"orchid","copies":40}'
    curl localhost:8000/report
    curl -X POST localhost:8000/process
    curl localhost:8000/report

Repeat the first request. The same ID comes back with HTTP 200 instead of 201. Changing the quantity under the same key returns 409. Processing twice leaves the total at 40.

## Design
```mermaid
flowchart LR
    Client -->|POST /runs| Inbox[(SQLite inbox)]
    Inbox -->|bounded batch| Processor
    Processor -->|atomic update| Totals[(Edition totals)]
    Totals --> Report
```

The inbox is durable before the client receives an ID. Reports include pending work because totals can lag. A partial index keeps completed rows out of the worker scan. An immediate transaction serializes writers, including concurrent retries. A crash before commit rolls back both the counter and the completion flag.

This local demonstration uses synthetic data and a manual worker endpoint. SQLite limits write concurrency, and the report also takes a write reservation for simplicity. For a multi-host service I would isolate the worker, authenticate clients, scope keys by tenant and implement retention. External side effects need their own delivery guarantees.
