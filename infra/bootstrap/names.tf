data "aws_caller_identity" "current" {}

# The app root writes the same names instead of reading this root's state, and
# its tests build both roots and compare them.
locals {
  name       = "job-board"
  account_id = data.aws_caller_identity.current.account_id

  # The app's roles live under a path of their own. The deploy role does not, so
  # "manage the roles under this path" never includes itself.
  app_role_path = "/job-board/"
}
