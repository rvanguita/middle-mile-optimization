-- Quantas viagens por semana sobrariam se as cargas de um CD para um mesmo estado fossem juntas, na
-- mesma carreta de hoje. É um teto: ignora a distância entre as lojas e o prazo. Mostra onde procurar.

create or replace table consolidacao as
with por_estado as (
    select
        v.origem,
        l.uf,
        count(distinct v.destino) as lojas,
        sum(v.peso_t) / any_value(v.semanas) as t_por_semana,
        sum(v.volume_m3) / any_value(v.semanas) as m3_por_semana,
        count(*) / any_value(v.semanas) as viagens_hoje
    from viagens_medidas v
    join dim_local l on l.local = v.destino
    group by v.origem, l.uf
),
cheias as (
    select
        p.*,
        ceil(greatest(t_por_semana / c.carga_t, m3_por_semana / c.volume_m3)) as viagens_cheias
    from por_estado p
    cross join parametros a
    join dim_veiculo c on c.veiculo = a.veiculo_atual
)
select
    *,
    viagens_hoje - viagens_cheias as viagens_a_menos,
    1 - viagens_cheias / viagens_hoje as reducao
from cheias
order by viagens_a_menos desc, origem, uf;
