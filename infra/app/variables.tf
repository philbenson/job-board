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

# The fetcher decides what the name of a board or a place may hold. These checks
# only catch a list that could not be one, before it is deployed.

variable "greenhouse_boards" {
  type        = string
  default     = ""
  description = "The Greenhouse boards to read, separated by commas. Empty reads none."

  validation {
    condition     = can(regex("^([^,[:space:]]+(,[^,[:space:]]+)*)?$", var.greenhouse_boards))
    error_message = "Separate the boards by single commas, with no spaces."
  }
}

variable "lever_boards" {
  type        = string
  default     = ""
  description = "The Lever boards to read, separated by commas. Empty reads none."

  validation {
    condition     = can(regex("^([^,[:space:]]+(,[^,[:space:]]+)*)?$", var.lever_boards))
    error_message = "Separate the boards by single commas, with no spaces."
  }
}

variable "ashby_boards" {
  type        = string
  default     = ""
  description = "The Ashby boards to read, separated by commas. Empty reads none."

  validation {
    condition     = can(regex("^([^,[:space:]]+(,[^,[:space:]]+)*)?$", var.ashby_boards))
    error_message = "Separate the boards by single commas, with no spaces."
  }
}

variable "jobicy_geo" {
  type        = string
  default     = ""
  description = "The places to ask Jobicy for, by its own names for them, separated by commas. Empty leaves Jobicy unread."

  validation {
    condition     = can(regex("^([^,[:space:]]+(,[^,[:space:]]+)*)?$", var.jobicy_geo))
    error_message = "Separate the places by single commas, with no spaces."
  }
}

variable "schedule_time_zone" {
  type        = string
  default     = "UTC"
  description = "The time zone the schedules' hours are read in, such as America/New_York."

  validation {
    condition     = var.schedule_time_zone != ""
    error_message = "Name a time zone, such as UTC."
  }
}
