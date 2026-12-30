# Run with `terraform test`. The provider is a stand-in, so nothing here reaches
# AWS and no account is needed.

mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "123456789012" }
  }
}

override_resource {
  target = aws_sqs_queue.scoring
  values = {
    arn = "arn:aws:sqs:us-east-1:123456789012:job-board-scoring"
    url = "https://sqs.us-east-1.amazonaws.com/123456789012/job-board-scoring"
  }
}

override_resource {
  target = aws_sqs_queue.scoring_dead_letter
  values = { arn = "arn:aws:sqs:us-east-1:123456789012:job-board-scoring-dead-letter" }
}

override_resource {
  target = aws_iam_role.function["fetcher"]
  values = { arn = "arn:aws:iam::123456789012:role/job-board/job-board-fetcher" }
}

override_resource {
  target = aws_iam_role.function["dispatch"]
  values = { arn = "arn:aws:iam::123456789012:role/job-board/job-board-dispatch" }
}

override_resource {
  target = aws_iam_role.function["scoring"]
  values = { arn = "arn:aws:iam::123456789012:role/job-board/job-board-scoring" }
}

override_resource {
  target = aws_iam_role.schedule["fetcher"]
  values = { arn = "arn:aws:iam::123456789012:role/job-board/job-board-fetcher-schedule" }
}

override_resource {
  target = aws_iam_role.schedule["dispatch"]
  values = { arn = "arn:aws:iam::123456789012:role/job-board/job-board-dispatch-schedule" }
}

override_resource {
  target = aws_lambda_function.fetcher
  values = { arn = "arn:aws:lambda:us-east-1:123456789012:function:job-board-fetcher" }
}

override_resource {
  target = aws_lambda_function.dispatch
  values = { arn = "arn:aws:lambda:us-east-1:123456789012:function:job-board-dispatch" }
}

override_resource {
  target = aws_lambda_function.scoring
  values = { arn = "arn:aws:lambda:us-east-1:123456789012:function:job-board-scoring" }
}

variables {
  aws_region        = "us-east-1"
  image_tag         = "0123456789abcdef0123456789abcdef01234567"
  fetcher_package   = "versions.tf" # any file that exists: nothing is uploaded
  greenhouse_boards = "example-one,example-two"
}

run "no_configuration_reads_or_writes_a_secret" {
  command = plan

  # A parameter, AWS's other store of secrets, and a password made by Terraform
  # itself. The lists of boards are GitHub secrets that open nothing: secrets.tf says
  # why they may pass through.
  assert {
    condition = length([
      for f in setunion(fileset("${path.module}/..", "*/*.tf"), fileset("${path.module}/..", "*.tf")) :
      f if anytrue([
        for name in ["aws_ssm_parameter", "aws_secretsmanager_", "random_password"] :
        strcontains(file("${path.module}/../${f}"), name)
      ])
    ]) == 0
    error_message = "Terraform must never hold or read a secret: its value would be written into the state."
  }

  # Guards the check above against a folder that has moved.
  assert {
    condition     = contains(fileset("${path.module}/..", "*/*.tf"), "app/secrets.tf")
    error_message = "The search for secrets looked in the wrong folder."
  }
}

