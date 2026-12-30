"""The scheduled scoring, as two AWS Lambda functions from one container image.

``dispatch.handler`` queues one message for each person who has postings to be scored, and
``scoring.handler`` takes one message and runs that person's batch.
"""
