# infra

AWS simulada com LocalStack (via `docker compose` na raiz) e IaC com Terraform (`tflocal` para o ambiente local).

Em uso hoje: o bucket `mre-reports`, dos relatórios, que o `docker compose` cria a cada início do LocalStack. Os outros recursos do Terraform estão só preparados.
