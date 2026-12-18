# One role per function and one per schedule, each able to do only what its one
# function does.

locals {
  # Each function's permissions beyond writing its own log, in full.
  function_permissions = {
    fetcher = [
      {
        Sid      = "ReadParameter"
        Effect   = "Allow"
        Action   = "ssm:GetParameter"
        Resource = local.parameter_arns[local.database_url_parameter]
      },
    ]
    dispatch = [
      {
        Sid      = "ReadParameter"
        Effect   = "Allow"
        Action   = "ssm:GetParameter"
        Resource = local.parameter_arns[local.database_url_parameter]
      },
      {
        Sid      = "SendToQueue"
        Effect   = "Allow"
        Action   = "sqs:SendMessage"
        Resource = aws_sqs_queue.scoring.arn
      },
    ]
    scoring = [
      {
        # The only role that may read the key that opens people's model keys.
        Sid    = "ReadParameter"
        Effect = "Allow"
        Action = "ssm:GetParameter"
        Resource = [
          local.parameter_arns[local.database_url_parameter],
          local.parameter_arns[local.model_key_parameter],
        ]
      },
      {
        # Lambda takes the messages from the queue under this role.
        Sid      = "TakeFromQueue"
        Effect   = "Allow"
        Action   = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"]
        Resource = aws_sqs_queue.scoring.arn
      },
    ]
  }

  # No role asks to decrypt the parameters it reads. They are encrypted with the
  # key AWS manages for Systems Manager, whose own policy lets every role in the
  # account decrypt through that service, so reading the parameter is the only
  # permission that decides.
}

resource "aws_iam_role" "function" {
  for_each = local.functions

  name                 = "${local.name}-${each.key}"
  path                 = local.role_path
  permissions_boundary = local.role_boundary

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "lambda.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy" "function" {
  for_each = local.function_permissions

  name = each.key
  role = aws_iam_role.function[each.key].id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat(
      [{
        # Terraform creates the log group, so the function may not: a group it
        # created itself would keep its lines for ever.
        Sid      = "WriteOwnLog"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "arn:aws:logs:${local.regional}:log-group:${local.log_group_names[each.key]}:*"
      }],
      each.value,
    )
  })
}

resource "aws_iam_role" "schedule" {
  for_each = local.schedules

  name                 = "${local.name}-${each.key}-schedule"
  path                 = local.role_path
  permissions_boundary = local.role_boundary

  # The conditions stop another account's schedule from borrowing the role. AWS
  # allows the schedule's group here and not the schedule itself.
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "scheduler.amazonaws.com" }
      Condition = {
        StringEquals = {
          "aws:SourceAccount" = local.account_id
          "aws:SourceArn"     = local.default_schedules_arn
        }
      }
    }]
  })
}

resource "aws_iam_role_policy" "schedule" {
  for_each = local.schedules

  name = "start-${each.key}"
  role = aws_iam_role.schedule[each.key].id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid      = "StartFunction"
      Effect   = "Allow"
      Action   = "lambda:InvokeFunction"
      Resource = each.value.function_arn
    }]
  })
}
