locals {
  lambda_builds_dir = var.lambda_builds_dir != "" ? var.lambda_builds_dir : "${path.module}/builds"
  common_lambda_env = {
    DEPLOY_MODE                 = "aws"
    ENVIRONMENT                 = "production"
    STORAGE_BACKEND             = "s3"
    QUEUE_BACKEND               = "sqs"
    CACHE_BACKEND               = "dynamodb"
    SECRETS_BACKEND             = "ssm"
    OCR_BACKEND                 = "local"
    ALLOW_LOCAL_FALLBACKS       = "false"
    LLM_BACKEND                 = var.llm_backend
    EMBEDDING_BACKEND           = var.embedding_backend
    SSM_PREFIX                  = var.ssm_prefix
    S3_BUCKET                   = aws_s3_bucket.app.id
    SQS_QUEUE_URL               = aws_sqs_queue.ingest.url
    SQS_REPORT_QUEUE_URL        = aws_sqs_queue.report.url
    DYNAMODB_JOBS_TABLE         = aws_dynamodb_table.jobs.name
    DYNAMODB_CACHE_TABLE        = aws_dynamodb_table.cache.name
    DYNAMODB_RATELIMIT_TABLE    = aws_dynamodb_table.ratelimit.name
    CUSTOM_DOMAIN               = var.custom_domain
    REGISTRATION_MODE           = "approval"
    MAX_VISION_ITEMS_PER_DOC    = "30"
    VISION_RPM_BUDGET           = "8"
    VISION_TPM_BUDGET           = "24000"
    CHAT_ATTACHMENT_MAX_FILES   = "3"
    CHAT_ATTACHMENT_MAX_SIZE_MB = "5"
    LOG_LEVEL                   = "INFO"
  }
}

resource "aws_lambda_layer_version" "deps" {
  layer_name               = "${local.name_prefix}-deps"
  filename                 = var.artifacts_bucket == "" ? "${local.lambda_builds_dir}/deps_layer.zip" : null
  s3_bucket                = var.artifacts_bucket != "" ? var.artifacts_bucket : null
  s3_key                   = var.artifacts_bucket != "" ? "artifacts/deps_layer.zip" : null
  source_code_hash         = try(filebase64sha256("${local.lambda_builds_dir}/deps_layer.zip"), null)
  compatible_runtimes      = ["python3.11"]
  compatible_architectures = ["arm64"]
}

resource "aws_lambda_layer_version" "media" {
  layer_name               = "${local.name_prefix}-media"
  filename                 = var.artifacts_bucket == "" ? "${local.lambda_builds_dir}/media_layer.zip" : null
  s3_bucket                = var.artifacts_bucket != "" ? var.artifacts_bucket : null
  s3_key                   = var.artifacts_bucket != "" ? "artifacts/media_layer.zip" : null
  source_code_hash         = try(filebase64sha256("${local.lambda_builds_dir}/media_layer.zip"), null)
  compatible_runtimes      = ["python3.11"]
  compatible_architectures = ["arm64"]
}

resource "aws_lambda_layer_version" "agent" {
  layer_name               = "${local.name_prefix}-agent"
  filename                 = var.artifacts_bucket == "" ? "${local.lambda_builds_dir}/agent_layer.zip" : null
  s3_bucket                = var.artifacts_bucket != "" ? var.artifacts_bucket : null
  s3_key                   = var.artifacts_bucket != "" ? "artifacts/agent_layer.zip" : null
  source_code_hash         = try(filebase64sha256("${local.lambda_builds_dir}/agent_layer.zip"), null)
  compatible_runtimes      = ["python3.11"]
  compatible_architectures = ["arm64"]
}

# 1. FastAPI ASGI Lambda (Mangum + Function URL)
resource "aws_lambda_function" "api" {
  function_name    = "${local.name_prefix}-api"
  role             = aws_iam_role.api_lambda.arn
  runtime          = "python3.11"
  architectures    = ["arm64"]
  handler          = "app.lambda_handler.handler"
  filename         = var.artifacts_bucket == "" ? "${local.lambda_builds_dir}/api.zip" : null
  s3_bucket        = var.artifacts_bucket != "" ? var.artifacts_bucket : null
  s3_key           = var.artifacts_bucket != "" ? "artifacts/api.zip" : null
  source_code_hash = try(filebase64sha256("${local.lambda_builds_dir}/api.zip"), null)
  layers           = [aws_lambda_layer_version.deps.arn, aws_lambda_layer_version.media.arn]
  memory_size      = 1024
  timeout          = 60

  environment {
    variables = local.common_lambda_env
  }

  depends_on = [aws_cloudwatch_log_group.api]
}

