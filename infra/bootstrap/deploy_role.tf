# The role the deploy workflow takes, with a token GitHub signs for each run.
# There is no AWS key to store in GitHub, and none to leak.

resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

resource "aws_iam_role" "deploy" {
  name        = "${local.name}-deploy"
  description = "Taken by the deploy workflow of the ${local.name} repository"

  # Compared exactly, never by a pattern. GitHub names the environment in the
  # subject and leaves the branch out, so the branch is a condition of its own.
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRoleWithWebIdentity"
      Principal = { Federated = aws_iam_openid_connect_provider.github.arn }
      Condition = {
        StringEquals = {
          "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
          "token.actions.githubusercontent.com:sub" = "${var.github_subject_prefix}:environment:aws"
          "token.actions.githubusercontent.com:ref" = "refs/heads/main"
        }
      }
    }]
  })
}

locals {
  regional = "${var.aws_region}:${local.account_id}"

  app_functions  = "arn:aws:lambda:${local.regional}:function:${local.name}-*"
  app_queues     = "arn:aws:sqs:${local.regional}:${local.name}-*"
  app_log_groups = "arn:aws:logs:${local.regional}:log-group:/aws/lambda/${local.name}-*"
  app_parameters = "arn:aws:ssm:${local.regional}:parameter/${local.name}/*"
  app_roles      = "arn:aws:iam::${local.account_id}:role${local.app_role_path}*"
}

# What the app root's resources need and nothing more. The app's resources carry
# no tags, so there is no permission to write one.
resource "aws_iam_role_policy" "deploy" {
  name = "deploy"
  role = aws_iam_role.deploy.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "FindState"
        Effect   = "Allow"
        Action   = "s3:ListBucket"
        Resource = aws_s3_bucket.state.arn
      },
      {
        Sid      = "ReadAndWriteState"
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject"]
        Resource = "${aws_s3_bucket.state.arn}/app/terraform.tfstate"
      },
      {
        # Only the lock is ever deleted, so no run can delete the state.
        Sid      = "LockState"
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
        Resource = "${aws_s3_bucket.state.arn}/app/terraform.tfstate.tflock"
      },
      {
        # AWS has no resource to name here: one sign-in covers every repository
        # the caller may use, and the next statement allows one.
        Sid      = "RegistrySignIn"
        Effect   = "Allow"
        Action   = "ecr:GetAuthorizationToken"
        Resource = "*"
      },
      {
        # The last three are what Lambda asks of whoever creates a function from an
        # image.
        Sid    = "PushImage"
        Effect = "Allow"
        Action = [
          "ecr:BatchCheckLayerAvailability",
          "ecr:CompleteLayerUpload",
          "ecr:DescribeImages",
          "ecr:InitiateLayerUpload",
          "ecr:PutImage",
          "ecr:UploadLayerPart",
          "ecr:BatchGetImage",
          "ecr:GetDownloadUrlForLayer",
          "ecr:GetRepositoryPolicy",
        ]
        Resource = aws_ecr_repository.functions.arn
      },
      {
        Sid    = "ManageFunctions"
        Effect = "Allow"
        Action = [
          "lambda:CreateFunction",
          "lambda:DeleteFunction",
          "lambda:DeleteFunctionEventInvokeConfig",
          "lambda:GetFunction",
          "lambda:GetFunctionCodeSigningConfig",
          "lambda:GetFunctionConcurrency",
          "lambda:GetFunctionConfiguration",
          "lambda:GetFunctionEventInvokeConfig",
          "lambda:ListTags",
          "lambda:ListVersionsByFunction",
          "lambda:PutFunctionEventInvokeConfig",
          "lambda:UpdateFunctionCode",
          "lambda:UpdateFunctionConfiguration",
        ]
        Resource = local.app_functions
      },
      {
        # AWS names no resource for creating a connection, so the condition is
        # what keeps it to this project's functions.
        Sid       = "ConnectQueueToFunction"
        Effect    = "Allow"
        Action    = "lambda:CreateEventSourceMapping"
        Resource  = "*"
        Condition = { ArnLike = { "lambda:FunctionArn" = local.app_functions } }
      },
      {
        # A connection's name is a number AWS picks when it is created, so it
        # cannot be written here. The condition limits these as well.
        Sid    = "ManageQueueConnection"
        Effect = "Allow"
        Action = [
          "lambda:DeleteEventSourceMapping",
          "lambda:GetEventSourceMapping",
          "lambda:UpdateEventSourceMapping",
        ]
        Resource  = "arn:aws:lambda:${local.regional}:event-source-mapping:*"
        Condition = { ArnLike = { "lambda:FunctionArn" = local.app_functions } }
      },
      {
        # Takes no condition on the function. It reads the tags and nothing else.
        Sid      = "ReadQueueConnectionTags"
        Effect   = "Allow"
        Action   = "lambda:ListTags"
        Resource = "arn:aws:lambda:${local.regional}:event-source-mapping:*"
      },
      {
        Sid    = "ManageQueues"
        Effect = "Allow"
        Action = [
          "sqs:CreateQueue",
          "sqs:DeleteQueue",
          "sqs:GetQueueAttributes",
          "sqs:GetQueueUrl",
          "sqs:ListQueueTags",
          "sqs:SetQueueAttributes",
        ]
        Resource = local.app_queues
      },
      {
        Sid    = "ManageSchedules"
        Effect = "Allow"
        Action = [
          "scheduler:CreateSchedule",
          "scheduler:DeleteSchedule",
          "scheduler:GetSchedule",
          "scheduler:UpdateSchedule",
        ]
        Resource = "arn:aws:scheduler:${local.regional}:schedule/default/${local.name}-*"
      },
      {
        # AWS lists log groups by a prefix and cannot limit who may ask. It shows
        # the groups' names and settings, never a line of a log.
        Sid      = "ListLogGroups"
        Effect   = "Allow"
        Action   = "logs:DescribeLogGroups"
        Resource = "*"
      },
      {
        Sid    = "ManageLogGroups"
        Effect = "Allow"
        Action = [
          "logs:CreateLogGroup",
          "logs:DeleteLogGroup",
          "logs:DeleteRetentionPolicy",
          "logs:ListTagsForResource",
          "logs:PutRetentionPolicy",
        ]
        # AWS writes a log group's name with and without the ending, by the call.
        Resource = [local.app_log_groups, "${local.app_log_groups}:*"]
      },
      {
        Sid    = "ManageAlarms"
        Effect = "Allow"
        Action = [
          "cloudwatch:DeleteAlarms",
          "cloudwatch:DescribeAlarms",
          "cloudwatch:ListTagsForResource",
          "cloudwatch:PutMetricAlarm",
        ]
        Resource = "arn:aws:cloudwatch:${local.regional}:alarm:${local.name}-*"
      },
      {
        # Whoever may write a role's policy could write one that allows
        # everything. So each of these works only on a role that carries the
        # boundary below, and nothing here can remove the boundary.
        Sid    = "WriteRolesInsideTheBoundary"
        Effect = "Allow"
        Action = [
          "iam:CreateRole",
          "iam:DeleteRolePolicy",
          "iam:PutRolePermissionsBoundary",
          "iam:PutRolePolicy",
        ]
        Resource  = local.app_roles
        Condition = { StringEquals = { "iam:PermissionsBoundary" = aws_iam_policy.function_boundary.arn } }
      },
      {
        Sid    = "ManageRoles"
        Effect = "Allow"
        Action = [
          "iam:DeleteRole",
          "iam:GetRole",
          "iam:GetRolePolicy",
          "iam:ListAttachedRolePolicies",
          "iam:ListInstanceProfilesForRole",
          "iam:ListRolePolicies",
          "iam:ListRoleTags",
          "iam:UpdateAssumeRolePolicy",
          "iam:UpdateRole",
          "iam:UpdateRoleDescription",
        ]
        Resource = local.app_roles
      },
      {
        Sid       = "HandRolesToFunctionsAndSchedules"
        Effect    = "Allow"
        Action    = "iam:PassRole"
        Resource  = local.app_roles
        Condition = { StringEquals = { "iam:PassedToService" = ["lambda.amazonaws.com", "scheduler.amazonaws.com"] } }
      },
    ]
  })
}

