"""Baghdad Network Simulator — Local Web Studio backend (FastAPI).

An adapter in front of the scientific core (src/bns): it serves the API, the compiled Vue
application and the job manager, and never computes a scientific quantity itself. Every number it
returns comes from a bns function or from a run's recorded artifacts (docs/web-studio/architecture.md).
"""

__version__ = "0.1.0"
