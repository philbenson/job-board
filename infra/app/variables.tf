variable "aws_region" {
  type        = string
  description = "The AWS region, the same one bootstrap was applied in."

  validation {
    condition     = can(regex("^[a-z]{2}(-[a-z]+)+-[0-9]$", var.aws_region))
    error_message = "Give a region's code, such as us-east-1."
  }
}

variable "image_tag" {
  type        = string
  description = "The commit the functions' image was built from, which is also its tag."

  validation {
    condition     = can(regex("^[0-9a-f]{40}$", var.image_tag))
    error_message = "Give the commit's full 40-character hash."
  }
}

variable "fetcher_package" {
  type        = string
  description = "The path of the zip file that holds the fetcher's program, named bootstrap."

  validation {
    condition     = fileexists(var.fetcher_package)
    error_message = "There is no file at that path. Build the fetcher's zip file first."
  }
}

# The fetcher decides what the name of a board or a place may hold, and one name it
# refuses stops every source from being read. So each list is held to the fetcher's
# own rule before it is deployed. Only a name given twice is left for it to refuse,
# in two letter cases too where the source takes either.
locals {
  # boardName and placeName in fetcher/internal/settings/settings.go: a test compares them
  board_name = "[A-Za-z0-9][A-Za-z0-9._-]{0,99}"
  place_name = "[a-z0-9][a-z0-9_-]{0,99}"

  board_list = "^(${local.board_name}(,${local.board_name})*)?$"
  place_list = "^(${local.place_name}(,${local.place_name})*)?$"
}

# The three lists of boards name the companies that the owner follows, and anybody can
# read the deploy workflow's log. Two things hide them there, and neither is enough alone.
# GitHub hides a secret only where the whole of it appears. Terraform hides what is
# sensitive, but prints an error of AWS as it comes, and that can quote a function's
# settings.
variable "greenhouse_boards" {
  type        = string
  default     = ""
  sensitive   = true
  description = "The Greenhouse boards to read, separated by commas. Empty reads none."

  validation {
    condition     = can(regex(local.board_list, var.greenhouse_boards))
    error_message = "Separate the boards by single commas, with no spaces. Each begins with a letter or a digit, and is at most 100 letters, digits, dots, hyphens and underscores."
  }
}

variable "lever_boards" {
  type        = string
  default     = ""
  sensitive   = true
  description = "The Lever boards to read, separated by commas, each with the capitals its address has. Empty reads none."

  validation {
    condition     = can(regex(local.board_list, var.lever_boards))
    error_message = "Separate the boards by single commas, with no spaces. Each begins with a letter or a digit, and is at most 100 letters, digits, dots, hyphens and underscores."
  }
}

variable "ashby_boards" {
  type        = string
  default     = ""
  sensitive   = true
  description = "The Ashby boards to read, separated by commas. Empty reads none."

  validation {
    condition     = can(regex(local.board_list, var.ashby_boards))
    error_message = "Separate the boards by single commas, with no spaces. Each begins with a letter or a digit, and is at most 100 letters, digits, dots, hyphens and underscores."
  }
}

variable "jobicy_geo" {
  type        = string
  default     = ""
  description = "The places to ask Jobicy for, by its own names for them in lower case, separated by commas, as in usa,canada. Empty leaves Jobicy unread."

  validation {
    condition     = can(regex(local.place_list, var.jobicy_geo))
    error_message = "Separate the places by single commas, with no spaces. Each begins with a letter or a digit, and is at most 100 lower-case letters, digits, hyphens and underscores, as in usa,canada."
  }
}

variable "schedule_time_zone" {
  type        = string
  default     = "UTC"
  description = "The time zone the fetcher's hour is read in, such as America/New_York. Dispatch always runs in UTC."

  validation {
    condition     = var.schedule_time_zone != ""
    error_message = "Name a time zone, such as UTC."
  }
}
