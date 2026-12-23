-- O que acompanhar em cada CD, semana a semana: carga, custo, ocupação, OTIF e viagens avulsas.
-- A média de quatro semanas da carga diz quando refazer a grade: uma semana ruim sozinha não diz.
-- Supõe uma loja por viagem, como na malha de hoje. Com várias, cada remessa precisa da sua chegada.

create or replace table acompanhamento as
with das_viagens as (
    select
        origem,
        semana,
        count(*) as viagens,
        sum(avulsa::int) as avulsas,
        sum(peso_t) as toneladas,
        sum(frete_rs) as frete,
        avg(ocupacao) as ocupacao
    from viagens_medidas
    group by origem, semana
),
-- O CD de um pedido é o da primeira viagem dele: se houver hub no caminho, ele vem depois.
de_onde_saiu as (
    select r.pedido_id, min_by(v.origem, v.saida_em) as origem
    from remessas r
    join viagens v using (viagem_id)
    group by r.pedido_id
),
das_entregas as (
    select
        d.origem,
        e.semana,
        count(*) as pedidos,
        sum(e.dias * e.peso_t) / sum(e.peso_t) as prazo_medio,
        avg(e.otif::int) as otif
    from entregas e
    join de_onde_saiu d using (pedido_id)
    group by d.origem, e.semana
)
select
    v.origem,
    v.semana,
    v.toneladas,
    avg(v.toneladas) over quatro_semanas as toneladas_4s,
    v.toneladas / l.capacidade_t as uso_da_capacidade,
    v.frete / v.toneladas as custo_por_t,
    v.ocupacao,
    v.viagens,
    v.avulsas,
    e.pedidos,
    e.prazo_medio,
    e.otif
from das_viagens v
join dim_local l on l.local = v.origem
left join das_entregas e using (origem, semana)
window quatro_semanas as (
    partition by v.origem order by v.semana rows between 3 preceding and current row
)
order by v.origem, v.semana;
