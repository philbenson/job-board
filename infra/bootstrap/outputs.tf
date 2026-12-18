output "deploy_role_arn" {
  description = "The repository variable AWS_DEPLOY_ROLE_ARN."
  value       = aws_iam_role.deploy.arn
}

output "state_bucket" {
  description = "The repository variable TERRAFORM_STATE_BUCKET."
  value       = aws_s3_bucket.state.bucket
}

output "names" {
  description = "The names the app root writes for itself, for its tests to compare."
  value = {
    alarm_topic       = aws_sns_topic.alarms.name
    app_role_path     = local.app_role_path
    function_boundary = aws_iam_policy.function_boundary.name
    image_repository  = aws_ecr_repository.functions.name
  }
}

output "function_boundary_policy" {
  description = "The most the functions' roles can do, for the app root's tests to compare."
  value       = aws_iam_policy.function_boundary.policy
}
