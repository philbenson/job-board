# The two roots share names and no state. This builds both under a stand-in
# provider and checks that what one creates is what the other names.

mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "123456789012" }
  }

  # The provider checks that what it is given as an ARN reads like one.
  mock_resource "aws_sns_topic" {
    defaults = { arn = "arn:aws:sns:us-east-1:123456789012:any-topic" }
  }

  mock_resource "aws_iam_policy" {
    defaults = { arn = "arn:aws:iam::123456789012:policy/any-policy" }
  }

  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::123456789012:role/any-role" }
  }

  mock_resource "aws_sqs_queue" {
    defaults = { arn = "arn:aws:sqs:us-east-1:123456789012:any-queue" }
  }

  mock_resource "aws_lambda_function" {
    defaults = { arn = "arn:aws:lambda:us-east-1:123456789012:function:any-function" }
  }
}

variables {
  aws_region        = "us-east-1"
  alarm_email       = "owner@example.com"
  image_tag         = "0123456789abcdef0123456789abcdef01234567"
  fetcher_package   = "versions.tf" # any file that exists: nothing is uploaded
  greenhouse_boards = "example-one"
}

run "bootstrap" {
  module {
    source = "../bootstrap"
  }
}

run "app_uses_what_bootstrap_creates" {
  assert {
    condition     = startswith(aws_lambda_function.scoring.image_uri, "123456789012.dkr.ecr.us-east-1.amazonaws.com/${run.bootstrap.names.image_repository}:")
    error_message = "The functions' image must come from the repository that bootstrap creates."
  }

  assert {
    condition = alltrue([
      for alarm in concat(
        values(aws_cloudwatch_metric_alarm.errors),
        values(aws_cloudwatch_metric_alarm.silence),
        [aws_cloudwatch_metric_alarm.dead_letter, aws_cloudwatch_metric_alarm.overdue],
      ) : endswith(one(alarm.alarm_actions), ":${run.bootstrap.names.alarm_topic}")
    ])
    error_message = "The alarms must go to the topic that bootstrap creates."
  }

  assert {
    condition     = alltrue([for role in concat(values(aws_iam_role.function), values(aws_iam_role.schedule)) : role.path == run.bootstrap.names.app_role_path])
    error_message = "The roles must live under the path the deploy role may manage."
  }

  assert {
    condition     = alltrue([for role in concat(values(aws_iam_role.function), values(aws_iam_role.schedule)) : endswith(role.permissions_boundary, ":policy/${run.bootstrap.names.function_boundary}")])
    error_message = "The roles must carry the boundary that bootstrap creates."
  }
}

run "the_boundary_allows_everything_a_function_needs" {
  # A boundary only caps: an action it leaves out is refused however the
  # function's own policy reads.
  assert {
    condition = alltrue(flatten([
      for role in concat(values(aws_iam_role_policy.function), values(aws_iam_role_policy.schedule)) : [
        for s in jsondecode(role.policy).Statement : [
          for action in flatten([s.Action]) : contains(flatten([for b in jsondecode(run.bootstrap.function_boundary_policy).Statement : b.Action]), action)
        ]
      ]
    ]))
    error_message = "A function's policy grants an action that the boundary would refuse."
  }
}
