-- Matriz origem–destino: quanto vai, quanto custa e quão cheio, por par.

create or replace table matriz_od as
select
    origem,
    destino,
    any_value(km) as km,
    count(*) / any_value(semanas) as viagens_por_semana,
    sum(peso_t) / any_value(semanas) as t_por_semana,
    sum(frete_rs) / any_value(semanas) as frete_por_semana,
    sum(frete_rs) / nullif(sum(peso_t), 0) as frete_por_t,
    avg(ocupacao) as ocupacao,
    sum(frete_do_vazio) / any_value(semanas) as frete_do_vazio_por_semana
from viagens_medidas
group by origem, destino
order by origem, destino;

-- A mesma matriz resumida por estado de destino, para caber numa página.
create or replace table matriz_od_uf as
select
    m.origem,
    l.uf,
    count(*) as lojas,
    sum(t_por_semana) as t_por_semana,
    sum(viagens_por_semana) as viagens_por_semana,
    sum(frete_por_semana) as frete_por_semana,
    sum(frete_por_semana) / sum(t_por_semana) as frete_por_t,
    sum(ocupacao * viagens_por_semana) / sum(viagens_por_semana) as ocupacao
from matriz_od m
join dim_local l on l.local = m.destino
group by m.origem, l.uf
order by m.origem, frete_por_semana desc;
