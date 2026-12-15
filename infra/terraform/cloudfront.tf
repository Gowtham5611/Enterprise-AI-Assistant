locals {
  api_origin_domain = replace(replace(aws_lambda_function_url.api.function_url, "https://", ""), "/", "")
}

resource "aws_cloudfront_origin_access_control" "site_oac" {
  name                              = "${local.name_prefix}-site-oac"
  description                       = "OAC for S3 static frontend site/"
  origin_access_control_origin_type = "s3"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

resource "aws_cloudfront_response_headers_policy" "security_headers" {
  name    = "${local.name_prefix}-security-headers"
  comment = "HSTS, nosniff, X-Frame-Options DENY, Referrer-Policy, CSP, Permissions-Policy"

  security_headers_config {
    strict_transport_security {
      access_control_max_age_sec = 31536000
      include_subdomains         = true
      preload                    = true
      override                   = true
    }

    content_type_options {
      override = true
    }

    frame_options {
      frame_option = "DENY"
      override     = true
    }

    referrer_policy {
      referrer_policy = "strict-origin-when-cross-origin"
      override        = true
    }

    content_security_policy {
      content_security_policy = "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https://*.s3.${var.aws_region}.amazonaws.com https://*.s3.amazonaws.com; font-src 'self' data:; connect-src 'self' https://*.s3.${var.aws_region}.amazonaws.com https://*.s3.amazonaws.com; frame-src 'self' blob:; media-src 'self' blob:; worker-src 'self' blob:; frame-ancestors 'none'; object-src 'none'; base-uri 'self'"
      override                = true
    }
  }

  custom_headers_config {
    items {
      header   = "Permissions-Policy"
      value    = "camera=(self), microphone=(), geolocation=()"
      override = true
    }
  }
}

resource "aws_cloudfront_function" "static_routes" {
  name    = "${local.name_prefix}-static-routes"
  runtime = "cloudfront-js-2.0"
  comment = "Rewrite extensionless and dynamic static-export routes (/chat/<id>, /agents/<id>) to exported HTML"
  publish = true
  code    = <<-EOF
    function handler(event) {
      var request = event.request;
      var uri = request.uri;

      if (uri === "/") {
        request.uri = "/index.html";
        return request;
      }

      var lastSlash = uri.lastIndexOf("/");
      var lastSegment = uri.substring(lastSlash + 1);
      if (lastSegment.indexOf(".") !== -1) {
        return request;
      }

      if (uri.length > 1 && uri.endsWith("/")) {
        uri = uri.slice(0, -1);
      }

      if (uri === "/admin") {
        request.uri = "/admin/users.html";
        return request;
      }

      if (uri.startsWith("/chat/")) {
        request.uri = "/chat/index.html";
        return request;
      }
      if (uri.startsWith("/agents/")) {
        request.uri = "/agents/index.html";
        return request;
      }

      request.uri = uri + ".html";
      return request;
    }
  EOF
}

data "aws_cloudfront_cache_policy" "caching_optimized" {
  name = "Managed-CachingOptimized"
}

data "aws_cloudfront_cache_policy" "caching_disabled" {
  name = "Managed-CachingDisabled"
}

data "aws_cloudfront_origin_request_policy" "all_viewer_except_host" {
  name = "Managed-AllViewerExceptHostHeader"
}

locals {
  has_custom_domain = var.custom_domain != "" && var.acm_certificate_arn != ""
}

resource "aws_cloudfront_distribution" "cdn" {
  enabled             = true
  is_ipv6_enabled     = true
  aliases             = local.has_custom_domain ? [var.custom_domain] : []
  comment             = "CloudFront distribution fronting S3 static export and Lambda API URL"
  default_root_object = "index.html"
  price_class         = "PriceClass_200"

  origin {
    domain_name              = aws_s3_bucket.app.bucket_regional_domain_name
    origin_id                = "s3-site"
    origin_path              = "/site"
    origin_access_control_id = aws_cloudfront_origin_access_control.site_oac.id
  }

  origin {
    domain_name = local.api_origin_domain
    origin_id   = "lambda-api"

    custom_origin_config {
      http_port              = 80
      https_port             = 443
      origin_protocol_policy = "https-only"
      origin_ssl_protocols   = ["TLSv1.2"]
      origin_read_timeout    = 60
    }
  }

  default_cache_behavior {
    target_origin_id           = "s3-site"
    viewer_protocol_policy     = "redirect-to-https"
    allowed_methods            = ["GET", "HEAD", "OPTIONS"]
    cached_methods             = ["GET", "HEAD"]
    compress                   = true
    cache_policy_id            = data.aws_cloudfront_cache_policy.caching_optimized.id
    response_headers_policy_id = aws_cloudfront_response_headers_policy.security_headers.id

    function_association {
      event_type   = "viewer-request"
      function_arn = aws_cloudfront_function.static_routes.arn
    }
  }

  ordered_cache_behavior {
    path_pattern               = "/api/*"
    target_origin_id           = "lambda-api"
    viewer_protocol_policy     = "redirect-to-https"
    allowed_methods            = ["GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"]
    cached_methods             = ["GET", "HEAD"]
    compress                   = false
    cache_policy_id            = data.aws_cloudfront_cache_policy.caching_disabled.id
    origin_request_policy_id   = data.aws_cloudfront_origin_request_policy.all_viewer_except_host.id
    response_headers_policy_id = aws_cloudfront_response_headers_policy.security_headers.id
  }

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  dynamic "viewer_certificate" {
    for_each = local.has_custom_domain ? [] : [1]
    content {
      cloudfront_default_certificate = true
    }
  }

  dynamic "viewer_certificate" {
    for_each = local.has_custom_domain ? [1] : []
    content {
      acm_certificate_arn      = var.acm_certificate_arn
      ssl_support_method       = "sni-only"
      minimum_protocol_version = "TLSv1.2_2021"
    }
  }

  lifecycle {
    precondition {
      condition     = (var.custom_domain == "" && var.acm_certificate_arn == "") || (var.custom_domain != "" && var.acm_certificate_arn != "")
      error_message = "custom_domain and acm_certificate_arn must either both be set or both be empty."
    }
  }
}
