# The invariant of this folder: Terraform never holds a secret.
#
# The two secrets are encrypted Systems Manager parameters that the owner creates
# with one command each, as infra/README.md shows under "The two secrets".
# Terraform knows their names, gives the names to the functions, and lets the
# right roles read them. It must not create a parameter or look one up, keep a
# secret in AWS's other store or make a password, because each would write the
# secret's value into the state file in plain text. A test searches both roots for
# all of them.
#
# The lists of boards are no such secret, since they open nothing. They come from
# GitHub's secrets, and are sensitive here, to stay out of the public workflow log, and
# the state holds them like any other setting.
locals {
  database_url_parameter = "/${local.name}/database-url"
  model_key_parameter    = "/${local.name}/model-key-encryption-key"

  parameter_arns = {
    for name in [local.database_url_parameter, local.model_key_parameter] :
    name => "arn:aws:ssm:${local.regional}:parameter${name}"
  }
}