run "each_function_may_do_only_its_own_work" {
  # Compared as text, because the three functions' lists differ in shape.
  assert {
    condition = jsonencode({
      for name, role in aws_iam_role_policy.function : name => {
        for s in jsondecode(role.policy).Statement : s.Sid => { does = sort(flatten([s.Action])), to = sort(flatten([s.Resource])) }
      }
      }) == jsonencode({
      fetcher = {
        WriteOwnLog   = { does = ["logs:CreateLogStream", "logs:PutLogEvents"], to = ["arn:aws:logs:us-east-1:123456789012:log-group:/aws/lambda/job-board-fetcher:*"] }
        ReadParameter = { does = ["ssm:GetParameter"], to = ["arn:aws:ssm:us-east-1:123456789012:parameter/job-board/database-url"] }
      }
      dispatch = {
        WriteOwnLog   = { does = ["logs:CreateLogStream", "logs:PutLogEvents"], to = ["arn:aws:logs:us-east-1:123456789012:log-group:/aws/lambda/job-board-dispatch:*"] }
        ReadParameter = { does = ["ssm:GetParameter"], to = ["arn:aws:ssm:us-east-1:123456789012:parameter/job-board/database-url"] }
        SendToQueue   = { does = ["sqs:SendMessage"], to = ["arn:aws:sqs:us-east-1:123456789012:job-board-scoring"] }
      }
      scoring = {
        WriteOwnLog = { does = ["logs:CreateLogStream", "logs:PutLogEvents"], to = ["arn:aws:logs:us-east-1:123456789012:log-group:/aws/lambda/job-board-scoring:*"] }
        ReadParameter = { does = ["ssm:GetParameter"], to = [
          "arn:aws:ssm:us-east-1:123456789012:parameter/job-board/database-url",
          "arn:aws:ssm:us-east-1:123456789012:parameter/job-board/model-key-encryption-key",
        ] }
        TakeFromQueue = { does = ["sqs:DeleteMessage", "sqs:GetQueueAttributes", "sqs:ReceiveMessage"], to = ["arn:aws:sqs:us-east-1:123456789012:job-board-scoring"] }
      }
    })
    error_message = "A function's role differs from the list of what it needs."
  }

  assert {
    condition     = [for name, role in aws_iam_role_policy.function : name if strcontains(role.policy, "model-key")] == ["scoring"]
    error_message = "Only the scoring function may read the key that opens people's model keys."
  }

  assert {
    condition = alltrue(concat(
      [for role in aws_iam_role.function : endswith(role.permissions_boundary, ":policy/job-board-function-boundary")],
      [for role in aws_iam_role.schedule : endswith(role.permissions_boundary, ":policy/job-board-function-boundary")],
    ))
    error_message = "Every role must carry the boundary, or the deploy role is refused when it creates it."
  }

  assert {
    condition = {
      fetcher  = aws_lambda_function.fetcher.role
      dispatch = aws_lambda_function.dispatch.role
      scoring  = aws_lambda_function.scoring.role
    } == { for name, role in aws_iam_role.function : name => role.arn }
    error_message = "Each function must run under its own role."
  }
}

run "each_schedule_may_start_only_its_own_function" {
  assert {
    condition = {
      for name, role in aws_iam_role_policy.schedule : name => jsondecode(role.policy).Statement[*].Resource
      } == {
      fetcher  = ["arn:aws:lambda:us-east-1:123456789012:function:job-board-fetcher"]
      dispatch = ["arn:aws:lambda:us-east-1:123456789012:function:job-board-dispatch"]
    }
    error_message = "A schedule's role may start a function that is not its own."
  }

  assert {
    condition = {
      for name, schedule in aws_scheduler_schedule.function : name => [schedule.target[0].arn, schedule.target[0].role_arn]
      } == {
      fetcher  = [aws_lambda_function.fetcher.arn, aws_iam_role.schedule["fetcher"].arn]
      dispatch = [aws_lambda_function.dispatch.arn, aws_iam_role.schedule["dispatch"].arn]
    }
    error_message = "A schedule starts the wrong function or uses the wrong role."
  }

  # As text, since a schedule that is well formed and wrong fails nothing: it
  # only starts its function at another time, or almost never.
  assert {
    condition = {
      for name, schedule in aws_scheduler_schedule.function : name => schedule.schedule_expression
      } == {
      fetcher  = "cron(17 9 * * ? *)"
      dispatch = "cron(0/15 * * * ? *)"
    }
    error_message = "The fetcher must start once a day at 09:17, off the hour as Jobicy asks, and dispatch every fifteen minutes."
  }

  assert {
    condition     = alltrue([for role in aws_iam_role.schedule : strcontains(role.assume_role_policy, "schedule-group/default") && strcontains(role.assume_role_policy, "123456789012")])
    error_message = "Only this account's own schedules may take a schedule's role."
  }
}

