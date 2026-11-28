# A VM da Oracle serve o frontend e a API no mesmo domínio.

resource "cloudflare_record" "app" {
  zone_id = var.cloudflare_zone_id
  name    = "@"
  type    = "A"
  content = var.oracle_public_ipv4
  ttl     = 1
  proxied = var.cloudflare_proxy_enabled
}

removed {
  from = cloudflare_record.railway_verification

  lifecycle {
    destroy = false
  }
}
