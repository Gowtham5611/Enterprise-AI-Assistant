#!/usr/bin/env bash
set -euo pipefail

export AWS_DEFAULT_REGION="ap-south-1"
BUCKET="${S3_BUCKET:-enterprise-rag-local}"

echo "[localstack-init] Creating S3 bucket: $BUCKET"
awslocal s3 mb "s3://${BUCKET}" || true
awslocal s3api put-bucket-cors --bucket "$BUCKET" --cors-configuration '{
  "CORSRules": [{
    "AllowedHeaders": ["*"],
    "AllowedMethods": ["GET", "PUT", "POST", "HEAD"],
    "AllowedOrigins": ["http://localhost:3000", "http://127.0.0.1:3000"],
    "ExposeHeaders": ["ETag"],
    "MaxAgeSeconds": 3000
  }]
}'

echo "[localstack-init] Creating SQS queues and DLQs (maxReceiveCount=3)"
INGEST_DLQ_URL=$(awslocal sqs create-queue --queue-name enterprise-rag-ingest-dlq --query QueueUrl --output text)
INGEST_DLQ_ARN=$(awslocal sqs get-queue-attributes --queue-url "$INGEST_DLQ_URL" --attribute-names QueueArn --query Attributes.QueueArn --output text)
awslocal sqs create-queue \
  --queue-name enterprise-rag-ingest \
  --attributes "{\"ReceiveMessageWaitTimeSeconds\":\"20\",\"VisibilityTimeout\":\"300\",\"RedrivePolicy\":\"{\\\"deadLetterTargetArn\\\":\\\"${INGEST_DLQ_ARN}\\\",\\\"maxReceiveCount\\\":\\\"3\\\"}\"}"

REPORT_DLQ_URL=$(awslocal sqs create-queue --queue-name enterprise-rag-report-dlq --query QueueUrl --output text)
REPORT_DLQ_ARN=$(awslocal sqs get-queue-attributes --queue-url "$REPORT_DLQ_URL" --attribute-names QueueArn --query Attributes.QueueArn --output text)
awslocal sqs create-queue \
  --queue-name enterprise-rag-report \
  --attributes "{\"ReceiveMessageWaitTimeSeconds\":\"20\",\"VisibilityTimeout\":\"900\",\"RedrivePolicy\":\"{\\\"deadLetterTargetArn\\\":\\\"${REPORT_DLQ_ARN}\\\",\\\"maxReceiveCount\\\":\\\"3\\\"}\"}"

echo "[localstack-init] Creating DynamoDB tables (jobs, cache, ratelimit)"
awslocal dynamodb create-table \
  --table-name enterprise-rag-jobs \
  --attribute-definitions AttributeName=job_id,AttributeType=S \
  --key-schema AttributeName=job_id,KeyType=HASH \
  --billing-mode PAY_PER_REQUEST || true
awslocal dynamodb update-time-to-live --table-name enterprise-rag-jobs --time-to-live-specification Enabled=true,AttributeName=ttl || true

for tbl in enterprise-rag-cache enterprise-rag-ratelimit; do
  awslocal dynamodb create-table \
    --table-name "$tbl" \
    --attribute-definitions AttributeName=cache_key,AttributeType=S \
    --key-schema AttributeName=cache_key,KeyType=HASH \
    --billing-mode PAY_PER_REQUEST || true
  awslocal dynamodb update-time-to-live --table-name "$tbl" --time-to-live-specification Enabled=true,AttributeName=ttl || true
done

echo "[localstack-init] Done!"
