# Nothing here forbids two copies of the fetcher, or of dispatch, at one time.
# Reserving a single copy for each would, but AWS refuses a reservation that
# leaves fewer than 100 unreserved, and a new account may have fewer than that in
# all (read on 2026-12-24). The schedules are what keep the copies apart: each one
# stops long before the next start.

locals {
  log_group_names = { for name in local.functions : name => "/aws/lambda/${local.name}-${name}" }

  # Every list the fetcher can be given, under the name its code reads. The tests
  # look for each name here in the deploy workflow and in the code.
  every_list = {
    GREENHOUSE_BOARDS = var.greenhouse_boards
    LEVER_BOARDS      = var.lever_boards
    ASHBY_BOARDS      = var.ashby_boards
    JOBICY_GEO        = var.jobicy_geo
  }

  # A list that is empty is left out. The fetcher would read it as no list in
  # either case, and the function below refuses to be made when none is left.
  lists = { for name, list in local.every_list : name => list if list != "" }
}

resource "aws_cloudwatch_log_group" "function" {
  for_each = local.log_group_names

  name              = each.value
  retention_in_days = 30
}

resource "aws_lambda_function" "fetcher" {
  function_name = "${local.name}-fetcher"
  description   = "Reads the job boards once and saves their postings"
  role          = aws_iam_role.function["fetcher"].arn

  package_type     = "Zip"
  filename         = var.fetcher_package
  source_code_hash = filebase64sha256(var.fetcher_package)
  runtime          = "provided.al2023"
  handler          = "bootstrap"
  architectures    = ["arm64"]

  timeout = 900 # the longest a scheduled start of a function may take

  # The fetcher reads one board at a time, and accepts an answer of up to 64 MB.
  # Reading one of that size took 680 MB when it listed the shortest jobs that
  # pass the checks, the most of any that was measured, and about 200 MB when each
  # job had a description of 7 kB. A list of jobs that fail ends at its first.
  # Jobicy's feed is many answers, whose postings are held together, but they are
  # one week of jobs, far less than that. The rest is room to spare, and buys a
  # faster processor, which AWS hands out with the memory.
  memory_size = 1024

  environment {
    variables = merge({ DATABASE_URL_PARAMETER = local.database_url_parameter }, local.lists)
  }

  logging_config {
    log_format = "Text"
    log_group  = aws_cloudwatch_log_group.function["fetcher"].name
  }

  lifecycle {
    precondition {
      condition     = length(local.lists) > 0
      error_message = "Name at least one board, for Greenhouse, Lever or Ashby, or one place for Jobicy: the fetcher does not start without one."
    }
  }

  # A function started before its policy is in place could not read its settings.
  depends_on = [aws_iam_role_policy.function]
}

resource "aws_lambda_function" "dispatch" {
  function_name = "${local.name}-dispatch"
  description   = "Queues each person whose postings are waiting for a score"
  role          = aws_iam_role.function["dispatch"].arn

  package_type  = "Image"
  image_uri     = local.function_image
  architectures = ["arm64"]

  image_config {
    command = ["job_board.functions.dispatch.handler"]
  }

  # One query for each person, one after another, and nobody is queued until the last has
  # its answer. docs/what-it-does.md, under "What takes longer as it grows", says how many
  # people fit.
  timeout = 300

  # Python takes about 125 MB once this function's libraries are loaded. Most of the
  # rest is for speed: more memory brings a faster start.
  memory_size = 512

  environment {
    variables = {
      DATABASE_URL_PARAMETER = local.database_url_parameter
      SCORING_QUEUE_URL      = aws_sqs_queue.scoring.url
    }
  }

  logging_config {
    log_format = "Text"
    log_group  = aws_cloudwatch_log_group.function["dispatch"].name
  }

  depends_on = [aws_iam_role_policy.function]
}

resource "aws_lambda_function" "scoring" {
  function_name = "${local.name}-scoring"
  description   = "Scores one person's waiting postings, on their own model key"
  role          = aws_iam_role.function["scoring"].arn

  package_type  = "Image"
  image_uri     = local.function_image
  architectures = ["arm64"]

  image_config {
    command = ["job_board.functions.scoring.handler"]
  }

  # A batch is up to 25 model calls, each allowed about four minutes. None starts
  # without the time to finish, so a slow model ends a batch early but never cuts a
  # rating off.
  timeout = local.scoring_timeout_seconds

  # About 140 MB of libraries, up to 230 once it has rated on a key of each provider,
  # whose client is loaded at the first, and one small batch of postings. It spends its
  # time waiting for the model, which more memory would not hurry.
  memory_size = 512

  environment {
    variables = {
      DATABASE_URL_PARAMETER             = local.database_url_parameter
      MODEL_KEY_ENCRYPTION_KEY_PARAMETER = local.model_key_parameter
    }
  }

  logging_config {
    log_format = "Text"
    log_group  = aws_cloudwatch_log_group.function["scoring"].name
  }

  depends_on = [aws_iam_role_policy.function]
}

# Unless told otherwise, Lambda runs a failed function twice more. The next
# scheduled start is the retry here. Scoring's messages are retried by the queue,
# so for it this covers only a start by hand.
resource "aws_lambda_function_event_invoke_config" "function" {
  for_each = {
    fetcher  = aws_lambda_function.fetcher.function_name
    dispatch = aws_lambda_function.dispatch.function_name
    scoring  = aws_lambda_function.scoring.function_name
  }

  function_name          = each.value
  maximum_retry_attempts = 0

  # A start that finds no room to run is not a failure, and would wait up to six
  # hours. One dispatch interval later it is stale.
  maximum_event_age_in_seconds = 900
}
