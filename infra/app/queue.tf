locals {
  # Written once, for the function and for the queue that waits on it.
  scoring_timeout_seconds = 900
}

# Carries one message per person to score, {"person_id": <id>}, from dispatch to
# the scoring function.
resource "aws_sqs_queue" "scoring" {
  name                    = "${local.name}-scoring"
  sqs_managed_sse_enabled = true

  # A message taken stays hidden this long. AWS asks for at least six times the
  # function's timeout (read on 2026-12-24), so a batch still running, or waiting
  # for room to run, is never handed out a second time.
  visibility_timeout_seconds = 6 * local.scoring_timeout_seconds

  # Longer than three tries take, so a message that keeps failing reaches the
  # dead-letter queue. Short enough that a stopped function does not come back to
  # days of old work: dispatch queues everyone again.
  message_retention_seconds = 24 * 60 * 60

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.scoring_dead_letter.arn
    maxReceiveCount     = 3
  })
}

resource "aws_sqs_queue" "scoring_dead_letter" {
  name                      = "${local.name}-scoring-dead-letter"
  sqs_managed_sse_enabled   = true
  message_retention_seconds = 14 * 24 * 60 * 60 # the longest AWS keeps one
}

resource "aws_lambda_event_source_mapping" "scoring" {
  event_source_arn = aws_sqs_queue.scoring.arn
  function_name    = aws_lambda_function.scoring.arn

  # One person per run, so one person's failing key never holds up another.
  batch_size = 1

  # At most two people at a time, the fewest AWS allows here (read on 2026-12-24).
  # It bounds the load on the database and how much scoring can run in a day.
  scaling_config {
    maximum_concurrency = 2
  }
}