run "nothing_on_the_schedules_path_is_retried" {
  assert {
    condition     = alltrue([for schedule in aws_scheduler_schedule.function : schedule.target[0].retry_policy[0].maximum_retry_attempts == 0])
    error_message = "The scheduler must not retry: the next start is the retry."
  }

  assert {
    condition = (
      toset([for config in aws_lambda_function_event_invoke_config.function : config.function_name]) == toset(["job-board-fetcher", "job-board-dispatch", "job-board-scoring"])
      && alltrue([for config in aws_lambda_function_event_invoke_config.function : config.maximum_retry_attempts == 0])
    )
    error_message = "No function may be run again by Lambda after it fails."
  }
}

run "queue_gives_a_batch_time_to_finish_and_parks_what_fails" {
  assert {
    condition     = aws_sqs_queue.scoring.visibility_timeout_seconds >= 6 * aws_lambda_function.scoring.timeout
    error_message = "A message must stay hidden for at least six times the scoring function's timeout."
  }

  assert {
    condition     = jsondecode(aws_sqs_queue.scoring.redrive_policy) == { deadLetterTargetArn = "arn:aws:sqs:us-east-1:123456789012:job-board-scoring-dead-letter", maxReceiveCount = 3 }
    error_message = "A message must reach the dead-letter queue after three tries."
  }

  assert {
    condition     = aws_sqs_queue.scoring.message_retention_seconds > 3 * aws_sqs_queue.scoring.visibility_timeout_seconds
    error_message = "A message must outlive its three tries, or it vanishes instead of reaching the dead-letter queue."
  }

  assert {
    condition     = aws_sqs_queue.scoring_dead_letter.message_retention_seconds == 14 * 24 * 60 * 60
    error_message = "The dead-letter queue must keep a message for fourteen days."
  }

  assert {
    condition     = aws_sqs_queue.scoring.sqs_managed_sse_enabled && aws_sqs_queue.scoring_dead_letter.sqs_managed_sse_enabled
    error_message = "Both queues must be encrypted."
  }

  assert {
    condition     = aws_lambda_event_source_mapping.scoring.batch_size == 1 && aws_lambda_event_source_mapping.scoring.scaling_config[0].maximum_concurrency == 2
    error_message = "Scoring must take one person at a time, for at most two people at once."
  }
}

run "functions_match_what_the_code_reads" {
  assert {
    condition = aws_lambda_function.fetcher.environment[0].variables == tomap({
      DATABASE_URL_PARAMETER = "/job-board/database-url"
      GREENHOUSE_BOARDS      = "example-one,example-two"
    })
    error_message = "The fetcher must get the boards that are set and no empty list."
  }

  assert {
    condition = aws_lambda_function.dispatch.environment[0].variables == tomap({
      DATABASE_URL_PARAMETER = "/job-board/database-url"
      SCORING_QUEUE_URL      = "https://sqs.us-east-1.amazonaws.com/123456789012/job-board-scoring"
    })
    error_message = "The dispatch function's environment differs from what its code reads."
  }

  assert {
    condition = aws_lambda_function.scoring.environment[0].variables == tomap({
      DATABASE_URL_PARAMETER             = "/job-board/database-url"
      MODEL_KEY_ENCRYPTION_KEY_PARAMETER = "/job-board/model-key-encryption-key"
    })
    error_message = "The scoring function's environment differs from what its code reads."
  }

  assert {
    condition = (
      aws_lambda_function.fetcher.handler == "bootstrap"
      && aws_lambda_function.fetcher.runtime == "provided.al2023"
      && aws_lambda_function.dispatch.image_config[0].command == tolist(["job_board.functions.dispatch.handler"])
      && aws_lambda_function.scoring.image_config[0].command == tolist(["job_board.functions.scoring.handler"])
    )
    error_message = "A function starts something other than its own entry."
  }

  assert {
    condition = alltrue([
      for f in [aws_lambda_function.fetcher, aws_lambda_function.dispatch, aws_lambda_function.scoring] : f.architectures == tolist(["arm64"])
    ])
    error_message = "Every function is built for arm64."
  }

  assert {
    condition     = [aws_lambda_function.fetcher.timeout, aws_lambda_function.dispatch.timeout, aws_lambda_function.scoring.timeout] == [900, 300, 900]
    error_message = "The fetcher and scoring get fifteen minutes and dispatch five."
  }

  assert {
    condition     = alltrue([for group in aws_cloudwatch_log_group.function : group.retention_in_days == 30])
    error_message = "Logs are kept for thirty days."
  }
}

