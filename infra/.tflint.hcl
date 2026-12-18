# Read by `tflint --init` and `tflint --recursive --config "$PWD/.tflint.hcl"`, run from this folder.

plugin "terraform" {
  enabled = true
  preset  = "recommended"
}

# Knows which values AWS accepts, such as a runtime's name, without asking AWS.
plugin "aws" {
  enabled = true
  version = "0.50.0"
  source  = "github.com/terraform-linters/tflint-ruleset-aws"
}
