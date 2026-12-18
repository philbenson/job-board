# Every alarm emails the owner, through the topic the bootstrap root creates.

# A run that raised an error or ran out of time.
resource "aws_cloudwatch_metric_alarm" "errors" {
  for_each = {
    fetcher  = aws_lambda_function.fetcher.function_name
    dispatch = aws_lambda_function.dispatch.function_name
    scoring  = aws_lambda_function.scoring.function_name
  }

  alarm_name        = "${each.value}-errors"
  alarm_description = "The ${each.key} function failed. Its log group says why."
  alarm_actions     = [local.alarm_topic]

  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  dimensions          = { FunctionName = each.value }
  statistic           = "Sum"
  evaluation_periods  = 1
  comparison_operator = "GreaterThanThreshold"
  threshold           = 0

  # The last hour, looked at every minute. Lambda stamps an error with the time
  # its run started, so a run that ran out of time reports one that is already
  # fifteen minutes old, and a shorter look back can miss it. It also keeps the
  # alarm ringing between two failed starts of dispatch, a quarter of an hour
  # apart: one email for one cause, and not one for every start.
  period = 3600

  # A function that is not running sends nothing, which is no failure. Silence
  # has its own alarm.
  treat_missing_data = "notBreaching"
}

# A person whose scoring failed three times.
resource "aws_cloudwatch_metric_alarm" "dead_letter" {
  alarm_name        = "${aws_sqs_queue.scoring_dead_letter.name}-not-empty"
  alarm_description = "Scoring gave up on at least one person. The message holds their number."
  alarm_actions     = [local.alarm_topic]

  namespace           = "AWS/SQS"
  metric_name         = "ApproximateNumberOfMessagesVisible"
  dimensions          = { QueueName = aws_sqs_queue.scoring_dead_letter.name }
  statistic           = "Maximum"
  period              = 300
  evaluation_periods  = 1
  comparison_operator = "GreaterThanThreshold"
  threshold           = 0

  # AWS stops measuring a queue that nobody has used for a few hours, and this
  # one should go unused.
  treat_missing_data = "notBreaching"
}

# Nothing fails when scoring is no longer started, because its connection to the
# queue is switched off or it may no longer read the queue. Dispatch goes on
# sending messages, and each one expires after a day without reaching the
# dead-letter queue. The only sign is how long they have waited.
resource "aws_cloudwatch_metric_alarm" "overdue" {
  alarm_name        = "${aws_sqs_queue.scoring.name}-overdue"
  alarm_description = "A person has waited six hours to be scored. Either the queue no longer starts scoring, or scoring cannot keep up."
  alarm_actions     = [local.alarm_topic]

  namespace           = "AWS/SQS"
  metric_name         = "ApproximateAgeOfOldestMessage"
  dimensions          = { QueueName = aws_sqs_queue.scoring.name }
  statistic           = "Maximum"
  period              = 300
  evaluation_periods  = 1
  comparison_operator = "GreaterThanThreshold"

  # Three tries take about four and a half hours, so a message that only keeps
  # failing is in the dead-letter queue, with that queue's alarm, before this.
  threshold = 6 * 60 * 60

  # An empty queue has no oldest message.
  treat_missing_data = "notBreaching"
}

# A schedule that stops, or may no longer start its function, raises no error
# anywhere. The only sign is that the function has not run.
resource "aws_cloudwatch_metric_alarm" "silence" {
  for_each = {
    # Long enough for one day's run to come late, too short to miss two.
    fetcher = {
      function = aws_lambda_function.fetcher.function_name
      period   = 3600
      periods  = 36
      waited   = "a day and a half"
    }
    # An hour: four starts in a row.
    dispatch = {
      function = aws_lambda_function.dispatch.function_name
      period   = 900
      periods  = 4
      waited   = "an hour"
    }
  }

  alarm_name        = "${each.value.function}-silent"
  alarm_description = "The ${each.key} function has not run for ${each.value.waited}. Look at its schedule."
  alarm_actions     = [local.alarm_topic]

  namespace           = "AWS/Lambda"
  metric_name         = "Invocations"
  dimensions          = { FunctionName = each.value.function }
  statistic           = "Sum"
  period              = each.value.period
  evaluation_periods  = each.value.periods
  comparison_operator = "LessThanThreshold"
  threshold           = 1

  # A function that does not run sends no zero, it sends nothing. So missing is
  # exactly what this alarm listens for, and every period has to be missing. It
  # also means both alarms ring after the first deployment, until each function
  # has run once.
  treat_missing_data = "breaching"
}