run "alarms_hear_failure_and_silence" {
  # Each alarm is compared whole, since any one of these, changed, can leave it
  # in place and deaf.
  assert {
    condition = {
      for name, alarm in aws_cloudwatch_metric_alarm.errors :
      name => "${alarm.namespace} ${alarm.metric_name} of ${join(",", values(alarm.dimensions))}: ${alarm.statistic} ${alarm.comparison_operator} ${alarm.threshold}, missing is ${alarm.treat_missing_data}"
      } == {
      fetcher  = "AWS/Lambda Errors of job-board-fetcher: Sum GreaterThanThreshold 0, missing is notBreaching"
      dispatch = "AWS/Lambda Errors of job-board-dispatch: Sum GreaterThanThreshold 0, missing is notBreaching"
      scoring  = "AWS/Lambda Errors of job-board-scoring: Sum GreaterThanThreshold 0, missing is notBreaching"
    }
    error_message = "Every function's first error must raise an alarm, and a quiet function must not."
  }

  # An error carries the time its run started, so it can be as old as the longest
  # run by the time anybody can count it.
  assert {
    condition = alltrue([
      for alarm in aws_cloudwatch_metric_alarm.errors :
      alarm.period >= 2 * max(aws_lambda_function.fetcher.timeout, aws_lambda_function.dispatch.timeout, aws_lambda_function.scoring.timeout)
    ])
    error_message = "The errors alarms must look back at least twice the longest function's timeout, or they miss a run that ran out of time."
  }

  assert {
    condition = {
      for alarm in [aws_cloudwatch_metric_alarm.dead_letter] :
      alarm.alarm_name => "${alarm.namespace} ${alarm.metric_name} of ${join(",", values(alarm.dimensions))}: ${alarm.statistic} ${alarm.comparison_operator} ${alarm.threshold}, missing is ${alarm.treat_missing_data}"
      } == {
      job-board-scoring-dead-letter-not-empty = "AWS/SQS ApproximateNumberOfMessagesVisible of job-board-scoring-dead-letter: Maximum GreaterThanThreshold 0, missing is notBreaching"
    }
    error_message = "Any message in the dead-letter queue must raise an alarm."
  }

  assert {
    condition = {
      for alarm in [aws_cloudwatch_metric_alarm.overdue] :
      alarm.alarm_name => "${alarm.namespace} ${alarm.metric_name} of ${join(",", values(alarm.dimensions))}: ${alarm.statistic} ${alarm.comparison_operator} ${alarm.threshold}, missing is ${alarm.treat_missing_data}"
      } == {
      job-board-scoring-overdue = "AWS/SQS ApproximateAgeOfOldestMessage of job-board-scoring: Maximum GreaterThanThreshold 21600, missing is notBreaching"
    }
    error_message = "A message that has waited six hours must raise an alarm, or nothing tells that scoring is no longer started."
  }

  assert {
    condition = (
      aws_cloudwatch_metric_alarm.overdue.threshold > 3 * aws_sqs_queue.scoring.visibility_timeout_seconds
      && aws_cloudwatch_metric_alarm.overdue.threshold < aws_sqs_queue.scoring.message_retention_seconds
    )
    error_message = "The wait that raises an alarm must be longer than three tries take, and shorter than the queue keeps a message."
  }

  # A function that never ran has no measurement at all, so silence is missing data.
  assert {
    condition = {
      for name, alarm in aws_cloudwatch_metric_alarm.silence :
      name => "${alarm.namespace} ${alarm.metric_name} of ${join(",", values(alarm.dimensions))}: ${alarm.statistic} ${alarm.comparison_operator} ${alarm.threshold}, missing is ${alarm.treat_missing_data}"
      } == {
      fetcher  = "AWS/Lambda Invocations of job-board-fetcher: Sum LessThanThreshold 1, missing is breaching"
      dispatch = "AWS/Lambda Invocations of job-board-dispatch: Sum LessThanThreshold 1, missing is breaching"
    }
    error_message = "Missing data must count as silence, or a stopped schedule is never noticed."
  }

  assert {
    condition     = { for name, alarm in aws_cloudwatch_metric_alarm.silence : name => alarm.period * alarm.evaluation_periods / 3600 } == { fetcher = 36, dispatch = 1 }
    error_message = "Silence means a day and a half for the fetcher and an hour for dispatch."
  }

  # One bad period is enough: waiting for a second would lose a failure that
  # happens once.
  assert {
    condition = alltrue([
      for alarm in concat(values(aws_cloudwatch_metric_alarm.errors), [aws_cloudwatch_metric_alarm.dead_letter, aws_cloudwatch_metric_alarm.overdue]) :
      alarm.evaluation_periods == 1
    ])
    error_message = "A failure must raise its alarm the first time it is seen."
  }

  assert {
    condition = alltrue([
      for alarm in concat(
        values(aws_cloudwatch_metric_alarm.errors),
        values(aws_cloudwatch_metric_alarm.silence),
        [aws_cloudwatch_metric_alarm.dead_letter, aws_cloudwatch_metric_alarm.overdue],
      ) :
      alarm.actions_enabled != false && alarm.alarm_actions == toset(["arn:aws:sns:us-east-1:123456789012:job-board-alarms"])
    ])
    error_message = "Every alarm must go to the topic that emails the owner."
  }
}

