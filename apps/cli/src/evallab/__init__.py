"""Command-line client for an EvalLab server.

All statistics stay on the server: this package uploads a file of outputs,
waits for the judge, asks the server for its verdict and turns it into an exit
code a build can act on.
"""

__version__ = "0.1.0"
