output "functions" {
  description = "Each function's name, for starting one by hand and for finding its log."
  value = {
    fetcher  = aws_lambda_function.fetcher.function_name
    dispatch = aws_lambda_function.dispatch.function_name
    scoring  = aws_lambda_function.scoring.function_name
  }
}

output "scoring_queue_url" {
  description = "The queue of people waiting to be scored."
  value       = aws_sqs_queue.scoring.url
}

output "dead_letter_queue_url" {
  description = "The queue that keeps what scoring gave up on."
  value       = aws_sqs_queue.scoring_dead_letter.url
}