run "schedules_run_in_utc_when_no_time_zone_is_set" {
  command = plan

  assert {
    condition     = alltrue([for schedule in aws_scheduler_schedule.function : schedule.schedule_expression_timezone == "UTC"])
    error_message = "Every schedule must run in UTC by default."
  }
}

run "only_the_fetcher_follows_the_time_zone_that_is_set" {
  command = plan

  variables {
    schedule_time_zone = "America/New_York"
  }

  assert {
    condition = {
      for name, schedule in aws_scheduler_schedule.function : name => schedule.schedule_expression_timezone
      } == {
      fetcher  = "America/New_York"
      dispatch = "UTC"
    }
    error_message = "The fetcher must start by the clock of the time zone that was set. Dispatch must stay in UTC, or it stops for an hour when the clocks go back."
  }

  # The workflow is the only way to set it. A repository variable that is not
  # there reads as empty, which is no time zone.
  assert {
    condition     = strcontains(file("${path.module}/../../.github/workflows/deploy-aws.yml"), "\n      TF_VAR_schedule_time_zone: $${{ vars.SCHEDULE_TIME_ZONE || 'UTC' }}\n")
    error_message = "The deploy workflow must pass the time zone, and UTC when none is set."
  }
}

# A list that is left out on the way is no failure anywhere: the fetcher reads the
# other sources and ends well. So each step from the repository's settings to the
# fetcher's own code is compared.
run "every_list_reaches_the_fetcher" {
  command = plan

  variables {
    greenhouse_boards = "on-greenhouse"
    lever_boards      = "on-lever"
    ashby_boards      = "on-ashby"
    jobicy_geo        = "usa"
  }

  assert {
    condition = aws_lambda_function.fetcher.environment[0].variables == tomap({
      DATABASE_URL_PARAMETER = "/job-board/database-url"
      GREENHOUSE_BOARDS      = "on-greenhouse"
      LEVER_BOARDS           = "on-lever"
      ASHBY_BOARDS           = "on-ashby"
      JOBICY_GEO             = "usa"
    })
    error_message = "The fetcher must get each source's list under that source's own name."
  }

  # A list this run gives no value is left out above, whatever became of it.
  assert {
    condition     = toset(keys(aws_lambda_function.fetcher.environment[0].variables)) == setunion(keys(local.every_list), ["DATABASE_URL_PARAMETER"])
    error_message = "This run must give a value to every list there is. Add the new source to its variables and to the map above."
  }

  assert {
    condition = [
      for name, list in local.every_list : name
      if !contains([
        for step in yamldecode(file("${path.module}/../../.github/workflows/deploy-aws.yml")).jobs.deploy.steps :
        try(step.env["TF_VAR_${lower(name)}"], "") if try(step.name, "") == "Plan"
      ], "$${{ ${issensitive(list) ? "secrets" : "vars"}.${name} }}")
    ] == []
    error_message = "The deploy workflow must hand each list to the plan, from the repository's secret or variable of the same name: a secret when the list's variable here is sensitive."
  }
}

