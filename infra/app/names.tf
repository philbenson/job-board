data "aws_caller_identity" "current" {}

locals {
  name       = "job-board"
  account_id = data.aws_caller_identity.current.account_id
  regional   = "${var.aws_region}:${local.account_id}"

  functions = toset(["fetcher", "dispatch", "scoring"])

  # Created by the bootstrap root and named here, rather than read from its
  # state. The tests build both roots and compare these with what it creates.
  function_image        = "${local.account_id}.dkr.ecr.${var.aws_region}.amazonaws.com/${local.name}-functions:${var.image_tag}"
  alarm_topic           = "arn:aws:sns:${local.regional}:${local.name}-alarms"
  role_path             = "/job-board/"
  role_boundary         = "arn:aws:iam::${local.account_id}:policy/${local.name}-function-boundary"
  default_schedules_arn = "arn:aws:scheduler:${local.regional}:schedule-group/default"
}
