"""What the routes of several features share: who asks, the settings and a request's session of the
database, the answers that several give alike, and what stands in front of them all.
``GET /health`` and ``GET /me``, which belong to no feature, are here too.

These files import only the ground (Which part may import which, in ``docs/architecture.md``) and
each other. What knows more, such as how a run is refused, belongs in the shared part it is about,
as ``job_board/model_runs/refusals.py`` does.

What only one feature's routes need belongs with that feature, but for the sentences that the web
app recognizes, all in ``recognized_refusals.py``. The code behind the routes may take nothing from
here. A file that answers for routes may, wherever it stands, as ``model_runs/refusals.py`` does.
"""
