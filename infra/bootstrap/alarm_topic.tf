# The topic is here and not in the app because of the address: the app's plan is
# printed in this public repository's workflow log.
#
# It is not encrypted with the key AWS manages for topics, because an alarm may
# not use that key and its message would be lost. The messages hold an alarm's
# name and numbers, and nothing about a person.
resource "aws_sns_topic" "alarms" {
  name = "${local.name}-alarms"
}

# AWS emails a link, and sends nothing more until the link is followed.
resource "aws_sns_topic_subscription" "owner" {
  topic_arn = aws_sns_topic.alarms.arn
  protocol  = "email"
  endpoint  = var.alarm_email
}
