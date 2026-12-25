# The repository is here and not in the app because a function cannot be created
# before its image exists: the workflow pushes the image, then applies the app.
resource "aws_ecr_repository" "functions" {
  name                 = "${local.name}-functions"
  image_tag_mutability = "IMMUTABLE"

  # Nothing reads the result by itself. infra/README.md says how to, under Looking
  # for security holes in the functions' image.
  image_scanning_configuration {
    scan_on_push = true
  }
}

# A function that has not run for weeks fetches its image again, so the image in
# use has to stay here. It is the last one deployed, and goes only after ten
# newer images were pushed and none of them deployed.
resource "aws_ecr_lifecycle_policy" "functions" {
  repository = aws_ecr_repository.functions.name

  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Keep the last ten images"
      selection = {
        tagStatus   = "any"
        countType   = "imageCountMoreThan"
        countNumber = 10
      }
      action = { type = "expire" }
    }]
  })
}

# Lambda adds this permission by itself when it is missing, but only for a caller
# allowed to rewrite the repository's policy, which the deploy role is not.
resource "aws_ecr_repository_policy" "functions" {
  repository = aws_ecr_repository.functions.name

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "LambdaPullsImages"
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
      Action    = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"]
    }]
  })
}