# The most any role the app creates can do, whatever its own policy says. Each
# role's own policy, in the app root, is narrower.
resource "aws_iam_policy" "function_boundary" {
  name        = "${local.name}-function-boundary"
  description = "The most that a role of the ${local.name} functions and schedules can do"

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "WriteLogs"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${local.app_log_groups}:*"
      },
      {
        Sid      = "ReadParameters"
        Effect   = "Allow"
        Action   = ["ssm:GetParameter"]
        Resource = local.app_parameters
      },
      {
        # AWS's own key for encrypted parameters lets everyone in the account
        # decrypt through Systems Manager, so no role asks for this. It is here
        # so that the boundary does not take it away. A key has a number for a
        # name, so the service is what is named.
        Sid       = "DecryptParameters"
        Effect    = "Allow"
        Action    = ["kms:Decrypt"]
        Resource  = "arn:aws:kms:${local.regional}:key/*"
        Condition = { StringEquals = { "kms:ViaService" = "ssm.${var.aws_region}.amazonaws.com" } }
      },
      {
        Sid      = "UseQueues"
        Effect   = "Allow"
        Action   = ["sqs:DeleteMessage", "sqs:GetQueueAttributes", "sqs:ReceiveMessage", "sqs:SendMessage"]
        Resource = local.app_queues
      },
      {
        Sid      = "StartFunctions"
        Effect   = "Allow"
        Action   = ["lambda:InvokeFunction"]
        Resource = local.app_functions
      },
    ]
  })
}
