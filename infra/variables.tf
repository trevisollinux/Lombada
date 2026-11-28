# ─── Domínio público / Cloudflare ─────────────────────────────────────────

variable "oracle_public_ipv4" {
  type        = string
  default     = "129.213.42.224"
  description = "IPv4 público da VM que hospeda o Lombada na Oracle."

  validation {
    condition     = can(cidrnetmask("${var.oracle_public_ipv4}/32"))
    error_message = "Informe um IPv4 válido para a VM da Oracle."
  }
}

variable "app_base_url" {
  type        = string
  default     = "https://lombada.app"
  description = "URL pública canônica da aplicação."
}

variable "cloudflare_zone_id" {
  type        = string
  description = "Zone ID da zona lombada.app na Cloudflare."
}

variable "cloudflare_proxy_enabled" {
  type        = bool
  default     = false
  description = "Ativa o proxy da Cloudflare para a origem do Lombada."
}
