# Run with `terraform test`. The provider is a stand-in, so nothing here reaches
# AWS and no account is needed.

mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "123456789012" }
  }

  mock_resource "aws_iam_openid_connect_provider" {
    defaults = { arn = "arn:aws:iam::123456789012:oidc-provider/token.actions.githubusercontent.com" }
  }

  mock_resource "aws_iam_policy" {
    defaults = { arn = "arn:aws:iam::123456789012:policy/job-board-function-boundary" }
  }

  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::123456789012:role/job-board-deploy" }
  }

  mock_resource "aws_s3_bucket" {
    defaults = { arn = "arn:aws:s3:::job-board-terraform-state-123456789012" }
  }

  mock_resource "aws_sns_topic" {
    defaults = { arn = "arn:aws:sns:us-east-1:123456789012:job-board-alarms" }
  }

  mock_resource "aws_ecr_repository" {
    defaults = {
      arn            = "arn:aws:ecr:us-east-1:123456789012:repository/job-board-functions"
      repository_url = "123456789012.dkr.ecr.us-east-1.amazonaws.com/job-board-functions"
    }
  }
}

variables {
  aws_region            = "us-east-1"
  alarm_email           = "owner@example.com"
  github_subject_prefix = "repo:example-owner@1234567/job-board@7654321"
}

run "budget_warns_early_and_counts_what_credits_hide" {
  assert {
    condition     = aws_budgets_budget.monthly.limit_amount == "5" && aws_budgets_budget.monthly.time_unit == "MONTHLY"
    error_message = "The budget must be five dollars a month unless the owner says otherwise."
  }

  assert {
    condition = toset([
      for n in aws_budgets_budget.monthly.notification : "${n.notification_type} ${n.threshold}"
    ]) == toset(["ACTUAL 50", "ACTUAL 80", "ACTUAL 100", "FORECASTED 100"])
    error_message = "The budget must warn at 50, 80 and 100 percent spent and at 100 percent forecast."
  }

  assert {
    condition     = alltrue([for n in aws_budgets_budget.monthly.notification : n.subscriber_email_addresses == toset(["owner@example.com"])])
    error_message = "Every budget warning must reach the owner's address."
  }

  assert {
    condition     = !aws_budgets_budget.monthly.cost_types[0].include_credit && !aws_budgets_budget.monthly.cost_types[0].include_refund
    error_message = "A new account's credits would hide the spending from the budget until they ran out."
  }
}

run "state_bucket_is_private_and_keeps_old_versions" {
  assert {
    condition     = aws_s3_bucket_versioning.state.versioning_configuration[0].status == "Enabled"
    error_message = "The state bucket must keep old versions."
  }

  assert {
    condition = alltrue([
      aws_s3_bucket_public_access_block.state.block_public_acls,
      aws_s3_bucket_public_access_block.state.block_public_policy,
      aws_s3_bucket_public_access_block.state.ignore_public_acls,
      aws_s3_bucket_public_access_block.state.restrict_public_buckets,
    ])
    error_message = "The state bucket must refuse every kind of public access."
  }
}

run "registry_never_rewrites_a_tag" {
  assert {
    condition     = aws_ecr_repository.functions.image_tag_mutability == "IMMUTABLE"
    error_message = "A commit's image must never change once pushed."
  }

  assert {
    condition     = jsondecode(aws_ecr_lifecycle_policy.functions.policy).rules[0].selection.countNumber == 10
    error_message = "The registry must keep the last ten images."
  }
}

run "deploy_role_trusts_one_environment_of_one_repository_on_main" {
  # The whole policy is compared, so a second statement, a wildcard or a
  # loosened operator fails as surely as a wrong subject.
  assert {
    condition = jsondecode(aws_iam_role.deploy.assume_role_policy) == jsondecode(jsonencode({
      Version = "2012-10-17"
      Statement = [{
        Effect    = "Allow"
        Action    = "sts:AssumeRoleWithWebIdentity"
        Principal = { Federated = "arn:aws:iam::123456789012:oidc-provider/token.actions.githubusercontent.com" }
        Condition = {
          StringEquals = {
            "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
            "token.actions.githubusercontent.com:sub" = "repo:example-owner@1234567/job-board@7654321:environment:aws"
            "token.actions.githubusercontent.com:ref" = "refs/heads/main"
          }
        }
      }]
    }))
    error_message = "Only the aws environment of this repository, on main, may take the deploy role."
  }

  # A job in another environment gets a token with another subject, which AWS refuses.
  assert {
    condition     = strcontains(file("${path.module}/../../.github/workflows/deploy-aws.yml"), "\n    environment: aws\n")
    error_message = "The deploy workflow must run in the environment the role trusts."
  }
}

run "subject_prefix_refuses_a_wildcard" {
  command = plan

  variables {
    github_subject_prefix = "repo:example-owner@1234567/*"
  }

  expect_failures = [var.github_subject_prefix]
}

