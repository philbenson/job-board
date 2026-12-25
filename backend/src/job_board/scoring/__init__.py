"""Scoring: the open postings a person's search and checks keep, and those they
pasted a link to, each rated from 1 to 5 against their profile, on their own
model key.

``job_board.functions`` runs it on a schedule, a person at a time; ``python -m
job_board.scoring`` runs it once for everyone, by hand.
"""
