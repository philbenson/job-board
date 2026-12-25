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

# Named as AWS would name them, so that the boundary's patterns can be tried on them.
override_resource {
  target = aws_sqs_queue.scoring
  values = { arn = "arn:aws:sqs:us-east-1:123456789012:job-board-scoring" }
}

override_resource {
  target = aws_lambda_function.fetcher
  values = { arn = "arn:aws:lambda:us-east-1:123456789012:function:job-board-fetcher" }
}

override_resource {
  target = aws_lambda_function.dispatch
  values = { arn = "arn:aws:lambda:us-east-1:123456789012:function:job-board-dispatch" }
}

variables {
  aws_region            = "us-east-1"
  alarm_email           = "owner@example.com"
  github_subject_prefix = "repo:example-owner@1234567/job-board@7654321"
  image_tag             = "0123456789abcdef0123456789abcdef01234567"
  fetcher_package       = "versions.tf" # any file that exists: nothing is uploaded
  greenhouse_boards     = "example-one"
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
  # A boundary only caps: an action it leaves out, or allows only on something
  # else, is refused however the function's own policy reads.
  assert {
    condition = alltrue(flatten([
      for role in concat(values(aws_iam_role_policy.function), values(aws_iam_role_policy.schedule)) : [
        for s in jsondecode(role.policy).Statement : [
          for pair in setproduct(flatten([s.Action]), flatten([s.Resource])) : anytrue(flatten([
            for b in jsondecode(run.bootstrap.function_boundary_policy).Statement : [
              for allowed in flatten([b.Resource]) :
              contains(flatten([b.Action]), pair[0]) && can(regex("^${replace(allowed, "*", ".*")}$", pair[1]))
            ]
          ]))
        ]
      ]
    ]))
    error_message = "A function's policy grants an action, or a resource, that the boundary would refuse."
  }
}
