# Preserva os recursos da hospedagem anterior durante a migração da origem.
removed {
  from = railway_project.lombada

  lifecycle {
    destroy = false
  }
}

removed {
  from = railway_service.app

  lifecycle {
    destroy = false
  }
}

removed {
  from = railway_custom_domain.app

  lifecycle {
    destroy = false
  }
}

removed {
  from = terraform_data.reset_railway_build_config

  lifecycle {
    destroy = false
  }
}
