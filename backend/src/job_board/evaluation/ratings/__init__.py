"""One person's postings rated by the real prompt, and how far the ratings agree with their labels.

Nothing here traces, writes to a database or reads one: the profile, the
postings and the labels come from one file. The profile and the postings leave
only in the requests that rate them, on the owner's own Anthropic key, and the
labels never do.
"""