# Read as text, since a test cannot expect the refusal of a variable left out.
run "the_repository_that_may_deploy_has_to_be_named" {
  command = plan

  assert {
    condition     = !strcontains(regex("(?s)variable \"github_subject_prefix\" \\{\n.*?\n\\}\n", file("${path.module}/variables.tf")), "default")
    error_message = "With a default, a copy set up without this line would let another repository's workflows into its owner's account."
  }
}

run "deploy_role_stays_inside_the_project" {
  # Every statement either names only this project's resources or is one of the
  # few whose actions AWS cannot limit to a resource.
  assert {
    condition = alltrue([
      for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement :
      alltrue([for r in flatten([s.Resource]) : strcontains(r, "job-board")]) || contains(
        ["RegistrySignIn", "ListLogGroups", "ConnectQueueToFunction", "ManageQueueConnection", "ReadQueueConnectionTags"], s.Sid
      )
    ])
    error_message = "A deploy statement reaches resources outside this project."
  }

  assert {
    condition = alltrue([
      for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement :
      alltrue([for a in flatten([s.Action]) : !strcontains(a, "*")])
    ])
    error_message = "Every action the deploy role may take must be named in full."
  }

  # The two that act on any connection between a queue and a function do so only
  # for this project's functions.
  assert {
    condition = alltrue([
      for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement :
      s.Condition.ArnLike["lambda:FunctionArn"] == "arn:aws:lambda:us-east-1:123456789012:function:job-board-*"
      if contains(["ConnectQueueToFunction", "ManageQueueConnection"], s.Sid)
    ])
    error_message = "The deploy role may connect a queue only to this project's functions."
  }
}

run "deploy_role_cannot_give_itself_or_a_function_more" {
  # What a role can do is changed only while the boundary stays on it.
  assert {
    condition = alltrue([
      for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement :
      try(s.Condition.StringEquals["iam:PermissionsBoundary"], "") == aws_iam_policy.function_boundary.arn
      if length(setintersection(flatten([s.Action]), [
        "iam:CreateRole", "iam:PutRolePolicy", "iam:AttachRolePolicy", "iam:PutRolePermissionsBoundary",
      ])) > 0
    ])
    error_message = "The deploy role could create or widen a role that has no boundary."
  }

  assert {
    condition = alltrue([
      for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement :
      flatten([s.Resource]) == ["arn:aws:iam::123456789012:role/job-board/*"]
      if anytrue([for a in flatten([s.Action]) : startswith(a, "iam:")])
    ])
    error_message = "The deploy role may manage only the roles under this project's path, which its own is not."
  }

  # Any statement that hands a role over counts, so a second one without the
  # condition fails as surely as the first one losing it.
  assert {
    condition = jsonencode([
      for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement : try(s.Condition, null)
      if contains(flatten([s.Action]), "iam:PassRole")
    ]) == jsonencode([{ StringEquals = { "iam:PassedToService" = ["lambda.amazonaws.com", "scheduler.amazonaws.com"] } }])
    error_message = "The deploy role may hand a role only to Lambda and to the scheduler."
  }

  assert {
    condition     = !strcontains(aws_iam_role_policy.deploy.policy, "iam:DeleteRolePermissionsBoundary") && !strcontains(aws_iam_role_policy.deploy.policy, "ssm:")
    error_message = "The deploy role may neither lift a boundary nor touch the parameters."
  }
}

run "the_boundary_allows_what_is_written_here_and_nothing_more" {
  # Compared whole, so a new statement, a wider action or resource, or a condition
  # taken away shows here as a change that someone has to write.
  assert {
    condition = jsondecode(aws_iam_policy.function_boundary.policy) == jsondecode(jsonencode({
      Version = "2012-10-17"
      Statement = [
        {
          Sid      = "WriteLogs"
          Effect   = "Allow"
          Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
          Resource = "arn:aws:logs:us-east-1:123456789012:log-group:/aws/lambda/job-board-*:*"
        },
        {
          Sid      = "ReadParameters"
          Effect   = "Allow"
          Action   = ["ssm:GetParameter"]
          Resource = "arn:aws:ssm:us-east-1:123456789012:parameter/job-board/*"
        },
        {
          Sid       = "DecryptParameters"
          Effect    = "Allow"
          Action    = ["kms:Decrypt"]
          Resource  = "arn:aws:kms:us-east-1:123456789012:key/*"
          Condition = { StringEquals = { "kms:ViaService" = "ssm.us-east-1.amazonaws.com" } }
        },
        {
          Sid      = "UseQueues"
          Effect   = "Allow"
          Action   = ["sqs:DeleteMessage", "sqs:GetQueueAttributes", "sqs:ReceiveMessage", "sqs:SendMessage"]
          Resource = "arn:aws:sqs:us-east-1:123456789012:job-board-*"
        },
        {
          Sid      = "StartFunctions"
          Effect   = "Allow"
          Action   = ["lambda:InvokeFunction"]
          Resource = "arn:aws:lambda:us-east-1:123456789012:function:job-board-*"
        },
      ]
    }))
    error_message = "The boundary must allow exactly what is written here: it is the most any role a deployment creates can do."
  }
}
