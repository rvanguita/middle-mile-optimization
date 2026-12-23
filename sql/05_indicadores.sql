-- Indicadores por semana, com a média móvel de quatro semanas do custo por tonelada.

create or replace table entregas as
with por_pedido as (
    select
        r.pedido_id,
        max(v.chegada_em) as entregue_em,
        sum(r.unidades) as entregues
    from remessas r
    join viagens v using (viagem_id)
    group by r.pedido_id
)
select
    p.pedido_id,
    p.loja,
    p.familia,
    p.peso_t,
    datediff('day', a.inicio, p.criado_em) // 7 as semana,
    epoch(e.entregue_em - p.criado_em) / 86400 as dias,
    e.entregues >= p.unidades and e.entregue_em <= p.prometido_em as otif
from pedidos p
join por_pedido e using (pedido_id)
cross join parametros a
-- Pedido em aberto no fim do histórico não conta como atraso.
where p.prometido_em < a.inicio + to_days((a.semanas * 7)::int);

create or replace table indicadores_semana as
with viagens_da_semana as (
    select
        semana,
        count(*) as viagens,
        sum(frete_rs) as frete,
        sum(peso_t) as toneladas,
        avg(ocupacao) as ocupacao,
        sum(km * volta_vazia::int) / sum(km * (1 + volta_vazia::int)) as km_vazio,
        sum(avulsa::int) as avulsas
    from viagens_medidas
    group by semana
),
entregas_da_semana as (
    select semana, sum(dias * peso_t) / sum(peso_t) as prazo_medio, avg(otif::int) as otif
    from entregas
    group by semana
)
select
    v.*,
    frete / toneladas as custo_por_t,
    avg(frete / toneladas) over (order by semana rows between 3 preceding and current row) as custo_por_t_4s,
    frete / viagens as custo_por_viagem,
    e.prazo_medio,
    e.otif
from viagens_da_semana v
left join entregas_da_semana e using (semana)
order by semana;

-- O ano inteiro em uma linha.
create or replace table indicadores_ano as
with das_viagens as (
    select
        count(*) / any_value(semanas) as viagens_por_semana,
        sum(frete_rs) / any_value(semanas) as custo_por_semana,
        sum(peso_t) / any_value(semanas) as t_por_semana,
        sum(frete_rs) / sum(peso_t) as custo_por_t,
        avg(frete_rs) as custo_por_viagem,
        avg(ocupacao) as ocupacao,
        sum(km * volta_vazia::int) / sum(km * (1 + volta_vazia::int)) as km_vazio,
        sum(frete_do_vazio) / any_value(semanas) as frete_do_vazio_por_semana,
        avg(avulsa::int) as parte_avulsa
    from viagens_medidas
),
das_entregas as (
    select sum(dias * peso_t) / sum(peso_t) as prazo_medio, avg(otif::int) as otif
    from entregas
)
select * from das_viagens cross join das_entregas;
