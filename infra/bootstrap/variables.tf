variable "aws_region" {
  type        = string
  description = "The AWS region everything runs in, such as us-east-1. The app uses the same one."

  validation {
    condition     = can(regex("^[a-z]{2}(-[a-z]+)+-[0-9]$", var.aws_region))
    error_message = "Give a region's code, such as us-east-1."
  }
}

variable "alarm_email" {
  type        = string
  description = "The address that the budget's warnings and the functions' alarms go to."

  validation {
    condition     = can(regex("^[^@[:space:]]+@[^@[:space:]]+\\.[^@[:space:]]+$", var.alarm_email))
    error_message = "Give one email address."
  }
}

variable "monthly_budget_dollars" {
  type        = number
  default     = 5
  description = "The monthly spending, in US dollars, that the budget warns about. It warns and does not stop anything."

  validation {
    condition     = var.monthly_budget_dollars >= 1
    error_message = "The budget must be at least one dollar."
  }
}

# It has no default. A copy whose owner forgot it would let the workflows of
# another repository into their AWS account, and nothing would tell them.
variable "github_subject_prefix" {
  type        = string
  description = "How GitHub names the repository that may deploy, in the tokens it signs for a workflow. The numbers belong to the account and the repository for good, so a later repository of the same name is not trusted. infra/README.md, step 2, has the command that prints it."

  # Both forms GitHub uses are accepted: older repositories have no numbers.
  validation {
    condition     = can(regex("^repo:[A-Za-z0-9-]+(@[0-9]+)?/[A-Za-z0-9._-]+(@[0-9]+)?$", var.github_subject_prefix))
    error_message = "Give the prefix exactly as GitHub reports it, with no wildcard."
  }
}
