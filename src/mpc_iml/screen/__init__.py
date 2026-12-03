"""The screen of `play-set` (#330, RFC 0007 step 5, ADR 0017): a small program beside
the engine that receives its replies and serves one page on `127.0.0.1`.

`view` makes what the page shows from the replies (no I/O); `server` is the front
end and the HTTP server; `python -m mpc_iml.screen` starts it. It only shows: it sends
nothing that changes the engine.
"""
