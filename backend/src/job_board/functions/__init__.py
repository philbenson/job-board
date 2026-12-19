"""The scheduled scoring, as two AWS Lambda functions from one container image.

``dispatch.handler`` finds who has postings to be scored and queues one message
for each of them; ``scoring.handler`` takes one message and runs that person's
batch. What a batch does is the scoring command's own code.
"""