# Anybody can read the workflow's log, and with it which companies the owner follows
# unless something hides them. Two things do: GitHub blanks out a secret where the whole
# of it appears, and Terraform hides a sensitive value.
run "the_names_of_companies_stay_out_of_the_workflow_log" {
  command = plan

  assert {
    condition = { for name, list in local.every_list : name => issensitive(list) } == {
      GREENHOUSE_BOARDS = true
      LEVER_BOARDS      = true
      ASHBY_BOARDS      = true
      JOBICY_GEO        = false
    }
    error_message = "Each list of companies must be sensitive, and the list of places, which names none, need not be."
  }

  # The whole of them: with a mark on each list alone, a list that is no longer set would
  # be shown as it was before.
  assert {
    condition     = issensitive(aws_lambda_function.fetcher.environment[0].variables)
    error_message = "The plan must hide the fetcher's settings, since they hold the lists."
  }

  assert {
    condition     = length(regexall("vars\\.\\w+_BOARDS", file("${path.module}/../../.github/workflows/deploy-aws.yml"))) == 0
    error_message = "The deploy workflow must take no list of companies from a repository variable, which the log shows."
  }

  # Each step's settings are printed when it starts, and an action from outside GitHub can
  # read those of its own step and of the job.
  assert {
    condition = [
      for step in concat(
        [{ name = "the whole job", env = yamldecode(file("${path.module}/../../.github/workflows/deploy-aws.yml")).jobs.deploy.env }],
        yamldecode(file("${path.module}/../../.github/workflows/deploy-aws.yml")).jobs.deploy.steps,
      ) : try(step.name, step.uses)
      if length(regexall("_BOARDS|secrets", jsonencode(step))) > 0
    ] == ["Plan"]
    error_message = "Only the step that plans may be handed the lists of companies."
  }
}

