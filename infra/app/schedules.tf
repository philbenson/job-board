locals {
  # A schedule written as cron does not start during the hour that a time zone's
  # clocks repeat in the fall. That skips four of dispatch's starts and rings its
  # silence alarm, so dispatch runs in UTC, which repeats no hour. The fetcher's
  # start is far from that hour.
  schedules = {
    fetcher = {
      description  = "Reads the job boards once a day"
      expression   = "cron(17 9 * * ? *)" # not at minute 00, when Jobicy asks not to be read
      time_zone    = var.schedule_time_zone
      function_arn = aws_lambda_function.fetcher.arn
    }
    dispatch = {
      description  = "Looks for people with postings to score every fifteen minutes"
      expression   = "cron(0/15 * * * ? *)"
      time_zone    = "UTC"
      function_arn = aws_lambda_function.dispatch.arn
    }
  }
}

resource "aws_scheduler_schedule" "function" {
  for_each = local.schedules

  name                         = "${local.name}-${each.key}"
  description                  = each.value.description
  schedule_expression          = each.value.expression
  schedule_expression_timezone = each.value.time_zone

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = each.value.function_arn
    role_arn = aws_iam_role.schedule[each.key].arn

    # The scheduler would otherwise try again for a day. The next start is the
    # retry.
    retry_policy {
      maximum_retry_attempts = 0
    }
  }

  # A schedule that starts before its role's policy is in place is refused, and
  # nothing tries again.
  depends_on = [aws_iam_role_policy.schedule]
}
