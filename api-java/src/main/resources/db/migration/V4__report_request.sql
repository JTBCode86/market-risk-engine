-- relatorios pedidos e ainda nao prontos; ao ficar pronto, o relatorio vai para o S3 e a linha some
create table report_request (
    id         varchar(40)              not null primary key,
    portfolio  varchar(60)              not null,
    format     varchar(10)              not null,
    payload    text                     not null,
    status     varchar(10)              not null,
    attempts   int                      not null,
    error      text,
    created_at timestamp with time zone not null,
    updated_at timestamp with time zone not null
);