# The names above and in functions_match_what_the_code_reads are typed in this file.
# Here each is looked for in the code that reads it.
run "the_code_reads_the_names_that_are_set" {
  command = plan

  assert {
    condition = [
      for name in setunion(keys(aws_lambda_function.fetcher.environment[0].variables), keys(local.every_list)) : name
      if !strcontains(join("\n", [
        file("${path.module}/../../fetcher/internal/settings/settings.go"),
        file("${path.module}/../../fetcher/cmd/fetcher-lambda/main.go"),
      ]), "\"${name}\"")
    ] == []
    error_message = "The fetcher's code does not name a setting it is given."
  }

  assert {
    condition = [
      for name in setunion(keys(aws_lambda_function.dispatch.environment[0].variables), keys(aws_lambda_function.scoring.environment[0].variables)) : name
      if !strcontains(join("\n", [
        file("${path.module}/../../backend/src/job_board/functions/function_settings.py"),
        file("${path.module}/../../backend/src/job_board/functions/dispatch.py"),
      ]), "\"${name}\"")
    ] == []
    error_message = "The code of dispatch and scoring does not name a setting they are given."
  }

  assert {
    condition = [
      for name, pattern in { boardName = local.board_name, placeName = local.place_name } : name
      if !strcontains(file("${path.module}/../../fetcher/internal/settings/settings.go"), "${name} = regexp.MustCompile(`^${pattern}$`)")
    ] == []
    error_message = "The pattern of a board's name or of a place's in variables.tf differs from the fetcher's, so a list can be deployed that the fetcher refuses, and it then reads nothing."
  }
}

run "jobicy_alone_is_enough_for_the_fetcher_to_read" {
  command = plan

  variables {
    greenhouse_boards = ""
    jobicy_geo        = "usa,united-arab-emirates"
  }

  assert {
    condition = aws_lambda_function.fetcher.environment[0].variables == tomap({
      DATABASE_URL_PARAMETER = "/job-board/database-url"
      JOBICY_GEO             = "usa,united-arab-emirates"
    })
    error_message = "The fetcher must get the places Jobicy is asked for, and no empty list."
  }

  # The workflow refuses a deployment that names no source before Terraform does. The step
  # that looks is handed true or false, and no list.
  assert {
    condition     = strcontains(file("${path.module}/../../.github/workflows/deploy-aws.yml"), "\n          A_LIST_IS_SET: $${{ secrets.GREENHOUSE_BOARDS != '' || secrets.LEVER_BOARDS != '' || secrets.ASHBY_BOARDS != '' || vars.JOBICY_GEO != '' }}\n")
    error_message = "The deploy workflow must count each of the four lists as a source."
  }
}

run "a_list_of_places_with_a_space_is_refused" {
  command = plan

  variables {
    jobicy_geo = "usa, canada"
  }

  expect_failures = [var.jobicy_geo]
}

run "a_fetcher_with_no_board_is_refused" {
  command = plan

  variables {
    greenhouse_boards = ""
  }

  expect_failures = [aws_lambda_function.fetcher]
}

run "a_list_with_a_space_is_refused" {
  command = plan

  variables {
    greenhouse_boards = "example-one, example-two"
  }

  expect_failures = [var.greenhouse_boards]
}

run "a_board_may_have_a_dot_and_a_capital_in_its_name" {
  command = plan

  variables {
    greenhouse_boards = "Acme.example,acme-two"
    lever_boards      = "Acme.example,acme-two"
    ashby_boards      = "Acme.example,acme-two"
  }

  assert {
    condition     = toset(values(local.lists)) == toset(["Acme.example,acme-two"])
    error_message = "The fetcher must get each name as it was typed, since Lever tells its letter cases apart."
  }
}

# One name the fetcher refuses stops all four sources from being read.
run "a_board_the_fetcher_would_refuse_is_refused" {
  command = plan

  variables {
    greenhouse_boards = "acme,.."
    lever_boards      = ".acme"
    ashby_boards      = "acme/jobs"
  }

  expect_failures = [var.greenhouse_boards, var.lever_boards, var.ashby_boards]
}

# Jobicy's own feed writes the place this way.
run "a_place_the_fetcher_would_refuse_is_refused" {
  command = plan

  variables {
    jobicy_geo = "USA"
  }

  expect_failures = [var.jobicy_geo]
}

run "a_place_with_a_dot_is_refused" {
  command = plan

  variables {
    jobicy_geo = "u.s.a"
  }

  expect_failures = [var.jobicy_geo]
}

run "a_tag_that_is_not_a_commit_is_refused" {
  command = plan

  variables {
    image_tag = "latest"
  }

  expect_failures = [var.image_tag]
}