resource "aws_lambda_function_url" "api" {
  function_name      = aws_lambda_function.api.function_name
  authorization_type = "NONE" # CloudFront routes /api/* here; JWT auth enforced inside FastAPI
}

resource "aws_lambda_permission" "api_url_invoke" {
  statement_id  = "FunctionURLAllowInvokeFunction"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.api.function_name
  principal     = "*"
}

# 2. S3 ObjectCreated -> SQS Ingest Trigger
resource "aws_lambda_function" "ingest_trigger" {
  function_name    = "${local.name_prefix}-ingest-trigger"
  role             = aws_iam_role.ingest_trigger.arn
  runtime          = "python3.12"
  architectures    = ["arm64"]
  handler          = "handler.handler"
  filename         = var.artifacts_bucket == "" ? "${local.lambda_builds_dir}/ingest_trigger.zip" : null
  s3_bucket        = var.artifacts_bucket != "" ? var.artifacts_bucket : null
  s3_key           = var.artifacts_bucket != "" ? "artifacts/ingest_trigger.zip" : null
  source_code_hash = try(filebase64sha256("${local.lambda_builds_dir}/ingest_trigger.zip"), null)
  memory_size      = 128
  timeout          = 15

  environment {
    variables = {
      SQS_QUEUE_URL    = aws_sqs_queue.ingest.url
      MAX_UPLOAD_BYTES = "10485760"
    }
  }

  depends_on = [aws_cloudwatch_log_group.ingest_trigger]
}

resource "aws_lambda_permission" "allow_s3_trigger" {
  statement_id  = "AllowExecutionFromS3Bucket"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.ingest_trigger.function_name
  principal     = "s3.amazonaws.com"
  source_arn    = aws_s3_bucket.app.arn
}

# 3. SQS Ingestion Worker
resource "aws_lambda_function" "ingest_worker" {
  function_name    = "${local.name_prefix}-ingest-worker"
  role             = aws_iam_role.ingest_worker.arn
  runtime          = "python3.11"
  architectures    = ["arm64"]
  handler          = "handler.handler"
  filename         = var.artifacts_bucket == "" ? "${local.lambda_builds_dir}/ingest_worker.zip" : null
  s3_bucket        = var.artifacts_bucket != "" ? var.artifacts_bucket : null
  s3_key           = var.artifacts_bucket != "" ? "artifacts/ingest_worker.zip" : null
  source_code_hash = try(filebase64sha256("${local.lambda_builds_dir}/ingest_worker.zip"), null)
  layers           = [aws_lambda_layer_version.deps.arn, aws_lambda_layer_version.media.arn]
  memory_size      = 1024
  timeout          = 300

  environment {
    variables = local.common_lambda_env
  }

  depends_on = [aws_cloudwatch_log_group.ingest_worker]
}

resource "aws_lambda_event_source_mapping" "ingest_sqs" {
  event_source_arn        = aws_sqs_queue.ingest.arn
  function_name           = aws_lambda_function.ingest_worker.arn
  batch_size              = 1
  function_response_types = ["ReportBatchItemFailures"]

  scaling_config {
    maximum_concurrency = 2
  }
}

# 4. SQS Long Report / LangGraph Worker (up to 15 min)
resource "aws_lambda_function" "report_worker" {
  function_name    = "${local.name_prefix}-report-worker"
  role             = aws_iam_role.report_worker.arn
  runtime          = "python3.11"
  architectures    = ["arm64"]
  handler          = "handler.handler"
  filename         = var.artifacts_bucket == "" ? "${local.lambda_builds_dir}/report_worker.zip" : null
  s3_bucket        = var.artifacts_bucket != "" ? var.artifacts_bucket : null
  s3_key           = var.artifacts_bucket != "" ? "artifacts/report_worker.zip" : null
  source_code_hash = try(filebase64sha256("${local.lambda_builds_dir}/report_worker.zip"), null)
  layers           = [aws_lambda_layer_version.deps.arn, aws_lambda_layer_version.agent.arn]
  memory_size      = 1024
  timeout          = 900

  environment {
    variables = local.common_lambda_env
  }

  depends_on = [aws_cloudwatch_log_group.report_worker]
}

resource "aws_lambda_event_source_mapping" "report_sqs" {
  event_source_arn        = aws_sqs_queue.report.arn
  function_name           = aws_lambda_function.report_worker.arn
  batch_size              = 1
  function_response_types = ["ReportBatchItemFailures"]

  scaling_config {
    maximum_concurrency = 2
  }
}
